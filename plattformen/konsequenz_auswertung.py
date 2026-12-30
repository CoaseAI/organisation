"""S-1660 (H-37 H3): Welche heutigen Stories wären nach alter und nach neuer Zählung des Konsequenzautomaten gesperrt? Nur lesend an einer Kopie der Datenbank.

    python3 -I plattformen/konsequenz_auswertung.py --db <kopie.sqlite> --home <firma>

`--home` liefert nur Modell und Konfiguration; die Datenbank dort wird nicht geöffnet. Die Kopie wird mit `mode=ro&immutable=1` gelesen; liegt daneben ein
nicht leeres WAL, ist sie unvollständig und wird verweigert.

- Alte Zählung: `backlog.gezaehlte_runden` minus 1, ohne jede Ausnahme.
- Neue Zählung: dasselbe ohne die ausgenommenen Rückgaben. Festgehaltene Ausnahmen (`konsequenzautomat.UNGEZAEHLT`) gelten. Für Rückgaben ohne solche Zeile
  (Altbestand) fragt die Auswertung `konsequenzautomat._belege`, dieselbe Regel, auf dem Stand zum Zeitpunkt der Rückgabe (`_stand`).
- Was die Datenbank für diesen Zeitpunkt nicht hergibt, zählt und steht unter `nicht_belegbar`: etwa ein Halt, dessen Ende niemand festhält, oder eine
  Vorgängerin, die inzwischen am Ende ist. Explizite Kanten des Ablaufgraphen werden nicht rückwirkend gelesen.
- Beim Einschalten zählt der Automat nur festgehaltene Ausnahmen: Eine nachträglich belegte nimmt er nicht aus. Diese Zahl und Sperre stehen getrennt als
  `rote_beim_einschalten`, `sperre_beim_einschalten` und in der Liste `gesperrt_beim_einschalten`.
- Die rote Folge zum Zeitpunkt der Rückgabe hält niemand fest. War das letzte Ergebnis einer Prüfung vorher rot, gilt sie als offen, und die Rückgabe zählt.
- `eigener_aussenschritt`: Rückgaben, bei denen ein damals offener Außenschritt der Story vom Zurückgebenden selbst stammt (Entscheidung des Architekten,
  N-26392). Sie werden getrennt ausgewiesen, gleich wie sie zählen.

Checked by: tests/test_konsequenz_auswertung.py.
"""
import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))  # `python3 -I` nimmt den Ordner des Skripts nicht auf

import aussen  # noqa: E402
import backlog  # noqa: E402
import kern  # noqa: E402
import konsequenzautomat  # noqa: E402
import konsequenzen  # noqa: E402
import prueflauf  # noqa: E402
import sicherung  # noqa: E402

ENDE = ("abgenommen", "verworfen")
AUFGEHOBEN = "SELECT 1 FROM main.verben r WHERE r.verb = 'resolve.evidence' AND r.gegenstand = temp.verben.id AND r.ts"
# Tabellen, die `_belege` liest, je mit den Spalten, die einem älteren Stand fehlen können. Fehlt eine, ist sie leer, und die Rückgabe zählt.
SPALTEN = {"prueflaeufe": (), "messlaeufe": ("auswahl", "vergleich", "definition"), "befunde": (), "verben": (), "aussenschritte": ("kriterium",)}


def _oeffnen(pfad):
    pfad = Path(pfad).resolve()
    wal = pfad.with_name(pfad.name + "-wal")
    if not pfad.is_file():
        raise kern.Verweigert("eingabe_ungueltig", feld="db")
    if wal.exists() and wal.stat().st_size:
        raise kern.Verweigert("eingabe_ungueltig", feld="db_wal")
    db = sqlite3.connect(f"file:{quote(str(pfad))}?mode=ro&immutable=1", uri=True, isolation_level=None)
    db.row_factory = sqlite3.Row
    return db


