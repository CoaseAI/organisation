"""S-1727: Bündelvorschlag der Plattform, ohne Modell. Warten mindestens zwei fertige Stories eines Produkts mit grünen Pflicht-Suiten am berichteten
Commit auf den Hauptzweig, bekommen Stab und Architekt einen Hinweis mit Stories, Commits und den Konfliktdateien gegen den Hauptzweig und je Paar.
Stories, die nicht passen, stehen mit Grund darunter. Ausgelöst wird nichts: `info.*` weckt nicht (`bus.nur_kenntnis`); Story, Reservierung, Zweig und
Arbeitsbaum bleiben, wie sie sind. `git merge-tree` legt nur Objekte an.

Gemeldet wird je Produkt und Zusammensetzung (Stories samt Commits) genau einmal, Marke `buendelvorschlag:<produkt>:<sha256>` in `takt_versuche`, dauerhaft
(`takt.BLEIBEN`, `launcher.oeffnen`).
Git läuft zwischen dem Lesen und dem Schreiben, nie in der Schreibtransaktion. Was git nicht sagt, heißt „nicht bestimmbar“, nie „kein Konflikt“; die
Meldung dazu kommt trotzdem nur einmal je Zusammensetzung.

Checked by: `melden`; tests/test_buendelvorschlag.py."""
import hashlib
import json
import subprocess

import backlog
import buchung
import bus
import controlling
import etappenlauf
import integration
import kern
import mergequeue
import messlauf
import planung
import prueflauf
import rahmen

MARKE = "buendelvorschlag:"
CODE = "info.system.notice"
EMPFAENGER = (kern.STAB_AGENT, "unternehmensarchitekt")  # Empfänger, kein Akteur
GIT_ZEIT_S = 30  # je git-Aufruf. *Annahme*, nicht gemessen


def _hindernis(db, eintrag, produkte, lage):
    """Warum die fertige Story nicht in ein Bündel passt, sonst ''. Liest nur. `lage`: (zurückgestellt, Merge-Stopps, wartet auf Menschen)."""
    zurueckgestellt, stopps, mensch = lage
    if backlog._einwaende_offen(db, eintrag) or backlog._sicherheitsbefunde_frueher_offen(db, eintrag):
        return "einwand_offen"
    if eintrag["id"] in zurueckgestellt:
        return "angehalten: zurückgestellt"
    if planung.kante_haelt(db, eintrag):
        return "angehalten: wartet auf eine Vorgängerin"
    if controlling.ziel_angehalten(db, buchung.ziel_von(db, eintrag["id"])):
        return "angehalten: Ziel angehalten"
    if stopps and etappenlauf.gestoppt(db, eintrag, produkte, stopps):
        return "angehalten: Merge-Stopp"
    if eintrag["id"] in mensch:
        return "angehalten: wartet auf einen Menschen"
    return ""


def _messung(db, produkt, commit, pruefungen):
    """'' wenn jede Pflicht-Suite des Produkts am Commit voll gemessen und grün ist (`messlauf.vollmessung_stand`), sonst der Grund."""
    stand = messlauf.vollmessung_stand(db, [(produkt, commit, pid, []) for pid in pruefungen])
    if stand["rot"]:
        return "rot: " + ", ".join(sorted({r["pruefung"] for r in stand["rot"]}))
    return "nicht grün gemessen: " + ", ".join(sorted({f[2] for f in stand["fehlt"]})) if stand["fehlt"] else ""


