#!/bin/sh
# U16c (Umzug WSL, OFFEN.md U16a-F4): Einrichtung einer neuen WSL-Distribution (Ubuntu 24.04) für die Firma. Ersetzt die Abschnitte B und C der
# Checkliste des Probeumzugs, die bisher von Hand liefen. Anleitung: bootstrap/repo-inhalt-und-sicherung.md, Abschnitt U16a.
#
#   Teil 1, als root in der neuen Distribution:
#     sh einrichten.sh teil1 --python-version 3.14.<n> --python-sha256 <sha256 des Quellarchivs> --pyyaml-sha256 <sha256 des Wheels>
#   Teil 2, als Firmenbenutzer, getrennt aufrufbar:
#     sh einrichten.sh teil2 --archiv <Archiv von ./firma sichern> --ziel <leerer Firmenordner> --git-name "<Name>" --git-email "<Adresse>"
#       [--umzug-archiv <Umzugsarchiv von ./firma sicherung umzug>]
#
# Regeln: bricht beim ersten Fehler ab (set -eu); jeder Schritt schreibt eine Zeile `[<Kennung>] <Schritt>: schon da | eingerichtet | ...`;
# ein zweiter Lauf ändert nichts und meldet „schon da“ (jeder Schritt hat einen Wächter, der vorher und nachher prüft). Weigerungen: `REFUSED <grund>`, Exit 2,
# auch während eines Schritts. Kein Dienst lauscht, kein Windows-Laufwerk, kein Takt-Dienst, kein sudo für den Firmenbenutzer. Netz nur in Teil 1 für die
# Paketquellen (apt, das Quellarchiv von Python mit Prüfsumme, das Wheel von PyYAML mit Prüfsumme). Teil 2 arbeitet ohne Netz. Name und Adresse für Git
# kommen nur aus den Argumenten. Die Anmeldung bei Claude Code macht Gruender.
# U16d: Python 3.14 unter /usr/local/bin kann zwei Quellen haben: aus der Quelle gebaut (Teil 1) oder ein Verweis auf ein vorhandenes Python
# (etwa deadsnakes aus /usr/bin). Teil 1 nennt die gefundene Quelle (aufgelöster Pfad). Bau-Pakete gibt es nur für einen Bau, danach nicht mehr.
# U16e: pip für das Wheel kommt aus einem Wegwerf-venv (ein systemweites pip wird weder vorausgesetzt noch installiert). Teil 1 endet nie ohne Zeile:
# `ende` (trap EXIT) meldet jeden Abbruch ohne eigene REFUSED- oder FEHLER-Zeile mit Schritt und Exit-Code und räumt Temp-Ordner, Bau-Pakete eines
# abgebrochenen Baus und einen leer angelegten Ordner der Wheels weg.
# U16f: einzige Ausnahme von „kein Dienst“ ist die Oneshot-Unit coaseai-kein-interop (lauscht nicht, kein Takt-Dienst, sperrt Linux → Windows):
# Teil 1 legt sie an und verknüpft sie in sysinit.target.wants (wie `systemctl enable`, ohne systemctl, nie daemon-reload); sie wirkt erst nach
# `wsl --terminate coase-firma`. Teil 2 verweigert, solange der binfmt-Eintrag WSLInterop registriert ist (`REFUSED wsl_interop_aktiv`).
# U16g: Teil 2 nimmt optional `--umzug-archiv <Datei>` (das Umzugsarchiv aus `./firma sicherung umzug`, U15b/U15c) und reicht es an spawn.py als
# `--umzug-archiv` durch; ohne die Option ruft Teil 2 spawn.py wie bisher. Fehlt die Datei oder ist sie unlesbar, verweigert Teil 2 vor jedem Schreiben.
# U16h: Steht am Ziel schon eine Firma, verweigert Teil 2 mit --umzug-archiv (`REFUSED umzug_archiv_firma_vorhanden`), statt die Option still zu
# übergehen; Teil 1 nennt am Ende den Aufruf von Teil 2 mit --umzug-archiv.
set -eu

FIRMENBENUTZER=coase-firma            # Entscheidung Gruender: Firmenbenutzer ohne sudo im Betrieb
PYTHON_PREFIX=/usr/local              # Entscheidung Gruender: Python 3.14 nach /usr/local/bin
PYTHON=/usr/local/bin/python3
PYYAML=PyYAML==6.0.3                  # wie PYYAML in bootstrap/spawn.py, das venv der Firma installiert genau diese Fassung
RAD=/opt/coaseai/wheels               # lokale Quelle für pip in Teil 2 (PIP_NO_INDEX), damit Teil 2 ohne Netz auskommt
APPARMOR_PROFIL=/etc/apparmor.d/coaseai-bwrap
WSL_CONF=/etc/wsl.conf
# U16f: Unit und ihr Verweis (was `systemctl enable` bei WantedBy=sysinit.target anlegt); der binfmt-Eintrag, den die Unit beim Boot abmeldet.
INTEROP_UNIT=/etc/systemd/system/coaseai-kein-interop.service
INTEROP_VERWEIS=/etc/systemd/system/sysinit.target.wants/coaseai-kein-interop.service
INTEROP_EINTRAG=/proc/sys/fs/binfmt_misc/WSLInterop
# B2: Laufzeitpakete, immer: git, sqlite3, bubblewrap, socat, ca-certificates, python3.12-venv (OPL-136: venv der Prüfumgebung mit Python 3.12).
PAKETE="git sqlite3 bubblewrap socat ca-certificates python3.12-venv"
# B2 (U16d): nur für den Bau von Python aus der Quelle (curl für das Quellarchiv, xz-utils zum Entpacken, ensurepip und venv eingeschlossen).
# Nur bei rotem Python-Wächter, und nur die fehlenden; nach dem Bau wieder entfernt. Der Merker hält fest, welche das Skript installiert hat.
BAU_PAKETE="curl xz-utils build-essential pkg-config libssl-dev zlib1g-dev libffi-dev libbz2-dev liblzma-dev libsqlite3-dev libreadline-dev libncurses-dev uuid-dev libgdbm-dev"
BAU_MERKER=/var/lib/coaseai/bau-pakete
# U16e: Stand für `ende`. Schritt und Text für die Zeile eines Abbruchs, GEMELDET nach einer eigenen REFUSED- oder FEHLER-Zeile, WEGWERF ist der
# Temp-Ordner des laufenden Schritts, BAU_ABBRUCH der Befehl aus python_tun, der die Bau-Pakete aus dem Merker entfernt, RAD_NEU (rad|elter), was
# pyyaml_tun von $RAD neu angelegt hat.
SCHRITT_KENNUNG=teil1
SCHRITT_TEXT="außerhalb eines Schritts"
GEMELDET=""
WEGWERF=""
BAU_ABBRUCH=""
RAD_NEU=""
NUTZUNG="Aufruf: sh einrichten.sh teil1 --python-version 3.14.<n> --python-sha256 <sha256> --pyyaml-sha256 <sha256>
       sh einrichten.sh teil2 --archiv <Archiv> --ziel <Firmenordner> --git-name <Name> --git-email <Adresse> [--umzug-archiv <Umzugsarchiv>] [--rechner <Kennung>]"