def _stand(db, story, ts):
    """Legt für `story` je Tabelle aus SPALTEN eine temporäre Tabelle gleichen Namens an, die nur enthält, was um `ts` schon da war; sie verdeckt die der
    Kopie. Die Reihenfolge der Zeilen bleibt. Ein Außenschritt, der um `ts` noch nicht entschieden war, ist dort offen."""
    bedingung = {"prueflaeufe": ("story = :story AND ts <= :ts", ""), "messlaeufe": ("story = :story AND beendet IS NOT NULL AND beendet <= :ts", ""),
                 "befunde": ("eintrag = :story AND ts <= :ts", ""), "verben": ("gegenstand = :story AND ts <= :ts", ""),
                 "aussenschritte": ("bezug = :story AND erstellt <= :ts", "")}
    for tabelle, neu in SPALTEN.items():
        vorhanden = [z["name"] for z in db.execute(f"PRAGMA main.table_info({tabelle})")]
        felder = [*vorhanden, *(f"'' AS {s}" for s in neu if s not in vorhanden)]
        db.execute(f"DROP TABLE IF EXISTS temp.{tabelle}")
        db.execute(f"CREATE TEMP TABLE {tabelle} ({', '.join([*vorhanden, *(s for s in neu if s not in vorhanden)])})")
        db.execute(f"INSERT INTO temp.{tabelle} SELECT {', '.join(felder)} FROM main.{tabelle} WHERE {bedingung[tabelle][0]} ORDER BY rowid",
                   {"story": story, "ts": ts})
    db.execute("UPDATE temp.befunde SET geschlossen = NULL")  # `geschlossen` nennt keinen Zeitpunkt: im Zweifel war der Einwand offen, die Rückgabe zählt
    db.execute("UPDATE temp.aussenschritte SET status = 'anfrage' WHERE entschieden IS NULL OR entschieden > ?", (ts,))
    db.execute(f"UPDATE temp.verben SET status = 'offen' WHERE verb = 'defer' AND EXISTS ({AUFGEHOBEN} > ?)", (ts,))  # belegt erst später aufgehoben


def _stand_weg(db):
    for tabelle in SPALTEN:
        db.execute(f"DROP TABLE IF EXISTS temp.{tabelle}")


def _lage(db, story, ts):
    """Worauf die Story um `ts` nachweislich gewartet hat (Form wie `backlog.wartet`), und was sich nicht belegen lässt. Ein Stück, das heute noch offen ist,
    war es auch damals; das Ende eines erledigten hält die Datenbank nicht verlässlich fest."""
    lage, unklar = {}, []
    schritt = db.execute("SELECT id FROM temp.aussenschritte WHERE status IN ('anfrage', 'in_arbeit') AND art != 'go' ORDER BY rowid").fetchone()
    if schritt:
        lage["aussenschritt"] = schritt["id"]
    for feld, abfrage in (
            ("vorgaengerinnen", "SELECT v.vorgaengerin AS k, e.status FROM story_vorgaenger v LEFT JOIN eintraege e ON e.id = v.vorgaengerin "
                                "WHERE v.story = ? AND v.ts <= ? ORDER BY v.vorgaengerin"),
            ("abhaengigkeiten", "SELECT a.auf_feature AS k, f.status FROM abhaengigkeiten a JOIN eintraege s ON s.parent = a.von_feature "
                                "LEFT JOIN eintraege f ON f.id = a.auf_feature WHERE s.id = ? AND a.status = 'angenommen' AND a.entschieden <= ? ORDER BY a.auf_feature")):
        zeilen = db.execute(abfrage, (story, ts)).fetchall()
        offen = [z["k"] for z in zeilen if (z["status"] or "") not in ENDE]
        if offen:
            lage[feld] = offen
        elif zeilen:
            unklar.append(f"{feld}_ende_unbekannt")
    return lage, unklar


def _sperre(db, story, rot):
    """Die Sperre der Tabelle bei `rot` roten Iterationen, wie `konsequenzautomat.sperre` mit `fakten`, nur mit der vorgegebenen Zahl."""
    if rot < 1:
        return ""
    try:
        basis = konsequenzautomat._impuls_erfuellt_bei(db, story)
        wechsel = db.execute("SELECT 1 FROM eintrag_aenderungen WHERE eintrag = ? AND feld = ? AND vorher = ?",
                             (story, konsequenzautomat.SCHNITT, str(rot))).fetchone() is not None
        fakten = {"rote_iterationen": min(rot, 2) if basis is None else 2 + max(0, rot - basis), "impuls_gegeben": basis is not None,
                  "wechsel_moeglich": wechsel}
        konsequenzautomat.codes_pruefen()
        return konsequenzautomat.GESPERRT.get(konsequenzen.bestimmen("story", "zurueck", fakten)["konsequenz"], "")
    except Exception:  # bewusst breit, wie in `konsequenzautomat.sperre`
        return konsequenzautomat.UNBESTIMMT


