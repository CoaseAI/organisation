"""S-577 (Z-40 k13; SV-20 Teil C-E1, k10-Infra, Z36-was-2): Plattformprobe der Prüfbefehle und Infrastruktur-Tickets an das Betriebsteam.

P3.8: Die Plattform führt jeden Prüfbefehl einer Story zur Probe aus, je Produkt des Teams auf dem Hauptzweig, über `prueflauf.commit_pruefen` (Export, Sandbox ohne
Netz, Prüfumgebung nur lesend), nie in einer Transaktion. Fehlt ein Paket oder ein Befehl, ist das eine Lücke der Art `pruefumgebung`; ihr Ausweg ist ein Ticket der
Klasse groesser. Läuft der Befehl, ist es keine Lücke, auch wenn er rot ist: Ein neuer Pflichttest darf vor dem Bau rot sein (H-24). Darum ist auch kein Paket, was
der Befehl selbst als Testmodul nennt, was relativ geladen wird und was im Produkt liegt. Grenze: Ein noch nicht gebautes eigenes Modul, dessen oberster Name nicht
im Produkt liegt, gilt als Paket (OFFEN W6-T4). Ein unlesbares oder gekürztes Ergebnis und eine Probe,
die fehlt oder zu einer anderen Definition oder Sperrdatei gehört, sperren als Lücke der Art `probe`; sie ist kein Ticket. Eine nicht gelungene Probe läuft wieder, sobald der
Hauptzweig weiter ist, sonst nach `abstand_min`, die älteste zuerst. Jede Lücke der Probe lässt sich auch mit einem Vorbereitungsschritt schließen (`ausfuehrbarkeit.LUECKEN_NAMEN`).
Ausgeschaltet (`plattformprobe.json`), bis der Gründer sie einschaltet. Ob eingeschaltet oder nicht: Tickets entstehen nur, wenn ein Mitglied des Betriebsteams mit
dessen Mandat sie bearbeitet (`tickets.betriebsteam_bedient`); bis dahin bleibt der Vorbereitungsschritt durch den Architekten der Weg (S-464). Wo er angelegt ist,
entsteht kein Ticket. Identität und Schlüssel gehen nie an das Betriebsteam (`tickets.KEIN_TICKET`).
S-576: Nach den Infrastruktur-Tickets legt derselbe Durchgang die Tickets aus der Erkennung an (`erkennung_tickets_anlegen`, Schalter in
`tickets_erkennung.json`, ausgeliefert aus), unter denselben Bedingungen. Eine Lücke mit anderer Rolle ist kein Ticket (P3.4); fällt der Kandidat weg, wird sie eines.
Nicht hier: die Umbesetzung (S-459), der Zustand blockiert bei offenem Ticket (S-467).
Checked by: tests/test_c_k13_z36_teile.py.
"""
import hashlib
import json
import re
import subprocess
from datetime import timedelta
from pathlib import Path

import kern
import prueflauf
import pruefumgebung
import tickets

DATEI = Path(__file__).resolve().parent / "plattformprobe.json"
VERSION = 1
PHASEN = ("teams", "vorlage", "beantragt")  # vom Teamplan bis zur Planfreigabe
FEHLT = ("befehl_fehlt", "pruefumgebung_fehlt", "pruefumgebung_veraltet", "pruefumgebung_falsches_python", "keine_sperrdatei", "umgebung_unbekannt")
INFRA_ARTEN = ("ablage_go", "konfiguration", "werkzeug", "pruefumgebung")  # k10-Infra, soweit der Ausweg ein Ticket ist
MODULDATEIEN = (".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx")
AUSWEG_FEHLT = "Ticket an das Betriebsteam: Prüfumgebung, größerer Change"
AUSWEG_PROBE = "Die Plattform führt den Prüfbefehl zur Probe aus"


def _daten():
    """Fehlt die Datei, hat sie eine andere Form oder ist sie ohne Abstand eingeschaltet: `plattformprobe_ungueltig`, nie still aus."""
    try:
        daten = json.loads(DATEI.read_text(encoding="utf-8"))
        gueltig = set(daten) == {"version", "hinweis", "eingeschaltet", "abstand_min"} and daten["version"] == VERSION and type(daten["eingeschaltet"]) is bool
        abstand = daten["abstand_min"]
        gueltig = gueltig and (abstand is None and not daten["eingeschaltet"] or type(abstand) is int and abstand > 0)
    except (OSError, ValueError, TypeError, KeyError):
        gueltig = False
    if not gueltig:
        raise kern.Verweigert("plattformprobe_ungueltig")
    return daten


