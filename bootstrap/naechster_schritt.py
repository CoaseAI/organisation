#!/usr/bin/env python3
"""S-1463: zeigt kurz den Stand einer Firma und genau einen nächsten Schritt mit Befehl, ohne Modell und ohne Netz.

Aufruf: python3 geruest/bootstrap/naechster_schritt.py [--firma ORDNER]
Liest nur (die Datenbank schreibgeschützt), ändert nichts. „NUR DU“ kennzeichnet Befehle, die der Mensch selbst in seinem Terminal tippt.
Höchstens 25 Zeilen. Nur Standardbibliothek.
"""
import argparse
import json
import re
import shlex
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from urllib.parse import quote

HIER = Path(__file__).resolve().parent
sys.path.insert(0, str(HIER))
import pruefe_voraussetzungen as voraussetzungen  # noqa: E402

PAKET = HIER.parent
ENDE = ("abgenommen", "verworfen")
MUSS = ("muss", "")  # S-1636: wie `zielblick.MUSS`, eine leere Stufe zählt als Muss
VERERBT = ("test", "linter", "schema", "fachreview")  # S-1636: wie `backlog.VERERBT`, deren Tor läuft an jeder Story
ZIEL_AUFTRAG = "Lege das Ziel aus paket/beispielziel.md an (Ziel, drei Kriterien) und stelle es mit freigabe_anfragen art ziel zur Freigabe."