def _rote_folge(db, story, runde, ts):
    """1, wenn die rote Folge bis zu diesem Zeitpunkt seit der letzten nicht automatischen Rückgabe (sie setzt die Folge zurück) noch steht, sonst 0: im Zweifel
    zählt die Rückgabe (`konsequenzautomat._roter_lauf`). Gerechnet wie in `prueflauf` je Lauf (gleiche Runde, gleicher Zeitpunkt) über alle seine Prüfungen:
    ganz grün 0, nur grün und Fehler der Infrastruktur unverändert, sonst 1, auch bei einem Zeitlimit. Eine Rückgabe der Art `hauptzweig` kann zählfrei sein
    und die Folge stehen lassen: Sie gilt hier nie als Zurücksetzen."""
    seit = db.execute("SELECT MAX(ts) FROM rueckgaben WHERE eintrag = ? AND automatisch = 0 AND art != 'hauptzweig' AND runde <= ?", (story, runde)).fetchone()[0] or ""
    laeufe = {}
    for z in db.execute("SELECT runde, ts, ergebnis, grund FROM prueflaeufe WHERE story = ? AND runde <= ? AND ts > ? AND ts <= ? ORDER BY rowid",
                        (story, runde, seit, ts)):
        art = "gruen" if z["ergebnis"] == "gruen" else "infra" if z["ergebnis"] == "fehler" and z["grund"] in prueflauf.INFRA else "rot"
        laeufe.setdefault((z["runde"], z["ts"]), set()).add(art)
    folge = 0
    for arten in laeufe.values():
        if "rot" in arten:
            folge = 1
        elif "infra" not in arten:
            folge = 0
    return folge


def _rueckgabe(db, eintrag, r, umsetzung):
    """(Belege, Quelle, Gründe für nicht belegbar, eigene Außenschritte) einer Rückgabe, die nicht vom Takt automatisch gebucht ist."""
    story, ts = eintrag["id"], r["ts"]
    _stand(db, story, ts)
    eigene = [{"id": z["id"], "angelegt_von": z["von"]} for z in db.execute(
        "SELECT * FROM temp.aussenschritte WHERE status IN ('anfrage', 'in_arbeit') AND art != 'go' AND von = ? ORDER BY rowid", (r["von"],)).fetchall()
        if not aussen.misst_an_story(db, z)]  # auf einen Messschritt wartet die Story nicht (`aussen.wartend(mit_abnahme=False)`)
    fest = db.execute("SELECT nachher FROM eintrag_aenderungen WHERE eintrag = ? AND feld = ? AND vorher = ?",
                      (story, konsequenzautomat.UNGEZAEHLT, r["id"])).fetchone()
    if fest:
        _stand_weg(db)
        return json.loads(fest["nachher"]), "festgehalten", [], eigene
    lage, unklar = _lage(db, story, ts)
    # Wer als T-UT zurückgibt, hielt den Claim: `zurueckgeben` lässt sonst nur AM, PO und Prüfzelle zu.
    damals = {"id": story, "runde": r["runde"] - 1, "rote_folge": _rote_folge(db, story, r["runde"] - 1, ts), "claim_agent": r["von"] if r["von"] in umsetzung else ""}
    belege = konsequenzautomat._belege(db, damals, lage, r["art"], r["von"], r["kriterium"], r["ursache"])
    gruende = []
    if not belege:
        if damals["rote_folge"]:
            gruende.append("rote_folge_abgeleitet")
        if db.execute("SELECT 1 FROM temp.befunde t JOIN main.befunde b ON b.id = t.id WHERE t.art = 'einwand' AND t.runde = ? AND t.agent != ? "
                      "AND b.geschlossen IS NOT NULL", (damals["runde"], r["von"])).fetchone():
            gruende.append("einwand_ende_unbekannt")
        if db.execute(f"SELECT 1 FROM temp.verben WHERE verb = 'defer' AND status != 'offen' AND NOT EXISTS ({AUFGEHOBEN} <= ?)", (ts,)).fetchone():
            gruende.append("halt_ende_unbekannt")
        if r["ursache"] == "ohne":
            gruende.append("ursache_fehlt_altbestand")
        if r["art"] == "infra" and not konsequenzautomat._technikfehler(db, damals):
            gruende.append("technikfehler_ohne_lauf")
        if r["ursache"] == konsequenzautomat.WARTE_URSACHE:
            gruende += unklar or ([] if lage else ["warten_nicht_nachweisbar"])
    _stand_weg(db)
    return belege, "nachtraeglich", gruende, eigene


def auswerten(db_pfad):
    """Das Ergebnis als Objekt. Liest nur die Kopie unter `db_pfad` und das Modell; in einer Probe, also ohne jede Schreibtransaktion der Plattform."""
    with kern.probe():
        m = kern.modell()
        umsetzung = {a for team in m["teams"].values() for a in team.get("umsetzung", [])}
        db = _oeffnen(db_pfad)
        try:
            return _auswerten(db, umsetzung)
        finally:
            db.close()