def eingeschaltet():
    return _daten()["eingeschaltet"]


def stand(eintrag):
    """Wozu eine Probe gehört: die Definition der Prüfung und der Inhalt ihrer Sperrdatei. Ändert sich eines, gilt die Probe nicht mehr."""
    sperre = b""
    if eintrag.get("umgebung"):
        try:
            sperre = pruefumgebung.sperrdatei(eintrag["umgebung"]).read_bytes()
        except OSError:
            sperre = b"fehlt"
    return hashlib.sha256(prueflauf.definition_sha(eintrag).encode("utf-8") + b"\0" + sperre).hexdigest()


def _namen(produkt, commit):
    """Was im Produkt selbst liegt, oberste Ebene und unter `src/`: Verzeichnisse und Moduldateien ohne Endung. Eine Konfigurationsdatei (`pytest.ini`,
    `jest.config.js`) ist kein Modul, ein Symlink und ein Untermodul zählen nicht. Nicht lesbar heißt leer, dann gilt jedes fehlende Modul als Paket."""
    namen = set()
    for baum in (commit, f"{commit}:src"):
        for zeile in _git(produkt, "ls-tree", "-z", baum).split("\0"):
            kopf, _, name = zeile.partition("\t")
            art, (stamm, punkt, endung) = kopf.split(" ")[:2], name.rpartition(".")
            if art == ["040000", "tree"]:
                namen.add(name)
            elif art in (["100644", "blob"], ["100755", "blob"]) and punkt + endung in MODULDATEIEN and stamm and "." not in stamm:
                namen.add(stamm)
    return namen


def _kein_paket(modul, befehl, namen):
    """H-24: Nennt der Befehl das Testmodul selbst, wird es relativ oder als Datei geladen oder liegt sein Paket im Produkt, fehlt der Prüfumgebung nichts."""
    ziele = befehl[3:] if tuple(befehl[:3]) == prueflauf.UNITTEST else ()
    return (modul.startswith((".", "/", "<")) or any(z == modul or z.startswith(modul + ".") for z in ziele)
            or re.split(r"[./]", modul)[0] in namen)


def bewerten(ergebnis, befehl=(), namen=()):
    """(Urteil, was fehlt) eines Ergebnisses von `commit_pruefen`: gelaufen, fehlt oder unlesbar. Ohne die Module der vollen Ausgabe zählt die gekürzte nicht."""
    was, grund = ergebnis.get("ergebnis"), str(ergebnis.get("grund") or "")
    if was == "gruen":
        return "gelaufen", ""
    if was == "fehler" and grund in FEHLT:
        return "fehlt", grund
    if was != "rot":
        return "unlesbar", grund or "ohne_ergebnis"
    ausgabe, module = str(ergebnis.get("ausgabe") or ""), ergebnis.get("module")
    pakete = [n for n in (prueflauf.module_im_text(ausgabe) if module is None else module) if not _kein_paket(n, befehl, namen)]
    if pakete:
        return "fehlt", f"paket:{pakete[0]}"
    if grund in ("exit 126", "exit 127"):
        return "fehlt", "befehl_fehlt"
    return ("unlesbar", "ausgabe_gekuerzt") if module is None and (not ausgabe or ausgabe.startswith("…\n")) else ("gelaufen", "")


def _git(produkt, *teile):
    """Die Ausgabe von git im Produkt, leer, wenn es sich nicht lesen lässt: Ein kaputtes Produkt hält die Proben der übrigen nicht auf."""
    import integration
    try:
        antwort = integration._git(integration._repo(produkt), *teile)
    except (kern.Verweigert, prueflauf._Fehler, OSError, subprocess.SubprocessError):
        return ""
    return antwort.stdout if antwort.returncode == 0 else ""


def _kopf(produkt):
    return _git(produkt, "rev-parse", "--verify", "-q", "HEAD^{commit}").strip()