verweigern() {
    GEMELDET=1
    echo "REFUSED $1" >&2
    if [ $# -gt 1 ]; then echo "$2" >&2; fi
    exit 2
}

melden() {
    echo "[$1] $2: $3"
}

# Ein Schritt: Ist der Wächter grün, „schon da“ und nichts tun. Sonst tun und den Wächter noch einmal fragen; bleibt er rot, Abbruch.
schritt() {
    s_kennung=$1
    s_text=$2
    s_waechter=$3
    s_tun=$4
    SCHRITT_KENNUNG=$s_kennung
    SCHRITT_TEXT=$s_text
    if "$s_waechter"; then
        melden "$s_kennung" "$s_text" "schon da"
        SCHRITT_KENNUNG=teil1
        SCHRITT_TEXT="außerhalb eines Schritts"
        return 0
    fi
    "$s_tun"
    if ! "$s_waechter"; then
        GEMELDET=1
        echo "FEHLER [$s_kennung] $s_text: nach dem Einrichten nicht wie verlangt, Exit 1" >&2
        exit 1
    fi
    melden "$s_kennung" "$s_text" "eingerichtet"
    SCHRITT_KENNUNG=teil1
    SCHRITT_TEXT="außerhalb eines Schritts"
}

# U16e: läuft bei jedem Ende von Teil 1 (trap EXIT). Ein Abbruch ohne eigene Zeile (etwa über `set -e` mitten in einem Schritt) bekommt eine Zeile
# `FEHLER [<Schritt>] <Text>: abgebrochen mit Exit <n>`. Danach weg: der Temp-Ordner des Schritts, die Bau-Pakete eines abgebrochenen Baus (Befehl aus
# python_tun, nur was im Merker steht) und ein von pyyaml_tun leer angelegter Ordner der Wheels. Der Exit-Code bleibt.
ende() {
    e_code=$?
    trap - EXIT
    if [ "$e_code" -ne 0 ] && [ -z "${GEMELDET:-}" ]; then
        echo "FEHLER [${SCHRITT_KENNUNG:-teil1}] ${SCHRITT_TEXT:-außerhalb eines Schritts}: abgebrochen mit Exit $e_code" >&2
    fi
    if [ -n "${WEGWERF:-}" ]; then
        rm -rf "$WEGWERF" || true
    fi
    if [ -n "${BAU_ABBRUCH:-}" ] && [ -s "$BAU_MERKER" ]; then
        eval "$BAU_ABBRUCH" || echo "FEHLER [B2] Bau-Pakete für Python: nach dem Abbruch nicht entfernt, sie stehen weiter in $BAU_MERKER" >&2
    fi
    if [ -n "${RAD_NEU:-}" ]; then
        rmdir "$RAD" 2>/dev/null || true
        if [ "$RAD_NEU" = elter ]; then
            rmdir "${RAD%/*}" 2>/dev/null || true
        fi
    fi
    exit "$e_code"
}

ist_sha256() {
    printf '%s' "$1" | grep -Eq '^[0-9a-f]{64}$'
}

# --- Teil 1 (root) --------------------------------------------------------

paket_da() {
    # shellcheck disable=SC2016  # ${Status} ist das Feld von dpkg-query, keine Variable der Shell
    p_stand=$(dpkg-query -W -f='${Status}' "$1" 2>/dev/null || true)
    [ "$p_stand" = "install ok installed" ]
}

pakete_da() {
    for p_name in $PAKETE; do
        paket_da "$p_name" || return 1
    done
}

pakete_tun() {
    DEBIAN_FRONTEND=noninteractive apt-get update -q
    # shellcheck disable=SC2086  # die Liste soll in Wörter zerfallen
    DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends $PAKETE
}

# U16d: Ein vorhandenes Python gilt als „schon da“, wenn es 3.14.x ist und venv, ensurepip, ssl, sqlite3 importiert, gleich ob aus der Quelle gebaut
# oder als Verweis auf ein anderes Python 3.14 (etwa deadsnakes). Die genaue Version zählt nur für einen Bau.
python_da() {
    [ -x "$PYTHON" ] || return 1
    py_stand=$("$PYTHON" -I -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || true)
    [ "$py_stand" = "3.14" ] || return 1
    "$PYTHON" -I -c 'import venv, ensurepip, ssl, sqlite3' >/dev/null 2>&1
}

# U16d: nennt die Quelle des Pythons unter $PYTHON (aufgelöster Pfad und Version).
python_quelle() {
    SCHRITT_KENNUNG=B2
    SCHRITT_TEXT="Python-Quelle"
    q_echt=$("$PYTHON" -I -c 'import os, sys; print(os.path.realpath(sys.argv[1]))' "$PYTHON")
    q_version=$("$PYTHON" -I -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])')
    case "$q_echt" in
        "$PYTHON_PREFIX"/*) q_art="unter $PYTHON_PREFIX, aus der Quelle gebaut" ;;
        *) q_art="Verweis von $PYTHON auf ein Python außerhalb von $PYTHON_PREFIX, etwa deadsnakes" ;;
    esac
    melden B2 "Python-Quelle" "$q_echt (Python $q_version, $q_art)"
}

python_tun() {
    # U16d: Bau-Pakete nur für diesen Bau. Was fehlt, kommt zuerst in den Merker, dann wird es installiert und nach dem Bau mit allem aus dem Merker
    # wieder entfernt. Scheitert der Bau, bleibt der Merker, und der nächste erfolgreiche Bau entfernt auch diese Pakete.
    # U16e (5c): Bricht python_tun ab (falsche Prüfsumme, gescheiterter Bau, jeder Fehler über `set -e`), entfernt `ende` alles aus dem Merker mit diesem
    # Befehl; der Merker steht vor jedem Installieren. Nur nach Erfolg wird der Befehl zurückgenommen.
    install -d -m 755 "${BAU_MERKER%/*}"
    # shellcheck disable=SC2016  # der Befehl wird erst in `ende` ausgewertet, die Liste soll dort in Wörter zerfallen
    BAU_ABBRUCH='b_weg=$(sort -u "$BAU_MERKER" | paste -s -d " " -) && DEBIAN_FRONTEND=noninteractive apt-get purge -y -q --auto-remove $b_weg && rm -f "$BAU_MERKER" && melden B2 "Bau-Pakete für Python" "nach dem Abbruch entfernt: $b_weg"'
    py_fehlend=""
    for b_name in $BAU_PAKETE; do
        paket_da "$b_name" || py_fehlend="$py_fehlend $b_name"
    done
    if [ -n "$py_fehlend" ]; then
        # shellcheck disable=SC2086  # die Liste soll in Wörter zerfallen
        printf '%s\n' $py_fehlend >>"$BAU_MERKER"
        DEBIAN_FRONTEND=noninteractive apt-get update -q
        # shellcheck disable=SC2086  # die Liste soll in Wörter zerfallen
        DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends $py_fehlend
        melden B2 "Bau-Pakete für Python" "installiert:$py_fehlend"
    fi
    py_bau=$(mktemp -d)
    WEGWERF=$py_bau
    py_archiv="$py_bau/Python-$PY_VERSION.tar.xz"
    curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' --tlsv1.2 \
        -o "$py_archiv" "https://www.python.org/ftp/python/$PY_VERSION/Python-$PY_VERSION.tar.xz"
    if ! echo "$PY_SHA256  $py_archiv" | sha256sum -c --status -; then
        rm -rf "$py_bau"
        verweigern python_pruefsumme_falsch "Das Quellarchiv passt nicht zu --python-sha256; nichts installiert."
    fi
    tar -xJf "$py_archiv" -C "$py_bau" --no-same-owner
    py_log="$py_bau/bau.log"
    if ! ( cd "$py_bau/Python-$PY_VERSION" && ./configure --prefix="$PYTHON_PREFIX" --with-ensurepip=install && make -j"$(nproc)" && make install ) >"$py_log" 2>&1; then
        tail -n 40 "$py_log" >&2
        rm -rf "$py_bau"
        GEMELDET=1
        echo "FEHLER [B2] Python $PY_VERSION: Bau aus der Quelle gescheitert, Exit 1" >&2
        exit 1
    fi
    rm -rf "$py_bau"
    WEGWERF=""
    if [ -s "$BAU_MERKER" ]; then
        py_entfernen=$(sort -u "$BAU_MERKER" | paste -s -d ' ' -)
        # shellcheck disable=SC2086  # die Liste soll in Wörter zerfallen
        DEBIAN_FRONTEND=noninteractive apt-get purge -y -q --auto-remove $py_entfernen
        rm -f "$BAU_MERKER"
        melden B2 "Bau-Pakete für Python" "nach dem Bau entfernt: $py_entfernen"
    fi
    BAU_ABBRUCH=""
}

pyyaml_da() {
    y_version=${PYYAML#*==}
    for y_rad in "$RAD"/[Pp][Yy][Yy][Aa][Mm][Ll]-"$y_version"-*.whl; do
        [ -f "$y_rad" ] || continue
        y_summe=$(sha256sum "$y_rad" | cut -d ' ' -f 1)
        if [ "$y_summe" = "$YAML_SHA256" ]; then
            return 0
        fi
    done
    return 1
}

pyyaml_tun() {
    # U16e: Erst alles im Temp-Ordner (Wegwerf-venv, Download, Prüfsumme), erst dann $RAD anlegen und das Wheel ablegen. Ein systemweites pip wird nicht
    # vorausgesetzt (deadsnakes bringt keins mit) und nicht installiert; pip kommt aus dem venv, das `ende` mit dem Temp-Ordner wegräumt.
    y_tmp=$(mktemp -d)
    WEGWERF=$y_tmp
    printf '%s --hash=sha256:%s\n' "$PYYAML" "$YAML_SHA256" >"$y_tmp/anforderung.txt"
    y_code=0
    "$PYTHON" -I -m venv "$y_tmp/v" >"$y_tmp/venv.log" 2>&1 || y_code=$?
    if [ "$y_code" -ne 0 ] || [ ! -x "$y_tmp/v/bin/pip" ]; then
        tail -n 20 "$y_tmp/venv.log" >&2
        GEMELDET=1
        echo "FEHLER [B2] $PYYAML: Wegwerf-venv mit pip nicht angelegt ($PYTHON -m venv endete mit $y_code), Exit 1; nichts unter $RAD abgelegt" >&2
        exit 1
    fi
    "$y_tmp/v/bin/pip" download --quiet --disable-pip-version-check --no-deps --only-binary=:all: \
        --require-hashes -r "$y_tmp/anforderung.txt" -d "$y_tmp/rad" >"$y_tmp/pip.log" 2>&1 || y_code=$?
    if [ "$y_code" -ne 0 ]; then
        if grep -q 'DO NOT MATCH THE HASHES' "$y_tmp/pip.log"; then
            verweigern pyyaml_pruefsumme_falsch "Das Wheel von $PYYAML passt nicht zu --pyyaml-sha256 (pip endete mit $y_code); nichts unter $RAD abgelegt."
        fi
        tail -n 20 "$y_tmp/pip.log" >&2
        GEMELDET=1
        echo "FEHLER [B2] $PYYAML: pip download endete mit $y_code, Exit 1; nichts unter $RAD abgelegt" >&2
        exit 1
    fi
    y_zahl=0
    for y_rad in "$y_tmp"/rad/*.whl; do
        [ -f "$y_rad" ] || continue
        y_summe=$(sha256sum "$y_rad" | cut -d ' ' -f 1)
        [ "$y_summe" = "$YAML_SHA256" ] || verweigern pyyaml_pruefsumme_falsch "${y_rad##*/} passt nicht zu --pyyaml-sha256; nichts unter $RAD abgelegt."
        y_zahl=$((y_zahl + 1))
    done
    if [ "$y_zahl" -ne 1 ]; then
        GEMELDET=1
        echo "FEHLER [B2] $PYYAML: pip lieferte $y_zahl Wheels statt genau eines, Exit 1; nichts unter $RAD abgelegt" >&2
        exit 1
    fi
    if [ ! -d "$RAD" ]; then
        RAD_NEU=rad
        [ -d "${RAD%/*}" ] || RAD_NEU=elter
        install -d -m 755 "$RAD"
    fi
    install -m 644 "$y_tmp"/rad/*.whl "$RAD"/
    RAD_NEU=""
    rm -rf "$y_tmp"
    WEGWERF=""
}

benutzer_da() {
    id -u "$FIRMENBENUTZER" >/dev/null 2>&1
}

benutzer_tun() {
    useradd --create-home --user-group --shell /bin/bash "$FIRMENBENUTZER"
}

# Kein sudo-Recht: nur prüfen, nie vergeben und nie still entziehen.
ohne_sudo_pruefen() {
    SCHRITT_KENNUNG=B2
    SCHRITT_TEXT="kein sudo für $FIRMENBENUTZER"
    for g_name in $(id -nG "$FIRMENBENUTZER"); do
        case "$g_name" in
            sudo|admin|wheel|root) verweigern firmenbenutzer_mit_sudo "$FIRMENBENUTZER ist in der Gruppe $g_name. Das entscheidet Gruender, das Skript ändert es nicht." ;;
        esac
    done
    if grep -rqsw -- "$FIRMENBENUTZER" /etc/sudoers /etc/sudoers.d; then
        verweigern firmenbenutzer_mit_sudo "$FIRMENBENUTZER steht in /etc/sudoers oder /etc/sudoers.d."
    fi
    melden B2 "kein sudo für $FIRMENBENUTZER" "geprüft"
}

heim() {
    getent passwd "$FIRMENBENUTZER" | cut -d : -f 6
}

# B3 vorbereitend: Auto-Update aus (Entscheidung Gruender 12.12., DISABLE_AUTOUPDATER=1). Installation und Anmeldung macht Gruender.
claude_da() {
    c_datei="$(heim)/.claude/settings.json"
    [ -f "$c_datei" ] || return 1
    "$PYTHON" -I -c 'import json, sys; sys.exit(0 if json.load(open(sys.argv[1], encoding="utf-8")).get("env", {}).get("DISABLE_AUTOUPDATER") == "1" else 1)' "$c_datei" 2>/dev/null
}

claude_tun() {
    c_heim=$(heim)
    if [ -e "$c_heim/.claude/settings.json" ]; then
        verweigern claude_einstellungen_vorhanden "$c_heim/.claude/settings.json gibt es schon ohne DISABLE_AUTOUPDATER=1 unter env. Von Hand eintragen, das Skript überschreibt nichts."
    fi
    install -d -o "$FIRMENBENUTZER" -g "$FIRMENBENUTZER" -m 700 "$c_heim/.claude"
    c_tmp=$(mktemp)
    printf '{\n  "env": {\n    "DISABLE_AUTOUPDATER": "1"\n  }\n}\n' >"$c_tmp"
    install -o "$FIRMENBENUTZER" -g "$FIRMENBENUTZER" -m 600 "$c_tmp" "$c_heim/.claude/settings.json"
    rm -f "$c_tmp"
}

# Eintrag 107: die Ausnahme gilt nur für das Programm /usr/bin/bwrap. Keine systemweite Abschaltung. Unter WSL ist AppArmor nicht aktiv
# (Nachtrag 11.12.); dann liegt die Regel bereit und ist ohne Wirkung.
apparmor_profil() {
    cat <<'APPARMOR'
# coaseAI (Eintrag 107): unprivilegierte Benutzer-Namensräume nur für /usr/bin/bwrap. Angelegt von umzug/einrichten.sh.
abi <abi/4.0>,
include <tunables/global>

profile coaseai-bwrap /usr/bin/bwrap flags=(unconfined) {
  userns,
}
APPARMOR
}

apparmor_aktiv() {
    a_an=$(cat /sys/module/apparmor/parameters/enabled 2>/dev/null || true)
    [ "$a_an" = "Y" ] && command -v apparmor_parser >/dev/null 2>&1
}

apparmor_da() {
    [ -f "$APPARMOR_PROFIL" ] && apparmor_profil | cmp -s - "$APPARMOR_PROFIL"
}

apparmor_tun() {
    a_tmp=$(mktemp)
    apparmor_profil >"$a_tmp"
    install -m 644 "$a_tmp" "$APPARMOR_PROFIL"
    rm -f "$a_tmp"
    if apparmor_aktiv; then
        apparmor_parser -r "$APPARMOR_PROFIL"
    fi
}

# B5: Werte wie bootstrap/vorlagen/linux/wsl.conf (Entscheidung Gruender 10.12., Frage 10).
wsl_conf_inhalt() {
    cat <<'WSLCONF'
# /etc/wsl.conf der Firma, angelegt von umzug/einrichten.sh nach bootstrap/vorlagen/linux/wsl.conf. Gilt erst nach `wsl --shutdown` auf der Windows-Seite.
[boot]
systemd=true

[interop]
enabled=false
appendWindowsPath=false

[automount]
enabled=false
mountFsTab=false

[gpu]
enabled=false
WSLCONF
}

wsl_conf_da() {
    [ -f "$WSL_CONF" ] || return 1
    # Grün nur mit der Antwort `gruen` des Programms: ein leeres oder fehlendes Programm ist rot, nicht grün.
    w_urteil=$(wsl_conf_soll | awk -v modus=pruefen "$(wsl_conf_programm)" - "$WSL_CONF" 2>/dev/null || true)
    [ "$w_urteil" = gruen ]
}

# U16d: verlangt sind die Schlüssel der Vorlage und `[user] default=<Firmenbenutzer>` (die Distribution entstand per `wsl --import`, ihr Standardbenutzer
# ist sonst root). Je Zeile: Abschnitt, Schlüssel, Wert, getrennt durch Tabulatoren.
wsl_conf_soll() {
    wsl_conf_inhalt | awk '/^\[/ { a = substr($0, 2, length($0) - 2); next } /=/ && !/^#/ { i = index($0, "="); print a "\t" substr($0, 1, i - 1) "\t" substr($0, i + 1) }'
    printf 'user\tdefault\t%s\n' "$FIRMENBENUTZER"
}

# U16d: kleiner INI-Bearbeiter. Erste Eingabe: die verlangten Schlüssel (wsl_conf_soll), zweite: die Datei. `pruefen`: Exit 0, wenn jeder verlangte Schlüssel
# den Wert hat (bei doppelten zählt der letzte). `schreiben`: die Datei mit allen Zeilen, Kommentaren und fremden Schlüsseln; ein verlangter Schlüssel mit
# anderem Wert wird ersetzt, ein fehlender am Ende seines Abschnitts ergänzt, ein fehlender Abschnitt am Ende angefügt.
wsl_conf_programm() {
    cat <<'WSLAWK'
function nachtragen(a,    i, k) {
    if (!(a in zahl)) return
    for (i = 1; i <= zahl[a]; i++) {
        k = name[a, i]
        if (!((a, k) in gesehen)) { print k "=" soll[a, k]; gesehen[a, k] = 1 }
    }
    erledigt[a] = 1
}
NR == FNR {
    split($0, f, "\t")
    if (!(f[1] in zahl)) { zahl[f[1]] = 0; folge[++abschnitte] = f[1] }
    zahl[f[1]]++
    name[f[1], zahl[f[1]]] = f[2]
    soll[f[1], f[2]] = f[3]
    next
}
{
    t = $0
    sub(/\r$/, "", t); sub(/^[ \t]+/, "", t); sub(/[ \t]+$/, "", t)
    if (substr(t, 1, 1) == "[") {
        if (modus == "schreiben") nachtragen(abschnitt)
        abschnitt = t; sub(/^\[[ \t]*/, "", abschnitt); sub(/[ \t]*\].*$/, "", abschnitt)
        if (modus == "schreiben") { print $0; gedruckt = 1 }
        next
    }
    i = index(t, "=")
    if (i > 1 && substr(t, 1, 1) != "#" && substr(t, 1, 1) != ";") {
        k = substr(t, 1, i - 1); sub(/[ \t]+$/, "", k)
        v = substr(t, i + 1); sub(/^[ \t]+/, "", v)
        if ((abschnitt, k) in soll) {
            ist[abschnitt, k] = v
            gesehen[abschnitt, k] = 1
            if (modus == "schreiben" && v != soll[abschnitt, k]) { print k "=" soll[abschnitt, k]; gedruckt = 1; next }
        }
    }
    if (modus == "schreiben") { print $0; gedruckt = 1 }
}
END {
    if (modus == "schreiben") {
        nachtragen(abschnitt)
        for (j = 1; j <= abschnitte; j++) {
            a = folge[j]
            if (a in erledigt) continue
            if (gedruckt) print ""
            print "[" a "]"
            gedruckt = 1
            nachtragen(a)
        }
        exit 0
    }
    for (j = 1; j <= abschnitte; j++) {
        a = folge[j]
        for (i = 1; i <= zahl[a]; i++) {
            k = name[a, i]
            if (!((a, k) in ist) || ist[a, k] != soll[a, k]) exit 1
        }
    }
    print "gruen"
    exit 0
}
WSLAWK
}

