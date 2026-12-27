#!/bin/sh
# S-830 (Release 0.19.20, PL-35): Release-Skript. Gruender führt es im eigenen Terminal aus; kein Agent ändert laufzeit/konfiguration.json von Hand.
# Aufruf: sh umzug/release.sh --ziel <Firmenordner> --rechner <Kennung, etwa main> [--sicherung <Ordner>]
# Ablauf (fail-closed, in dieser Reihenfolge):
#   R1 Prüfen: laufzeit/konfiguration.json ist da und ein JSON-Objekt; die Kennung ist gültig. Sonst REFUSED, nichts geändert.
#   R2 Sichern: Kopie der Konfiguration nach <Sicherung>/konfiguration-<UTC-Zeit>.json, sha256 von Kopie und Original verglichen. Gelingt das nicht, REFUSED, die Konfiguration bleibt unberührt.
#   R3 Setzen: erst danach "rechner" auf die Kennung setzen (atomar: temporäre Datei im selben Ordner, fsync, alte Rechte, os.replace); andere Schlüssel bleiben.
# Ohne --sicherung gilt <Ziel>/sicherung/release-konfiguration. Das Skript setzt nur den Schlüssel rechner und sonst nichts (keine Rechte, kein Netz).
# Checked by: plattformen/tests/test_s830_release.py
set -eu

verweigern() {
    echo "REFUSED $1${2:+ $2}" >&2
    exit 1
}

ZIEL=""
RECHNER_KENNUNG=""
SICHERUNG=""
PYTHON=${PYTHON:-python3}

while [ $# -gt 0 ]; do
    case "$1" in
        --ziel) [ $# -ge 2 ] || verweigern argument_ohne_wert "$1"; ZIEL=$2; shift 2 ;;
        --rechner) [ $# -ge 2 ] || verweigern argument_ohne_wert "$1"; RECHNER_KENNUNG=$2; shift 2 ;;
        --sicherung) [ $# -ge 2 ] || verweigern argument_ohne_wert "$1"; SICHERUNG=$2; shift 2 ;;
        *) verweigern argument_unbekannt "$1" ;;
    esac
done

[ -n "$ZIEL" ] || verweigern ziel_fehlt "--ziel ist Pflicht."
[ -n "$RECHNER_KENNUNG" ] || verweigern rechner_fehlt "--rechner ist Pflicht, das Skript setzt keinen Standard."
printf '%s' "$RECHNER_KENNUNG" | grep -Eq '^[A-Za-z0-9][A-Za-z0-9._-]*$' || verweigern rechner_ungueltig "--rechner: eine Kennung aus Buchstaben, Ziffern, Punkt, Unterstrich und Bindestrich."
[ -d "$ZIEL" ] || verweigern ziel_unbekannt "$ZIEL"
[ -n "$SICHERUNG" ] || SICHERUNG="$ZIEL/sicherung/release-konfiguration"
KONFIG="$ZIEL/laufzeit/konfiguration.json"

# R1: Konfiguration prüfen (Exit 0 Objekt, 1 sonst).
konfig_ist_objekt() {
    "$PYTHON" -I -c 'import json, sys; d = json.load(open(sys.argv[1], encoding="utf-8")); sys.exit(0 if isinstance(d, dict) else 1)' "$KONFIG" 2>/dev/null
}

# R3: atomar setzen; die Kennung kommt über die Umgebung, nie in den Python-Text.
rechner_setzen() {
    RECHNER_KENNUNG=$RECHNER_KENNUNG "$PYTHON" -I - "$KONFIG" <<'PYTHON'
import json
import os
import sys
import tempfile

p = sys.argv[1]
with open(p, encoding="utf-8") as f:
    d = json.load(f)
if not isinstance(d, dict):
    sys.exit(3)
d["rechner"] = os.environ["RECHNER_KENNUNG"]
modus = os.stat(p).st_mode & 0o777
fd, tmp = tempfile.mkstemp(dir=os.path.dirname(p), prefix=".konfiguration-", suffix=".tmp")
try:
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(json.dumps(d, indent=2, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, modus)
    os.replace(tmp, p)
except BaseException:
    try:
        os.unlink(tmp)
    except FileNotFoundError:
        pass
    raise
PYTHON
}

[ -f "$KONFIG" ] || verweigern konfiguration_fehlt "$KONFIG"
konfig_ist_objekt || verweigern konfiguration_ungueltig "$KONFIG ist kein JSON-Objekt."

# R2: sichern und prüfen, bevor etwas geschrieben wird.
mkdir -p "$SICHERUNG" || verweigern sicherung_nicht_anlegbar "$SICHERUNG"
ZEIT=$(date -u +%Y%m%dT%H%M%SZ)
KOPIE="$SICHERUNG/konfiguration-$ZEIT-$$.json"
[ ! -e "$KOPIE" ] || verweigern sicherung_schon_da "$KOPIE"
cp -p "$KONFIG" "$KOPIE" || verweigern sicherung_fehlgeschlagen "$KOPIE"
SUMME_ORIGINAL=$(sha256sum "$KONFIG" | cut -d' ' -f1)
SUMME_KOPIE=$(sha256sum "$KOPIE" | cut -d' ' -f1)
if [ -z "$SUMME_ORIGINAL" ] || [ "$SUMME_ORIGINAL" != "$SUMME_KOPIE" ]; then
    rm -f "$KOPIE"
    verweigern sicherung_ungleich "$KOPIE"
fi

rechner_setzen || verweigern rechner_setzen_fehlgeschlagen "$KONFIG bleibt wie gesichert: $KOPIE"
echo "OK sicherung=$KOPIE sha256=$SUMME_KOPIE rechner=$RECHNER_KENNUNG"