def _paare(db, story, m):
    """[(Prüfung, Produkt, Definition)] der Story. Eine Prüfung, die das Modell nicht gültig kennt, sperrt schon der Abgleich (S-464). Ohne Produkt bleibt es leer."""
    import ausfuehrbarkeit
    bekannt = prueflauf.pruefungen(m)
    produkte = (m["teams"].get(story["team"] or "") or {}).get("produkte") or []
    return [(name, produkt, bekannt[name]) for name, _ in ausfuehrbarkeit.pruefbefehle(db, story, m) if name in bekannt for produkt in produkte or [""]]


def _probe(db, name, produkt):
    return db.execute("SELECT * FROM plattformproben WHERE pruefung = ? AND produkt = ?", (name, produkt)).fetchone()


def luecken(db, story, m):
    """Die Lücken aus der Plattformprobe, in der Form von `ausfuehrbarkeit.abgleich`. Ausgeschaltet keine. Nur lesend."""
    if not eingeschaltet():
        return []
    ergebnis = []
    for name, produkt, eintrag in _paare(db, story, m):
        zeile = _probe(db, name, produkt)
        kennung = f"probe:{name}:{produkt}"
        if zeile is None or zeile["stand"] != stand(eintrag) or zeile["urteil"] not in ("gelaufen", "fehlt"):
            ergebnis.append({"story": story["id"], "faehigkeit": kennung, "art": "probe", "ausweg": AUSWEG_PROBE, "bezug": ""})
        elif zeile["urteil"] == "fehlt":
            ergebnis.append({"story": story["id"], "faehigkeit": kennung, "art": "pruefumgebung", "ausweg": AUSWEG_FEHLT, "bezug": ""})
    return ergebnis