wsl_conf_tun() {
    w_quelle=/dev/null
    if [ -e "$WSL_CONF" ]; then
        w_quelle=$WSL_CONF
        if [ ! -e "$WSL_CONF.vor-einrichten" ]; then
            cp -p "$WSL_CONF" "$WSL_CONF.vor-einrichten"
        fi
    fi
    wsl_conf_soll | awk -v modus=schreiben "$(wsl_conf_programm)" - "$w_quelle" >"$WSL_CONF.neu"
    if [ ! -s "$WSL_CONF.neu" ]; then
        rm -f "$WSL_CONF.neu"
        GEMELDET=1
        echo "FEHLER [B5] $WSL_CONF: kein neuer Inhalt, die Datei bleibt unverändert, Exit 1" >&2
        exit 1
    fi
    chmod 644 "$WSL_CONF.neu"
    mv "$WSL_CONF.neu" "$WSL_CONF"
}

# U16f (Messung Main 13.12.): Trotz `[interop] enabled=false` registriert WSL beim Boot den binfmt-Eintrag WSLInterop (interpreter /init, magic MZ);
# eine Datei, die mit „MZ“ beginnt, hing dann in /init, statt abgelehnt zu werden. Die Unit meldet ihn beim Boot ab, vor sysinit.target; danach endet
# execv einer solchen Datei sofort mit ENOEXEC. Grenze: wsl.exe von Windows in die Distribution bleibt möglich, gesperrt ist nur Linux → Windows.
interop_unit() {
    cat <<'INTEROP'
# coaseAI (U16f): meldet den binfmt-Eintrag WSLInterop beim Boot ab, damit Linux keine Windows-Programme startet (Linux -> Windows).
# Angelegt von umzug/einrichten.sh, verknuepft ueber /etc/systemd/system/sysinit.target.wants/coaseai-kein-interop.service. Lauscht nicht, kein Takt-Dienst.
# Umkehr (als root): rm /etc/systemd/system/sysinit.target.wants/coaseai-kein-interop.service /etc/systemd/system/coaseai-kein-interop.service,
# dann auf der Windows-Seite wsl --terminate coase-firma; beim naechsten Start registriert WSL den Eintrag wieder.
[Unit]
DefaultDependencies=no
After=systemd-binfmt.service proc-sys-fs-binfmt_misc.mount
Before=sysinit.target

[Service]
Type=oneshot
ExecStart=/bin/sh -c 'test -e /proc/sys/fs/binfmt_misc/WSLInterop && echo -1 > /proc/sys/fs/binfmt_misc/WSLInterop || true'

[Install]
WantedBy=sysinit.target
INTEROP
}