def _lagen(db, m):
    """{produkt: {"passend": [(story, runde, commit)], "nicht": [(story, commit, grund)]}} der fertigen Stories, in der Reihenfolge der Merge-Queue.
    Nur Produkte mit Pflicht-Suiten. Liest nur."""
    suiten = prueflauf.vor_zustimmung(m)
    lage = (rahmen.zurueckgestellt(db), etappenlauf.stopps(db), mergequeue.menschen_warten(db))
    zeilen = db.execute("SELECT e.* FROM eintraege e LEFT JOIN merge_warteschlange w ON w.story = e.id AND w.runde = e.runde "
                        f"WHERE e.ebene = 'story' AND e.bericht_fertig = 1 AND e.status IN ({', '.join('?' * len(mergequeue.STUFEN))}) "
                        "ORDER BY w.seit IS NULL, w.seit, w.rowid, e.rowid", mergequeue.STUFEN).fetchall()
    ergebnis = {}
    for zeile in zeilen:
        eintrag = dict(zeile)
        staende = {p: c for p, c in sorted(integration.berichtet(db, eintrag).items()) if suiten.get(p)}
        if not staende:
            continue
        # wie die Merge-Queue: Merge-Stopp und Rot in einem Produkt halten die ganze Story, sie kommt nur mit allen Produkten in den Hauptzweig
        halt = _hindernis(db, eintrag, sorted(integration.berichtet(db, eintrag)), lage)
        messung = {p: _messung(db, p, c, suiten[p]) for p, c in staende.items()}
        buendel = "schon in einem abgenommenen Bündel" if mergequeue._ueber_buendel(db, eintrag, m) else ""
        for produkt, commit in staende.items():
            je = ergebnis.setdefault(produkt, {"passend": [], "nicht": []})
            grund = halt or messung[produkt] or next((f"{p}: {g}" for p, g in messung.items() if g), "") or buendel
            if grund:
                je["nicht"].append((eintrag["id"], commit, grund))
            else:
                je["passend"].append((eintrag["id"], eintrag["runde"], commit))
    return ergebnis


def _schluessel(produkt, passend):
    zusammensetzung = json.dumps(sorted((story, commit) for story, _, commit in passend))
    return f"{MARKE}{produkt}:{hashlib.sha256(zusammensetzung.encode('utf-8')).hexdigest()}"


def _hauptzweig(produkt):
    try:
        return integration.hauptzweig_commit(produkt)
    except (kern.Verweigert, OSError, subprocess.TimeoutExpired):
        return None


def _konflikte(produkt, a, b):
    """Dateien, in denen sich die Commits `a` und `b` widersprechen: [] ohne Konflikt, None wenn git es nicht sicher sagt."""
    if not a or not b:
        return None
    try:
        antwort = integration._git(integration._repo(produkt), *integration.OHNE_ERSATZ, *integration.MERGE_KONFIG,
                                   "merge-tree", "--write-tree", "-z", "--no-messages", a, b, zeit=GIT_ZEIT_S)
    except (kern.Verweigert, OSError, subprocess.TimeoutExpired):
        return None
    teile = antwort.stdout.split("\0")
    if antwort.returncode not in (0, 1) or not prueflauf.COMMIT.fullmatch(teile[0].strip()):
        return None
    if antwort.returncode == 0:
        return []
    return sorted({t.split("\t", 1)[1] for t in teile[1:] if "\t" in t}) or None


def _nur_sammeldateien(produkt, commit, haupt, konflikte):
    """Rechnet die Plattform diese Konflikte beim Einarbeiten selbst (etwa beide Seiten hängen an CHANGELOG an)? Dieselben Regeln wie
    `integration.einarbeitbar`: Einfügungen mitten in der Datei und Zeilendateien nur mit Nachweisfolge des Hauptzweigs. Im Zweifel nein."""
    try:
        ordner = integration._repo(produkt)
        basen = integration._git(ordner, *integration.OHNE_ERSATZ, "merge-base", "--all", commit, haupt, zeit=GIT_ZEIT_S)
        basis = basen.stdout.split()
        eingefuegt = []
        if basen.returncode != 0 or len(basis) != 1 or integration._union(ordner, basis[0], commit, haupt, konflikte, eingefuegt) is None:
            return False
        return (not eingefuegt and set(konflikte) <= set(integration.UNION_DATEIEN)
                or integration._ueber_zustimmen(ordner, produkt, basis[0], haupt, mit_zustimmung=False))
    except (kern.Verweigert, OSError, ValueError, subprocess.TimeoutExpired):
        return False