def ausfuehren(name, produkt, m):
    """Eine Probe: der Prüfbefehl auf dem Hauptzweig des Produkts, in der Sandbox ohne Netz. Schreibt das Ergebnis; am Produkt ändert sie nichts."""
    eintrag = prueflauf.pruefungen(m)[name]
    gilt_fuer = stand(eintrag)  # vor dem Lauf: Ändert sich die Sperrdatei währenddessen, gilt die Probe nicht
    commit = _kopf(produkt)
    urteil, fehlt = "unlesbar", "kein_hauptzweig"
    if commit:
        try:
            ergebnis = prueflauf.commit_pruefen(name, produkt, commit, m, module=True)
            urteil, fehlt = bewerten(ergebnis, eintrag["befehl"], _namen(produkt, commit) if ergebnis.get("ergebnis") == "rot" else ())
        except kern.Verweigert as weigerung:  # als Ergebnis verbucht: Eine Prüfung, die sich nicht ausführen lässt, hält die übrigen nicht auf
            if weigerung.grund == "stop":
                raise
            fehlt = weigerung.grund
    with kern.transaktion() as db:
        db.execute("INSERT OR REPLACE INTO plattformproben (pruefung, produkt, stand, commit_sha, urteil, fehlt, ts) VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (name, produkt, gilt_fuer, commit, urteil, fehlt, kern.jetzt_iso()))
        kern.nachweis("plattformprobe.ausfuehren", {"pruefung": name, "produkt": produkt, "commit": commit, "urteil": urteil, "fehlt": fehlt}, db=db)
    return urteil


def _stories(db, phasen, m):
    """[(Planung, Story)] der Planungen in diesen Phasen, für die die Ausführbarkeit gilt."""
    import ausfuehrbarkeit
    import planung
    marken = ", ".join("?" for _ in phasen)
    plaene = [p for p in db.execute(f"SELECT * FROM planungen WHERE status IN ({marken}) ORDER BY rowid", phasen) if planung.regel_gilt(db, p, "ausfuehrbarkeit")]
    return [(p, s) for p in plaene for s in ausfuehrbarkeit._stories(db, p["id"], None)]


def faellig(m):
    """Die Proben, die fehlen: zuerst ohne Probe zum heutigen Stand, dann die nicht gelungenen, sobald der Hauptzweig weiter oder der Abstand um ist, die älteste
    zuerst. So wiederholt sich keine in jedem Durchgang, und keine verdrängt eine andere. [(Prüfung, Produkt)]"""
    with kern.lesen() as db:
        offen, gesehen = [], set()
        for _, story in _stories(db, PHASEN, m):
            for name, produkt, eintrag in _paare(db, story, m):
                if produkt and (name, produkt) not in gesehen:
                    gesehen.add((name, produkt))
                    zeile = _probe(db, name, produkt)
                    offen.append((name, produkt, None if zeile is None or zeile["stand"] != stand(eintrag) else zeile))
    neu = [(n, p) for n, p, z in offen if z is None]
    offen = sorted((e for e in offen if e[2] is not None and e[2]["urteil"] != "gelaufen"), key=lambda e: kern.zeit_lesen(e[2]["ts"]))
    if not offen:
        return neu
    grenze = kern.jetzt() - timedelta(minutes=_daten()["abstand_min"])
    return neu + [(n, p) for n, p, z in offen if z["commit_sha"] != _kopf(p) or kern.zeit_lesen(z["ts"]) <= grenze]


def tickets_anlegen(m):
    """Ein Ticket je Infrastruktur-Lücke ohne angelegten Ausweg (k10-Infra), je eine Transaktion. Ohne Betriebsteam keines: Es bleibt beim Weg nach S-464 (Z36-was-2).
    Was `anlegen_intern` verweigert, bleibt Lücke und sperrt weiter; eine Story, die sich nicht abgleichen lässt, hält die übrigen nicht auf. Vor dem Anlegen
    gleicht dieselbe Transaktion neu ab: Ist die Lücke weg oder hat sie inzwischen einen Ausweg, entsteht kein Ticket. Liefert die neuen Tickets."""
    if not tickets.betriebsteam_bedient(m):
        return []
    return _anlegen(m, lambda l: l["art"] in INFRA_ARTEN, tickets.anlegen_intern)


def erkennung_tickets_anlegen(m):
    """S-576: ein Ticket je Lücke aus der Erkennung, deren Schalter an ist (`tickets.schalter_fuer`), ohne angelegten Ausweg und ohne andere Rolle, wie
    `tickets_anlegen`. Beide Schalter aus (ausgeliefert) oder kein Betriebsteam: keines, und es wird nicht einmal abgeglichen. Ein unlesbarer Schalter verweigert
    `tickets_erkennung_ungueltig`."""
    schalter = tickets.erkennung_schalter()
    if not any(schalter.values()) or not tickets.betriebsteam_bedient(m):
        return []
    return _anlegen(m, lambda l: schalter.get(tickets.schalter_fuer(l), False) and tickets.ticketpflichtig(l), tickets.anlegen_erkannt)


def _anlegen(m, passt, anlegen):
    """Der gemeinsame Weg: lesen, dann je Lücke ohne Ausweg, die `passt`, eine Transaktion mit neuem Abgleich und `anlegen`."""
    import ausfuehrbarkeit

    def luecken_ohne_ausweg(db, planung_id, story):
        return [l for l in ausfuehrbarkeit.abgleich(db, planung_id, story, m) if passt(l) and not l["bezug"]]

    offen, neu = [], []
    with kern.lesen() as db:
        for plan, story in _stories(db, ("teams",), m):
            try:
                offen += [(plan["id"], story["id"], l["faehigkeit"]) for l in (luecken_ohne_ausweg(db, plan["id"], story) if plan["tickets"] != "alt" else ())]
            except kern.Verweigert:
                continue
    for planung_id, story_id, faehigkeit in offen:
        try:
            with kern.transaktion() as db:
                story = next((s for p, s in _stories(db, ("teams",), m) if (p["id"], s["id"]) == (planung_id, story_id)), None)
                luecke = next((l for l in luecken_ohne_ausweg(db, planung_id, story) if l["faehigkeit"] == faehigkeit), None) if story is not None else None
                if luecke is not None:
                    neu.append(anlegen(db, planung_id, story, luecke, m))
        except kern.Verweigert:
            continue
    return neu


def takt(m):
    """Je Durchgang des Takts höchstens eine Probe, danach die Tickets: erst Infrastruktur (S-577), dann Erkennung (S-576). Liefert, was geschah."""
    ergebnis = []
    if eingeschaltet():
        ergebnis += [(*paar, ausfuehren(*paar, m)) for paar in faellig(m)[:1]]
    return ergebnis + tickets_anlegen(m) + erkennung_tickets_anlegen(m)