# Grün nur, wenn die Unit eine Datei (keine Verknüpfung) mit genau diesem Inhalt ist und der Verweis genau auf sie zeigt.
interop_da() {
    [ -f "$INTEROP_UNIT" ] && [ ! -L "$INTEROP_UNIT" ] && interop_unit | cmp -s - "$INTEROP_UNIT" || return 1
    [ -L "$INTEROP_VERWEIS" ] && [ "$(readlink "$INTEROP_VERWEIS")" = "../${INTEROP_UNIT##*/}" ]
}

# Schreibt die Unit nur bei anderem Inhalt; der Verweis entsteht ohne systemctl (kein daemon-reload, die Unit läuft am laufenden System nicht).
interop_tun() {
    if [ -L "$INTEROP_UNIT" ]; then
        verweigern interop_unit_verknuepfung "$INTEROP_UNIT ist eine Verknüpfung (etwa maskiert). Das entscheidet Gruender, das Skript ändert es nicht."
    fi
    if [ -e "$INTEROP_VERWEIS" ] && [ ! -L "$INTEROP_VERWEIS" ]; then
        verweigern interop_verweis_belegt "$INTEROP_VERWEIS gibt es schon, aber nicht als Verknüpfung. Von Hand prüfen, das Skript überschreibt nichts."
    fi
    if ! { [ -f "$INTEROP_UNIT" ] && interop_unit | cmp -s - "$INTEROP_UNIT"; }; then
        i_tmp=$(mktemp)
        WEGWERF=$i_tmp
        interop_unit >"$i_tmp"
        install -m 644 "$i_tmp" "$INTEROP_UNIT"
        rm -f "$i_tmp"
        WEGWERF=""
    fi
    install -d -m 755 "${INTEROP_VERWEIS%/*}"
    ln -sfn "../${INTEROP_UNIT##*/}" "$INTEROP_VERWEIS"
}