def _auswerten(db, umsetzung):
    stories, unbelegt, eigene_alle = [], [], []
    for eintrag in db.execute("SELECT * FROM eintraege WHERE ebene = 'story' ORDER BY CAST(substr(id, 3) AS INTEGER)").fetchall():
        heute = eintrag["status"] not in ENDE
        rueckgaben = db.execute("SELECT * FROM rueckgaben WHERE eintrag = ? AND automatisch = 0 ORDER BY rowid", (eintrag["id"],)).fetchall()
        ausgenommen = []
        for r in rueckgaben:
            belege, quelle, gruende, eigene = _rueckgabe(db, eintrag, r, umsetzung)
            if eigene:
                eigene_alle.append({"story": eintrag["id"], "heute": heute, "rueckgabe": r["id"], "von": r["von"], "aussenschritte": eigene,
                                    "zaehlt_neu": not belege})
            if not heute:
                continue
            if belege:
                ausgenommen.append({"rueckgabe": r["id"], "ts": r["ts"], "quelle": quelle, "belege": belege})
            elif gruende:
                unbelegt.append({"story": eintrag["id"], "rueckgabe": r["id"], "ts": r["ts"], "art": r["art"], "ursache": r["ursache"], "gruende": gruende})
        alt = max(0, backlog.gezaehlte_runden(eintrag) - 1)
        if not heute or not (alt or ausgenommen):
            continue
        # Warten aus dem Bestand vor S-468 (`backlog.WARTE_BESTAND`) zählt schon alt nicht; nachträglich belegt, darf es nicht ein zweites Mal abgezogen werden.
        schon = min(eintrag[backlog.WARTE_BESTAND], sum(1 for a in ausgenommen if a["quelle"] == "nachtraeglich" and "warten" in a["belege"]))
        neu = max(0, alt - (len(ausgenommen) - schon))
        beim_einschalten = konsequenzautomat.rote_iterationen(eintrag, db)
        stories.append({"story": eintrag["id"], "team": eintrag["team"], "status": eintrag["status"], "rote_alt": alt, "rote_neu": neu,
                        "sperre_alt": _sperre(db, eintrag["id"], alt), "sperre_neu": _sperre(db, eintrag["id"], neu),
                        "rote_beim_einschalten": beim_einschalten, "sperre_beim_einschalten": _sperre(db, eintrag["id"], beim_einschalten),
                        "unterschied": ausgenommen, "schon_nicht_gezaehlt": schon})
    return {
        "stories": stories,
        "gesperrt_alt": [s["story"] for s in stories if s["sperre_alt"]],
        "gesperrt_neu": [s["story"] for s in stories if s["sperre_neu"]],
        "gesperrt_beim_einschalten": [s["story"] for s in stories if s["sperre_beim_einschalten"]],
        "nicht_belegbar": unbelegt,
        "eigener_aussenschritt": {
            "zahl": len(eigene_alle), "zahl_heute": sum(1 for e in eigene_alle if e["heute"]),
            "stories": sorted({e["story"] for e in eigene_alle}),
            "angelegt_von": sorted({a["angelegt_von"] for e in eigene_alle for a in e["aussenschritte"]}),
            "rueckgaben": eigene_alle,
        },
    }


def _commit():
    try:
        lauf = subprocess.run(["git", "-C", str(Path(__file__).resolve().parent), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=30,
                              env=sicherung.git_umgebung())
    except (OSError, subprocess.SubprocessError):
        return ""
    return lauf.stdout.strip() if lauf.returncode == 0 else ""


def main(argv=None):
    parser = argparse.ArgumentParser(description="S-1660: Sperren nach alter und neuer Zählung, nur lesend an einer Kopie.")
    parser.add_argument("--db", required=True, help="Kopie der Datenbank (etwa aus sqlite3 .backup)")
    parser.add_argument("--home", required=True, help="Firma, deren Modell und Konfiguration gelten")
    args = parser.parse_args(argv)
    os.environ["COASE_HOME"] = str(Path(args.home).resolve())
    commit = _commit()
    if not commit:  # ohne Commit wäre das Ergebnis kein Beleg
        print(json.dumps({"fehler": "quelle_fehlt", "text": "commit nicht lesbar"}))
        return 2
    try:
        ergebnis = auswerten(args.db)
    except kern.Verweigert as fehler:
        print(json.dumps({"fehler": fehler.grund}))
        return 2
    except sqlite3.Error as fehler:
        print(json.dumps({"fehler": "quelle_fehlt", "text": str(fehler)}))
        return 2
    kopie = hashlib.sha256(Path(args.db).read_bytes()).hexdigest()
    print(json.dumps({"commit": commit, "db_sha256": kopie, **ergebnis}, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
