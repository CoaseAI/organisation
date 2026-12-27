"""S-608 (G-58, T-51, I-15): Beleg einer erledigten Maßnahme. Nur lesend, im Zweifel ungültig.

Formen: `pfad:<relativer Pfad>` (existiert im Gerüst oder im Hauptzweig eines Produkts), `test:<Datei>::<Knoten>` (Datei existiert dort, der Knoten ist darin
definiert), `regel:<LR-Nummer>` (steht im Modell-Linter des Gerüsts), `kriterium:<Eintrag>:<Schlüssel>` (steht in `kriterien`). Alles andere, auch ein absoluter
Pfad, `..` oder ein Verweis, verweigert `massnahme_beleg_ungueltig`; ein leerer Beleg `massnahme_beleg_fehlt`.
Checked by: `pruefen`; tests/test_c_k9_retro.py."""
import re
import subprocess

import kern

PFAD = re.compile(r"[\w.][\w. -]*(/[\w.][\w. -]*)*")
KNOTEN = re.compile(r"(?:\w+::)*(\w+)")
REGEL = re.compile(r"LR[0-9]{1,3}")
LINTER = "operator/uebergabe/linter/lint_model.py"


def _im_geruest(pfad):
    """Text einer Datei des Gerüsts, "" für einen Ordner, None wenn sie fehlt oder über einen Verweis erreicht wird."""
    wurzel = kern.geruest()
    ort = wurzel
    for teil in pfad.split("/"):
        ort = ort / teil
        if ort.is_symlink():
            return None
    if ort.is_dir():
        return ""
    try:
        return ort.read_text(encoding="utf-8", errors="replace") if ort.is_file() else None
    except OSError:
        return None


def _im_produkt(produkt, pfad):
    import integration
    try:
        zweig = integration.hauptzweig(produkt)
        if not zweig:
            return None
        ort = f"refs/heads/{zweig}"
        zeile = integration._git(integration._repo(produkt), "--literal-pathspecs", "ls-tree", ort, "--", pfad).stdout.splitlines()
        if len(zeile) != 1 or zeile[0].split()[0] == "120000":
            return None
        if zeile[0].split()[1] != "blob":
            return ""
        lauf = integration._git(integration._repo(produkt), "show", f"{ort}:{pfad}")
        return lauf.stdout if lauf.returncode == 0 else None
    except (kern.Verweigert, OSError, subprocess.SubprocessError, IndexError):
        return None


def _inhalte(pfad):
    if not PFAD.fullmatch(pfad) or any(t in ("", ".", "..", ".git") for t in pfad.split("/")):
        return []
    ordner = kern.home() / "produkte"
    produkte = sorted(p.name for p in ordner.iterdir() if p.is_dir() and not p.is_symlink()) if ordner.is_dir() else []
    return [t for t in (_im_geruest(pfad), *(_im_produkt(p, pfad) for p in produkte)) if t is not None]


def _gueltig(db, beleg):
    art, _, wert = beleg.partition(":")
    if art == "pfad":
        return bool(_inhalte(wert))
    if art == "test":
        datei, _, knoten = wert.partition("::")
        treffer = KNOTEN.fullmatch(knoten)
        return treffer is not None and any(re.search(rf"\b(?:def|class)\s+{treffer.group(1)}\b", t) for t in _inhalte(datei))
    if art == "regel":
        return REGEL.fullmatch(wert) is not None and re.search(rf"\b{wert}\b", _im_geruest(LINTER) or "") is not None
    if art == "kriterium":
        eintrag, _, schluessel = wert.partition(":")
        return db.execute("SELECT 1 FROM kriterien WHERE eintrag = ? AND schluessel = ?", (eintrag, schluessel)).fetchone() is not None
    return False


def pruefen(db, beleg):
    """Liefert den bereinigten Beleg. Ruft git, also außerhalb einer Schreibtransaktion."""
    if not isinstance(beleg, str) or not beleg.strip():
        raise kern.Verweigert("massnahme_beleg_fehlt", ersatz="pfad:<Pfad>, test:<Datei>::<Knoten>, regel:<LR-Nummer> oder kriterium:<Eintrag>:<Schlüssel>")
    beleg = beleg.strip()
    if len(beleg) > 500 or "\n" in beleg or "\r" in beleg or not _gueltig(db, beleg):
        raise kern.Verweigert("massnahme_beleg_ungueltig", ersatz="pfad:<Pfad>, test:<Datei>::<Knoten>, regel:<LR-Nummer> oder kriterium:<Eintrag>:<Schlüssel>")
    return beleg