teil1() {
    PY_VERSION=""
    PY_SHA256=""
    YAML_SHA256=""
    while [ $# -gt 0 ]; do
        case "$1" in
            --python-version) [ $# -ge 2 ] || verweigern argument_ohne_wert "$1"; PY_VERSION=$2; shift 2 ;;
            --python-sha256) [ $# -ge 2 ] || verweigern argument_ohne_wert "$1"; PY_SHA256=$2; shift 2 ;;
            --pyyaml-sha256) [ $# -ge 2 ] || verweigern argument_ohne_wert "$1"; YAML_SHA256=$2; shift 2 ;;
            *) verweigern argument_unbekannt "$1" ;;
        esac
    done
    # Version und Prüfsummen setzt Gruender nach python.org und PyPI; das Skript rät keine.
    printf '%s' "$PY_VERSION" | grep -Eq '^3\.14\.[0-9]+$' || verweigern python_version_ungueltig "--python-version 3.14.<n> ist Pflicht."
    ist_sha256 "$PY_SHA256" || verweigern python_sha256_ungueltig "--python-sha256 mit 64 Hexzeichen (klein) ist Pflicht."
    ist_sha256 "$YAML_SHA256" || verweigern pyyaml_sha256_ungueltig "--pyyaml-sha256 mit 64 Hexzeichen (klein) ist Pflicht ($PYYAML, Wheel für cp314 und diese Plattform)."
    [ "$(id -u)" -eq 0 ] || verweigern teil1_nicht_als_root "Teil 1 läuft als root in der neuen Distribution."

    # U16e: ab hier endet Teil 1 nie ohne Zeile und räumt bei jedem Ende auf.
    trap ende EXIT
    schritt B2 "Pakete (git, sqlite3, bubblewrap, socat, ca-certificates)" pakete_da pakete_tun
    schritt B2 "Python 3.14 unter $PYTHON_PREFIX/bin (gebaut wird nur, wenn es fehlt: $PY_VERSION)" python_da python_tun
    python_quelle
    schritt B2 "$PYYAML als Wheel unter $RAD" pyyaml_da pyyaml_tun
    schritt B2 "Benutzer $FIRMENBENUTZER" benutzer_da benutzer_tun
    ohne_sudo_pruefen
    schritt B2 "AppArmor-Ausnahme nur für /usr/bin/bwrap (Eintrag 107)" apparmor_da apparmor_tun
    if ! apparmor_aktiv; then
        melden B2 "AppArmor" "nicht aktiv, die Regel liegt bereit und ist ohne Wirkung (Nachtrag zu Eintrag 107)"
    fi
    schritt B3 "Claude Code für $FIRMENBENUTZER: Auto-Update aus (DISABLE_AUTOUPDATER=1)" claude_da claude_tun
    schritt B5 "$WSL_CONF (systemd an, Interop und automount aus, Standardbenutzer $FIRMENBENUTZER)" wsl_conf_da wsl_conf_tun
    schritt B5 "Unit coaseai-kein-interop (WSLInterop beim Boot abmelden, Linux → Windows)" interop_da interop_tun

    echo "Teil 1 fertig. Schritte für Gruender:"
    echo "  1. Auf der Windows-Seite: wsl --shutdown, dann die Distribution neu starten (erst dann gilt $WSL_CONF)."
    echo "     Ebenso wirkt die Unit coaseai-kein-interop erst nach wsl --terminate coase-firma (oder wsl --shutdown); bis dahin verweigert Teil 2 mit wsl_interop_aktiv."
    echo "  2. B3: Als $FIRMENBENUTZER Claude Code installieren (nativer Installer nach der Doku von Anthropic), claude starten und anmelden; claude --version notieren."
    echo "  3. Als $FIRMENBENUTZER Teil 2: sh einrichten.sh teil2 --archiv <Archiv> --umzug-archiv <Umzugsarchiv> --ziel <Firmenordner> --git-name \"<Name>\" --git-email \"<Adresse>\" --rechner <Kennung>"
    echo "     --rechner nennt diesen Rechner (etwa main); ohne den Schlüssel rechner in laufzeit/konfiguration.json verweigern Messläufe (konfiguration_fehlt)."
    echo "     Beim Umzug beide Dateien aus ./firma sicherung umzug (sonst fehlen laufzeit/detail/ und laufzeit/laeufe/); --umzug-archiv nur weglassen, wenn es kein Umzugsarchiv gibt."
}