def _dateien(konflikte):
    if konflikte is None:
        return "nicht bestimmbar (git-Fehler)"
    if not konflikte:
        return "kein Konflikt"
    rest = len(konflikte) - integration.DATEIEN_MAX
    return ", ".join(konflikte[:integration.DATEIEN_MAX]) + (f" und {rest} weitere" if rest > 0 else "")


def _text(produkt, passend, nicht):
    """Ruft git, also außerhalb einer Transaktion."""
    haupt = _hauptzweig(produkt)
    gegen = {story: _konflikte(produkt, commit, haupt) for story, _, commit in passend}
    zeilen = [f"Bündelvorschlag der Plattform für {produkt}, nur zur Kenntnis, es wird nichts ausgelöst. Fertige Stories mit grünen Pflicht-Suiten:"]
    zeilen += [f"- {story} an {commit}; gegen den Hauptzweig {haupt or '(unbekannt)'}: {_dateien(gegen[story])}" for story, _, commit in passend]
    zeilen.append("Je Paar:")
    zeilen += [f"- {a} und {b}: {_dateien(_konflikte(produkt, ca, cb))}" for i, (a, _, ca) in enumerate(passend) for b, _, cb in passend[i + 1:]]
    unpassend = [(story, commit, "Konflikt mit dem Hauptzweig" if gegen[story] else "Konflikt mit dem Hauptzweig nicht bestimmbar")
                 for story, _, commit in passend
                 if gegen[story] is None or (gegen[story] and not _nur_sammeldateien(produkt, commit, haupt, gegen[story]))] + nicht
    if unpassend:
        zeilen.append("Nicht passend:")
        zeilen += [f"- {story} an {commit}: {grund}" for story, commit, grund in unpassend]
    return "\n".join(zeilen)


def _noch_da(db, story, runde):
    return db.execute(f"SELECT 1 FROM eintraege WHERE id = ? AND runde = ? AND bericht_fertig = 1 AND status IN ({', '.join('?' * len(mergequeue.STUFEN))})",
                      (story, runde, *mergequeue.STUFEN)).fetchone() is not None


def melden(m):
    """Ein Durchgang: lesen, git ohne Transaktion, schreiben. Liefert die Kennungen der gemeldeten Stories je Produkt, sonst None."""
    with kern.lesen() as db:
        offen = [(produkt, je) for produkt, je in sorted(_lagen(db, m).items()) if len(je["passend"]) > 1
                 and not db.execute("SELECT 1 FROM takt_versuche WHERE schluessel = ?", (_schluessel(produkt, je["passend"]),)).fetchone()]
    gemeldet = {}
    for produkt, je in offen:
        text = _text(produkt, je["passend"], je["nicht"])
        with kern.transaktion() as db:
            schluessel = _schluessel(produkt, je["passend"])
            if (db.execute("SELECT 1 FROM takt_versuche WHERE schluessel = ?", (schluessel,)).fetchone()
                    or not all(_noch_da(db, story, runde) for story, runde, _ in je["passend"])):
                continue  # inzwischen gemeldet oder überholt; der nächste Durchgang liest neu
            db.execute("INSERT INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, '', 0, 0)", (schluessel,))  # gemeldet 0: keine „Arbeit steht“
            for empfaenger in EMPFAENGER:
                bus.systemnachricht(db, "takt", empfaenger, CODE, je["passend"][0][0], text, decke="ask")
            gemeldet[produkt] = [story for story, _, _ in je["passend"]]
            kern.nachweis("takt.buendelvorschlag", {"produkt": produkt, "stories": gemeldet[produkt],
                                                    "commits": [commit for _, _, commit in je["passend"]]}, akteur="takt", db=db)
    return gemeldet or None