def _json(pfad):
    try:
        return json.loads(Path(pfad).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _mensch():
    """Die Kennung des Menschen aus `kern.MENSCHEN`, damit sie zum Stand der Firma passt."""
    try:
        text = (PAKET / "plattformen" / "kern.py").read_text(encoding="utf-8")
    except OSError:
        text = ""
    treffer = re.search(r"^MENSCHEN = \(\"([^\"]+)\"", text, re.M)
    return treffer[1] if treffer else "gruender"


def _schritt(stand, was, befehl, nur_du=True, hinweis=""):
    return {"stand": stand, "was": was, "befehl": befehl, "nur_du": nur_du, "hinweis": hinweis}


def bestimmen(firma, system=None):
    """Der Stand und der nächste Schritt für den Ordner `firma`."""
    system = system or voraussetzungen.System()
    firma = Path(firma).expanduser().absolute()
    mensch = _mensch()
    if not (firma / "laufzeit" / "modell.json").is_file():
        return _vor_der_gruendung(firma, system)
    stand = ["Firma: gegründet"]
    if (firma / "laufzeit" / "STOP").exists():
        return _schritt(stand + ["Sie ist angehalten."], "Die Firma wieder starten", "./firma start")
    if not (firma / "laufzeit" / "pruefumgebung" / "coase-pruefumgebung.json").is_file():
        return _schritt(stand + ["Prüfumgebung: fehlt"], "Die Prüfumgebung bauen (lädt aus dem Internet)", f"./firma pruefumgebung bauen --mensch {mensch}")
    stand.append("Prüfumgebung: gebaut")
    sandbox = _sandbox(firma, system)
    if sandbox:
        return _schritt(stand + [f"Sandbox: {sandbox}"], "sandbox messen", f"./firma sandbox messen --mensch {mensch}",
                        hinweis="Verbraucht etwas Kontingent. Vorher dürfen keine Läufe oder Sitzungen offen sein.")
    try:
        uri = f"file:{quote(str(firma / 'laufzeit' / 'firma.sqlite'))}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            return _aus_der_datenbank(db, firma, stand, mensch)
    except sqlite3.Error:
        return _schritt(stand + ["Stand: nicht lesbar"], "Den Stand ansehen und melden", "./firma status", nur_du=False)


def _vor_der_gruendung(firma, system):
    stand = ["Firma: noch nicht gegründet"]
    fehlt = [e["name"] for e in voraussetzungen.pruefen(firma, system) if not e["ok"]]
    if fehlt:
        befehl = f"python3 {shlex.quote(str(HIER / 'pruefe_voraussetzungen.py'))} --firma {shlex.quote(str(firma))}"
        return _schritt(stand + ["Es fehlt: " + ", ".join(fehlt)], "Voraussetzungen ansehen und beheben", befehl, nur_du=False)
    belegt = firma.is_dir() and any(firma.iterdir())  # `firma_gruenden.py` verweigert sonst ziel_nicht_leer
    ziel = "'<neuer Ordner>'" if belegt else shlex.quote(str(firma))
    befehl = f"python3 {shlex.quote(str(PAKET / 'paket' / 'firma_gruenden.py'))} {ziel} --git-name '<Name>' --git-email '<Adresse>'"
    return _schritt(stand + ["Voraussetzungen: erfüllt"], "Die Firma gründen", befehl, nur_du=False,
                    hinweis="Setz für <neuer Ordner> einen leeren oder neuen Ordner ohne Leerzeichen ein." if belegt else "")


def _sandbox(firma, system):
    """Leer, wenn keine Messung ansteht: nur unter Linux und WSL in einer Firma aus dem Paket."""
    if voraussetzungen.betriebssystem(system) not in ("linux", "wsl"):
        return ""
    herkunft = _json(firma / "laufzeit" / "gruendung.json")
    if not isinstance(herkunft, dict) or herkunft.get("quelle") != "paket":
        return ""
    nachweis = _json(firma / "laufzeit" / "sandbox-nachweis.json")
    if not isinstance(nachweis, dict):
        return "nicht gemessen"
    punkte = nachweis.get("punkte")
    if not isinstance(punkte, dict) or not punkte or any(wert != "gesperrt" for wert in punkte.values()):
        return "Messung nicht bestanden"
    claude = system.suchen("claude")
    code, ausgabe = system.starten([claude, "--version"]) if claude else (None, "")
    version = re.match(r"\s*([0-9]+\.[0-9]+\.[0-9]+)", ausgabe) if code == 0 else None
    if version and version[1] != nachweis.get("claude_version"):
        return "Claude Code wurde aktualisiert, neu messen"
    return ""


def _einheiten(firma):
    units = (_json(firma / "laufzeit" / "modell.json") or {}).get("units") or {}
    namen = list(units) if isinstance(units, dict) else [u.get("id") for u in units if isinstance(u, dict)]
    return sorted(n for n in namen if n) + ["pruefzelle"]


def _review(db, ziel, stand, mensch):
    """S-1636: ein offenes Review des Architekten am Ziel oder darunter. Nur ein Abschluss durch den Architekten zählt für die Feature-Abnahme
    (`backlog.review_stand`), darum nennt der Schritt seinen Lauf. Reviews anderer Ziele und an beendeten Einträgen bleiben außen vor."""
    z = db.execute(
        "WITH RECURSIVE baum(id) AS (SELECT ? UNION SELECT e.id FROM eintraege e JOIN baum b ON e.parent = b.id) "
        "SELECT a.id, a.bezug FROM aussenschritte a JOIN baum b ON a.bezug = b.id JOIN eintraege e ON e.id = a.bezug "
        "WHERE a.art = 'review' AND a.status IN ('anfrage', 'in_arbeit') AND e.status NOT IN (?, ?) ORDER BY a.rowid", (ziel, *ENDE)).fetchone()
    if z is None:
        return None
    return _schritt(stand + [f"Offenes Review: {z[0]} an {z[1]}"], f"Den Architekten {z[1]} prüfen lassen",
                    f"./firma lauf architekt --auftrag 'Bearbeite den Außenschritt {z[0]}: Review zu {z[1]} machen und mit deinem Urteil abschließen.' "
                    f"--weg {mensch} --mensch {mensch}",
                    hinweis="Schließ das Review nicht selbst ab, sonst zählt es für die Abnahme nicht.")


def _offenes_muss(db, ziel):
    """S-1636: der Schlüssel des ersten Muss-Kriteriums, das die Zielabnahme noch hält, oder None. Dieselbe Regel wie `backlog._muss_offen`:
    aktuelle Fassung, Stufe muss oder leer, ohne vererbte Prüfarten, jüngstes Ergebnis nicht `erfuellt`."""
    zeilen = db.execute("SELECT schluessel, version, stufe, pruefart FROM kriterien k WHERE eintrag = ? AND version = "
                        "(SELECT MAX(version) FROM kriterien WHERE eintrag = k.eintrag AND schluessel = k.schluessel) ORDER BY schluessel", (ziel,)).fetchall()
    for schluessel, version, stufe, pruefart in zeilen:
        if (stufe or "") not in MUSS or pruefart in VERERBT:
            continue
        e = db.execute("SELECT status FROM kriterium_ergebnisse WHERE eintrag = ? AND schluessel = ? AND version = ? ORDER BY rowid DESC LIMIT 1",
                       (ziel, schluessel, version)).fetchone()
        if e is None or e[0] != "erfuellt":
            return schluessel
    return None


def _takt(stand, was):
    return _schritt(stand, was, "./firma takt --einmal", hinweis="Ein Durchgang. Ändert sich nach zwei Durchgängen nichts, hör auf und melde es.")


def _aus_der_datenbank(db, firma, stand, mensch):
    offen = db.execute("SELECT id, art FROM freigaben WHERE status = 'offen' ORDER BY erstellt, id").fetchall()
    if offen:
        kennung, art = offen[0]
        return _schritt(stand + [f"Offene Freigaben: {len(offen)}"], f"Über die Freigabe {kennung} (Art {art}) entscheiden",
                        f"./firma freigabe erteilen {kennung} --mensch {mensch}",
                        hinweis="Lies sie vorher in der Liste der Freigaben. Du darfst auch ablehnen.")
    ziele = db.execute("SELECT id, status FROM eintraege WHERE ebene = 'ziel' AND status != 'verworfen' ORDER BY erstellt, id").fetchall()
    laufend = [z for z in ziele if z[1] != "abgenommen"]
    if not laufend:
        if ziele:
            return _schritt(stand + [f"Ziel {ziele[-1][0]}: abgenommen"], "Geschafft. Das nächste Ziel mit dem Stab besprechen", "./firma stab")
        return _schritt(stand + ["Ziel: keines"], "Das Beispielziel anlegen lassen", f"./firma lauf stabs-agent --auftrag '{ZIEL_AUFTRAG}'")
    ziel, status = laufend[0]
    stand = stand + [f"Ziel {ziel}: {status}"]
    if status == "entwurf":
        return _schritt(stand, "Das Ziel zur Freigabe stellen lassen",
                        f"./firma lauf stabs-agent --auftrag 'Stelle {ziel} mit freigabe_anfragen art ziel zur Freigabe.'")
    zeile = db.execute("SELECT p.id, p.status FROM planung_ziele z JOIN planungen p ON p.id = z.planung WHERE z.ziel = ?", (ziel,)).fetchone()
    if zeile is None or zeile[1] == "verworfen":
        for einheit in _einheiten(firma):
            if not db.execute("SELECT 1 FROM plaene WHERE ebene = 'einheit' AND bezug = ? AND topf = 'betrieb'", (einheit,)).fetchone():
                return _schritt(stand + [f"Budget {einheit}: fehlt"], f"Das Budget für {einheit} setzen (Betrag in Euro, deine Entscheidung)",
                                f"./firma plan einheit {einheit} betrieb <Betrag> --mensch {mensch}")
        if not db.execute("SELECT 1 FROM ziel_budgets WHERE ziel = ? AND topf = 'betrieb'", (ziel,)).fetchone():
            return _schritt(stand + ["Zielbudget: fehlt"], "Das Zielbudget setzen (Betrag in Euro, deine Entscheidung)",
                            f"./firma plan ziel {ziel} betrieb <Betrag> --mensch {mensch}")
        return _schritt(stand + ["Planung: nicht gestartet"], "Die Planung starten", f"./firma planung starten --etappen 2 --mensch {mensch}")
    planung, phase = zeile
    stand.append(f"Planung {planung}: {phase}")
    review = _review(db, ziel, stand, mensch)
    if review:
        return review
    features = db.execute("SELECT status FROM eintraege WHERE parent = ?", (ziel,)).fetchall()
    if any(f[0] == "abgenommen" for f in features) and all(f[0] in ENDE for f in features):
        schluessel = _offenes_muss(db, ziel)
        if schluessel:
            return _schritt(stand + [f"Kriterium {schluessel}: noch nicht erfüllt"], f"Das Kriterium {schluessel} am Ergebnis selbst prüfen und eintragen",
                            f"./firma kriterium ergebnis {ziel} {schluessel} --status erfuellt --beleg '<Was du geprüft hast>' --mensch {mensch}",
                            hinweis="Nur eintragen, wenn es stimmt. Sonst --status nicht_erfuellt.")
        return _schritt(stand, "Das Ziel selbst abnehmen", f"./firma ziel abnehmen {ziel} --mensch {mensch}")
    if phase == "abgeschlossen":
        return _schritt(stand, "Das offene Ziel nachplanen", f"./firma ziel nachplanen {ziel} --grund '<Grund>' --mensch {mensch}")
    if phase != "freigegeben":
        return _takt(stand, "Die Planung weiterlaufen lassen")
    stories = db.execute("SELECT s.status, COUNT(*) FROM eintraege s JOIN eintraege f ON s.parent = f.id "
                         "WHERE f.parent = ? AND s.ebene = 'story' GROUP BY s.status ORDER BY s.status", (ziel,)).fetchall()
    if stories:
        stand.append("Stories: " + ", ".join(f"{anzahl} {name}" for name, anzahl in stories))
    return _takt(stand, "Die Umsetzung weiterlaufen lassen")


def ausgeben(ergebnis, firma):
    zeilen = [f"Ordner: {Path(firma).expanduser().absolute()}", *ergebnis["stand"], "", f"Nächster Schritt: {ergebnis['was']}"]
    zeilen.append("NUR DU, selbst in deinem eigenen Terminal:" if ergebnis["nur_du"] else "Befehl:")
    zeilen.append(f"  {ergebnis['befehl']}")
    if ergebnis["hinweis"]:
        zeilen.append(ergebnis["hinweis"])
    return "\n".join(zeilen)


def main(argv=None, system=None):
    standard = str(PAKET.parent) if PAKET.name == "geruest" else "."  # in einer Firma liegt das Gerüst in <firma>/geruest
    p = argparse.ArgumentParser(description="Zeigt den Stand und den nächsten Schritt, ohne Modell und ohne Netz.")
    p.add_argument("--firma", default=standard, help="Ordner der Firma")
    args = p.parse_args(argv)
    print(ausgeben(bestimmen(args.firma, system), args.firma))
    return 0


if __name__ == "__main__":
    sys.exit(main())