# --- Teil 2 (Firmenbenutzer) ----------------------------------------------

firma_da() {
    [ -f "$ZIEL/firma" ] && [ -d "$ZIEL/geruest/.git" ] && [ -d "$ZIEL/laufzeit" ]
}

stop_da() {
    [ -e "$ZIEL/laufzeit/STOP" ]
}

stop_tun() {
    ( cd "$ZIEL" && ./firma stop )
}

# U16d: der aufgelöste Pfad, auch für einen Ziel-Ordner, den es noch nicht gibt: der längste vorhandene Anfang physisch (`cd -P`, Verknüpfungen
# aufgelöst), der Rest Wort für Wort, `.` und `..` aufgelöst wie beim späteren Anlegen. Exit 1, wenn der vorhandene Anfang nicht betretbar ist.
# U16e: Ein Verweis, den es gibt, dessen Ziel aber nicht (ins Leere), zählt mit seinem Ziel; sonst käme ein Verweis auf ein Windows-Laufwerk an der
# Sperre vorbei. Mehr als 40 Verweise (etwa ein Kreis) oder ein unlesbarer Verweis: Exit 1.
pfad_real() {
    r_pfad=$1
    r_rest=""
    r_verweise=0
    while [ ! -d "$r_pfad" ]; do
        if [ -L "$r_pfad" ]; then
            r_verweise=$((r_verweise + 1))
            [ "$r_verweise" -le 40 ] || return 1
            r_ziel=$(readlink "$r_pfad") || return 1
            case "$r_ziel" in
                /*) r_pfad=$r_ziel ;;
                *) r_pfad="${r_pfad%/*}/$r_ziel" ;;
            esac
            continue
        fi
        r_rest="/${r_pfad##*/}$r_rest"
        r_pfad=${r_pfad%/*}
        [ -n "$r_pfad" ] || r_pfad=/
    done
    r_basis=$(cd -P "$r_pfad" 2>/dev/null && pwd -P) || return 1
    printf '%s%s' "$r_basis" "$r_rest" | awk -F / 'BEGIN { RS = "\001" } { n = 0; for (i = 1; i <= NF; i++) { if ($i == "" || $i == ".") continue; if ($i == "..") { if (n > 0) n--; continue } s[++n] = $i } o = ""; for (i = 1; i <= n; i++) o = o "/" s[i]; print (o == "" ? "/" : o) }'
}

# C1: Gerüst aus dem Bündel im Archiv; nur manifest.json und geruest.bundle, nur Dateien, mit dem Filter `data` von tarfile.
# U16d: Weigerungen enden mit Exit 2 wie überall (Python meldet sie mit Exit 3, die Shell gibt sie als REFUSED weiter).
geruest_holen() {
    g_code=0
    "$PYTHON" -I - "$ARCHIV" "$QUELLE" <<'PYTHON' || g_code=$?
import sys
import tarfile
from pathlib import PurePosixPath

archiv, ziel = sys.argv[1], sys.argv[2]
namen = {"manifest.json", "geruest.bundle"}
with tarfile.open(archiv, "r:gz") as tar:
    wahl = [m for m in tar.getmembers() if str(PurePosixPath(m.name)) in namen and m.isfile()]
    if sorted(str(PurePosixPath(m.name)) for m in wahl) != sorted(namen):
        sys.exit(3)
    tar.extractall(ziel, members=wahl, filter="data")
PYTHON
    case "$g_code" in
        0) ;;
        3) verweigern archiv_ohne_geruest "Das Archiv enthält nicht genau manifest.json und geruest.bundle als Dateien." ;;
        *) echo "FEHLER [C1] Gerüst aus dem Archiv: Python endete mit $g_code" >&2; exit 1 ;;
    esac
    # U16d: ein Manifest ohne Feld `commit` (oder kein JSON-Objekt) ist eine Weigerung, kein Traceback.
    g_commit=$("$PYTHON" -I -c 'import json, sys; d = json.load(open(sys.argv[1], encoding="utf-8")); c = d.get("commit") if isinstance(d, dict) else None; print(c if isinstance(c, str) else "")' "$QUELLE/manifest.json" 2>/dev/null || true)
    printf '%s' "$g_commit" | grep -Eq '^[0-9a-f]{7,64}$' || verweigern manifest_ohne_commit
    GIT_TERMINAL_PROMPT=0 git clone --quiet "$QUELLE/geruest.bundle" "$QUELLE/geruest"
    git -C "$QUELLE/geruest" checkout --quiet "$g_commit"
}

# S-807: Wächter und Tat zum Schlüssel `rechner`. O168 (OPL-168): beide über die Verben der Firma, kein eigenes Python mehr. Der Wächter liest mit
# `./firma rechner zeigen` (grün nur bei genau diesem Wert), die Tat schreibt mit `./firma rechner setzen <Kennung> --mensch gruender` (nur Gruender im eigenen
# Terminal, auch unter STOP). Die Kennung geht als Argument, nie in einen Programmtext.
rechner_da() {
    r_soll=$(printf 'DECIDED\n{"rechner": "%s"}' "$RECHNER_KENNUNG")
    r_ist=$(cd "$ZIEL" && ./firma rechner zeigen 2>/dev/null) || return 1
    [ "$r_ist" = "$r_soll" ]
}

# FR-313 B2, seit O168 in der Plattform (`container_lauf.rechner_schreiben`): atomar (temporäre Datei im selben Ordner, fsync, os.replace); bricht es ab,
# bleibt die alte Datei ganz. Kein JSON-Objekt: Exit 3, nichts geschrieben. Die Antwort des Verbs steht nur bei einem Fehler da (auf stderr), mit seinem Exit-Code.
rechner_tun() {
    r_code=0
    r_aus=$(cd "$ZIEL" && ./firma rechner setzen "$RECHNER_KENNUNG" --mensch gruender) || r_code=$?
    if [ "$r_code" -ne 0 ]; then
        printf '%s\n' "$r_aus" >&2
        exit "$r_code"
    fi
}

teil2() {
    ARCHIV=""
    ZIEL=""
    GIT_NAME=""
    GIT_EMAIL=""
    RECHNER_KENNUNG=""
    # U16g: UMZUG merkt, dass --umzug-archiv angegeben ist (auch mit leerem Wert, der dann verweigert wird).
    UMZUG=""
    UMZUG_ARCHIV=""
    while [ $# -gt 0 ]; do
        case "$1" in
            --archiv) [ $# -ge 2 ] || verweigern argument_ohne_wert "$1"; ARCHIV=$2; shift 2 ;;
            --umzug-archiv) [ $# -ge 2 ] || verweigern argument_ohne_wert "$1"; UMZUG=1; UMZUG_ARCHIV=$2; shift 2 ;;
            --ziel) [ $# -ge 2 ] || verweigern argument_ohne_wert "$1"; ZIEL=$2; shift 2 ;;
            --git-name) [ $# -ge 2 ] || verweigern argument_ohne_wert "$1"; GIT_NAME=$2; shift 2 ;;
            --git-email) [ $# -ge 2 ] || verweigern argument_ohne_wert "$1"; GIT_EMAIL=$2; shift 2 ;;
            --rechner) [ $# -ge 2 ] || verweigern argument_ohne_wert "$1"; RECHNER_KENNUNG=$2; shift 2 ;;
            *) verweigern argument_unbekannt "$1" ;;
        esac
    done
    # S-807 (BF-428): Der Schlüssel `rechner` in laufzeit/konfiguration.json hat keinen Standard; ohne ihn verweigern Messläufe `konfiguration_fehlt:rechner`.
    # Mit --rechner <Kennung> (etwa main) legt Teil 2 ihn mit an; ohne die Option bleibt er, wie er ist (nie ein stiller Standard).
    if [ -n "$RECHNER_KENNUNG" ]; then
        printf '%s' "$RECHNER_KENNUNG" | grep -Eq '^[A-Za-z0-9][A-Za-z0-9._-]*$' || verweigern rechner_ungueltig "--rechner: eine Kennung aus Buchstaben, Ziffern, Punkt, Unterstrich und Bindestrich."
    fi
    [ -n "$GIT_NAME" ] || verweigern git_name_fehlt "--git-name ist Pflicht, das Skript trägt keinen Namen ein."
    case "$GIT_NAME" in
        *"
"*) verweigern git_name_ungueltig ;;
    esac
    printf '%s' "$GIT_EMAIL" | grep -Eq '^[^@[:space:]]+@[^@[:space:]]+$' || verweigern git_email_fehlt "--git-email ist Pflicht, das Skript trägt keine Adresse ein."
    [ -n "$ARCHIV" ] || verweigern archiv_fehlt "--archiv ist Pflicht."
    [ -f "$ARCHIV" ] || verweigern archiv_fehlt "$ARCHIV ist keine Datei."
    # U16g: vor jedem Schreiben, mit eigenem Grund (dieselben Namen wie in bootstrap/spawn.py).
    if [ -n "$UMZUG" ]; then
        [ -f "$UMZUG_ARCHIV" ] || verweigern umzug_archiv_fehlt "--umzug-archiv: $UMZUG_ARCHIV ist keine Datei."
        [ -r "$UMZUG_ARCHIV" ] || verweigern umzug_archiv_unlesbar "--umzug-archiv: $UMZUG_ARCHIV ist nicht lesbar."
    fi
    case "$ZIEL" in
        "") verweigern ziel_fehlt "--ziel ist Pflicht, nie ohne Ziel." ;;
        /*) ;;
        *) verweigern ziel_nicht_absolut "--ziel als absoluter Pfad." ;;
    esac
    # U16d: Windows-Laufwerke am aufgelösten Pfad (Verknüpfungen, `.` und `..`), auch der Ordner der Laufwerke selbst.
    z_real=$(pfad_real "$ZIEL") || verweigern ziel_nicht_aufloesbar "--ziel lässt sich nicht auflösen (Ordner nicht betretbar)."
    case "$z_real" in
        /mnt|/mnt/*) verweigern ziel_auf_windows_laufwerk "Die Firma liegt nie unter /mnt/ (aufgelöst: $z_real)." ;;
    esac
    [ "$(id -u)" -ne 0 ] || verweigern teil2_nicht_als_root "Teil 2 läuft als $FIRMENBENUTZER, nie als root."
    [ "$(id -un)" = "$FIRMENBENUTZER" ] || verweigern falscher_benutzer "Teil 2 läuft als $FIRMENBENUTZER."
    [ -x "$PYTHON" ] || verweigern teil1_fehlt "$PYTHON fehlt, erst Teil 1."
    # U16f: vor jeder Wirkung. Fehlt der Eintrag, ist Linux → Windows gesperrt; die Unit aus Teil 1 meldet ihn erst beim nächsten Boot ab.
    if [ -e "$INTEROP_EINTRAG" ]; then
        verweigern wsl_interop_aktiv "$INTEROP_EINTRAG ist registriert (Linux → Windows offen). Die Unit coaseai-kein-interop aus Teil 1 wirkt erst nach wsl --terminate coase-firma auf der Windows-Seite; danach Teil 2 noch einmal. Fehlt die Unit, erst Teil 1."
    fi
    # U16h: Eine vorhandene Firma baut Teil 2 nicht neu auf (C1, C2 „schon da“); ein Umzugsarchiv käme dort nie an. Weigerung statt stillem Grün,
    # vor jeder Wirkung und vor der ersten Zeile eines Schritts.
    if [ -n "$UMZUG" ] && firma_da; then
        verweigern umzug_archiv_firma_vorhanden "Unter $ZIEL steht schon eine Firma; --umzug-archiv wird nur beim Aufbau eingespielt, nie in eine vorhandene Firma. Das Ziel leeren (oder eine frische Distribution) und Teil 2 mit --archiv und --umzug-archiv noch einmal."
    fi
    melden C0 "WSLInterop (Linux → Windows)" "abgemeldet"

    if firma_da; then
        melden C1 "Gerüst aus dem Bündel im Archiv" "schon da"
        melden C2 "Firma unter $ZIEL" "schon da"
    else
        if [ -e "$ZIEL" ] && [ -n "$(ls -A "$ZIEL" 2>/dev/null)" ]; then
            verweigern ziel_nicht_leer "$ZIEL ist nicht leer und keine Firma; das Skript überschreibt nichts."
        fi
        QUELLE=$(mktemp -d)
        trap 'rm -rf "$QUELLE"' EXIT
        geruest_holen
        melden C1 "Gerüst aus dem Bündel im Archiv" "eingerichtet"
        # C2 ohne Netz: das venv der Firma holt PyYAML aus dem Wheel von Teil 1.
        t2_code=0
        if [ -z "$UMZUG" ]; then
            PIP_NO_INDEX=1 PIP_FIND_LINKS="$RAD" GIT_TERMINAL_PROMPT=0 \
                "$PYTHON" "$QUELLE/geruest/bootstrap/spawn.py" "$ZIEL" --aus-sicherung "$ARCHIV" --git-name "$GIT_NAME" --git-email "$GIT_EMAIL" || t2_code=$?
        else
            # U16g: dazu genau das Umzugsarchiv; spawn.py prüft es gegen die Kette des Archivs (spawn.umzug_einspielen).
            PIP_NO_INDEX=1 PIP_FIND_LINKS="$RAD" GIT_TERMINAL_PROMPT=0 \
                "$PYTHON" "$QUELLE/geruest/bootstrap/spawn.py" "$ZIEL" --aus-sicherung "$ARCHIV" --umzug-archiv "$UMZUG_ARCHIV" --git-name "$GIT_NAME" --git-email "$GIT_EMAIL" || t2_code=$?
        fi
        if [ "$t2_code" -ne 0 ]; then
            # Auch eine rote Firma steht danach unter STOP.
            if [ -f "$ZIEL/firma" ] && [ -d "$ZIEL/laufzeit" ] && ! stop_da; then
                stop_tun || true
            fi
            echo "FEHLER [C2] spawn.py endete mit $t2_code" >&2
            # U16d: Exit 2 von spawn.py ist eine Weigerung (`REFUSED <grund>` steht oben), also Exit 2 wie jede Weigerung.
            [ "$t2_code" -ne 2 ] || exit 2
            exit 1
        fi
        melden C2 "Firma unter $ZIEL" "eingerichtet"
    fi
    # C5 direkt nach dem Aufbau: STOP zieht nicht mit (sicherung.LAUFZEIT_OHNE). Kein Takt-Dienst ohne Wort von Gruender.
    schritt C5 "./firma stop" stop_da stop_tun
    # S-807: Schlüssel `rechner` setzen (nur mit --rechner), erhält alle anderen Schlüssel; schon gleich: „schon da“.
    # FR-313 B1: erst nach C5, damit ein Scheitern von C3 (Konfiguration fehlt, kein JSON-Objekt, nicht schreibbar) die Firma unter STOP lässt.
    if [ -n "$RECHNER_KENNUNG" ]; then
        schritt C3 "Schlüssel rechner=$RECHNER_KENNUNG in laufzeit/konfiguration.json" rechner_da rechner_tun
    fi
    # U16d: C4 bei jedem Lauf, auch beim zweiten. Eine rote Firma beendet das Skript rot (Exit 1), sie steht dann unter STOP.
    c4_code=0
    ( cd "$ZIEL" && ./firma pruefen ) || c4_code=$?
    if [ "$c4_code" -ne 0 ]; then
        echo "FEHLER [C4] ./firma pruefen endete mit $c4_code; die Firma ist rot und steht unter STOP" >&2
        exit 1
    fi
    melden C4 "./firma pruefen" "grün"

    echo "Teil 2 fertig. Die Firma steht unter STOP, es läuft kein Agent und kein Takt-Dienst."
    echo "  Weiter nur nach Wort von Gruender: ./firma umgebung pruefen, Units nach bootstrap/vorlagen/linux/README.md (Abschnitt U16a)."
}

case "${1:-}" in
    teil1) shift; teil1 "$@" ;;
    teil2) shift; teil2 "$@" ;;
    *) verweigern aufruf_unbekannt "$NUTZUNG" ;;
esac
