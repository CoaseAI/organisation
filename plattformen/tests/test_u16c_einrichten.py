"""U16c (Umzug WSL, OFFEN.md U16a-F4): Einrichtungsskript `umzug/einrichten.sh` für eine neue WSL-Distribution auf Main.

Geprüft werden Syntax (`sh -n`, `bash -n`, shellcheck, wenn es im PATH liegt), der Inhalt des Skripts (Schritte B2, B3, B5, C1, C2, C4, C5, Werte von
wsl.conf, AppArmor nur für /usr/bin/bwrap, keine Namen, Adressen oder Geheimnisse, kein Dienst, kein Laufwerk, Netz nur in Teil 1) und die Wächter der
Schritte. Ausgeführt werden nur die Weigerungen vor jeder Wirkung (mit einem falschen `id`, nie als root) und einzelne Funktionen des Skripts mit Pfaden
im Temp. Die echte Ausführung misst der Architekt auf Main (OFFEN.md, U16a-F4).
"""
import ast
import configparser
import hashlib
import importlib.util
import inspect
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SKRIPT = REPO / "umzug" / "einrichten.sh"
VORLAGE_WSL = REPO / "bootstrap" / "vorlagen" / "linux" / "wsl.conf"
SH = "/bin/sh"
PFLICHT_SCHRITTE = {"B2", "B3", "B5", "C1", "C2", "C4", "C5"}
SHA = "a" * 64
# U16d: die verlangten Abschnitte von wsl.conf in der Reihenfolge, in der das Skript fehlende anfügt (ohne `[user]`).
WSL_VERLANGT = "[boot]\nsystemd=true\n\n[interop]\nenabled=false\nappendWindowsPath=false\n\n[automount]\nenabled=false\nmountFsTab=false\n\n[gpu]\nenabled=false\n"


def text():
    return SKRIPT.read_text(encoding="utf-8")


HEREDOC = re.compile(r"<<'(\w+)'")


def oben_mindestens_13_12(test, zeilen):
    """U17n: Der oberste Eintrag ist ein datierter Eintrag, nicht älter als der 13.12. (neuer Eintrag oben, Rahmen). Bis U17n stand hier
    `zeilen[0].startswith("- 2026-12-13 ")`; das hielt nur, solange kein Eintrag eines späteren Tages oben steht (wie U16h: nicht auf Zeile 1 festnageln)."""
    test.assertRegex(zeilen[0], r"^- \d{4}-\d{2}-\d{2} ")
    test.assertGreaterEqual(zeilen[0][2:12], "2026-12-13", zeilen[0])


def code_zeilen(inhalt=None):
    """Zeilen des Codes: ohne Inhalt von Heredocs, ohne reine Kommentarzeilen, ohne den Kommentar am Zeilenende nach `  # `."""
    zeilen, marke = [], None
    for zeile in (inhalt if inhalt is not None else text()).splitlines():
        if marke is not None:
            if zeile == marke:
                marke = None
            continue
        treffer = HEREDOC.search(zeile)
        if treffer:
            marke = treffer.group(1)
        if zeile.lstrip().startswith("#"):
            continue
        zeilen.append(zeile.split("  # ", 1)[0])
    return zeilen


def ohne_kommentare(inhalt=None):
    return "\n".join(code_zeilen(inhalt))


def befehle(inhalt=None):
    """Die Wörter an Befehlsstelle (nach `;`, `&`, `|`, `(`, `$(`, then, do, if, while, !), ohne Text in Anführungszeichen und ohne Zuweisungen davor."""
    woerter = set()
    for zeile in code_zeilen(inhalt):
        ohne = re.sub(r'"(?:\\.|[^"\\])*"|\'[^\']*\'', '""', zeile)
        ohne = re.sub(r"^\s*[^\s()]+(?:\|[^\s()]+)*\)", "", ohne)  # Muster eines Zweigs von case
        for teil in re.split(r"[;&|()`!]|\$\(|\b(?:then|do|else|if|while)\b", ohne):
            worte = teil.split()
            while worte and re.fullmatch(r"\w+=\S*", worte[0]):
                worte.pop(0)
            if worte:
                woerter.add(worte[0])
    return woerter


def funktion(name, inhalt=None):
    """Der Text der Funktion `name() {` bis zur ersten `}` am Zeilenanfang außerhalb eines Heredocs."""
    zeilen = (inhalt if inhalt is not None else text()).splitlines(keepends=True)
    start = next((i for i, z in enumerate(zeilen) if z == f"{name}() {{\n"), None)
    if start is None:
        raise AssertionError(f"Funktion {name} fehlt in {SKRIPT}")
    marke = None
    for i in range(start + 1, len(zeilen)):
        zeile = zeilen[i].rstrip("\n")
        if marke is not None:
            if zeile == marke:
                marke = None
            continue
        treffer = HEREDOC.search(zeile)
        if treffer:
            marke = treffer.group(1)
        elif zeile == "}":
            return "".join(zeilen[start:i + 1])
    raise AssertionError(f"Funktion {name} endet nicht")


def heredoc(marke):
    treffer = re.search(rf"<<'{marke}'\n(.*?)^{marke}$", text(), re.M | re.S)
    if treffer is None:
        raise AssertionError(f"Heredoc {marke} fehlt")
    return treffer.group(1)


def schritte(inhalt=None):
    """[(kennung, wächter, tun)] je Aufruf `schritt <K> "<Text>" <wächter> <tun>`."""
    return re.findall(r'^\s+schritt (\w+) "[^"]*" (\w+) (\w+)\s*$', inhalt if inhalt is not None else text(), re.M)


def wert(name):
    treffer = re.search(rf'^{name}=("?)([^"\n#]*)\1', text(), re.M)
    if treffer is None:
        raise AssertionError(f"{name} fehlt")
    return treffer.group(2).strip()


def mit_funktionen(namen, rumpf):
    return "set -eu\n" + "".join(funktion(n) for n in namen) + rumpf


class _Lauf(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="u16c-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        falsch = self.bin / "id"
        falsch.write_text('#!/bin/sh\ncase "$1" in\n  -u) echo "$FALSCH_UID" ;;\n  *) echo "$FALSCH_NAME" ;;\nesac\n', encoding="utf-8")
        falsch.chmod(0o755)

    def skript(self, *argumente, uid="1000", name="jemand"):
        """Das Skript mit falschem `id` (nie root, außer ausdrücklich verlangt); nur Weigerungen vor jeder Wirkung."""
        umgebung = {"PATH": f"{self.bin}:/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": str(self.tmp), "FALSCH_UID": uid, "FALSCH_NAME": name}
        return subprocess.run([SH, str(SKRIPT), *argumente], capture_output=True, text=True, errors="replace", env=umgebung,
                              stdin=subprocess.DEVNULL, timeout=60)

    def sh(self, code, **mehr):
        umgebung = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "D": str(self.tmp), **mehr}
        return subprocess.run([SH, "-c", code], capture_output=True, text=True, errors="replace", env=umgebung, stdin=subprocess.DEVNULL, timeout=60)

    def verweigert(self, lauf, grund):
        self.assertEqual(lauf.returncode, 2, (lauf.stdout, lauf.stderr))
        self.assertEqual(lauf.stderr.splitlines()[0], f"REFUSED {grund}", lauf.stderr)
        self.assertEqual(lauf.stdout, "", "vor einer Weigerung kein Schritt")


class Syntax(unittest.TestCase):
    def test_s6_syntax_sh(self):
        lauf = subprocess.run([SH, "-n", str(SKRIPT)], capture_output=True, text=True)
        self.assertEqual((lauf.returncode, lauf.stderr), (0, ""))

    def test_s6_syntax_bash(self):
        bash = shutil.which("bash", path="/usr/bin:/bin")
        self.assertIsNotNone(bash, "bash fehlt im Pfad /usr/bin:/bin")
        lauf = subprocess.run([bash, "-n", str(SKRIPT)], capture_output=True, text=True)
        self.assertEqual((lauf.returncode, lauf.stderr), (0, ""))

    def test_s6_shellcheck_wenn_verfuegbar(self):
        """Ohne shellcheck im PATH prüft dieser Test nichts (Festlegung 6: „wenn verfügbar“); kein Übersprung, damit die Linux-Suiten 0 Übersprünge halten."""
        self.assertTrue(SKRIPT.is_file(), SKRIPT)
        shellcheck = shutil.which("shellcheck")
        if shellcheck is None:
            return
        lauf = subprocess.run([shellcheck, "-s", "sh", str(SKRIPT)], capture_output=True, text=True)
        self.assertEqual(lauf.returncode, 0, lauf.stdout + lauf.stderr)

    def test_s6_posix_sh_und_set_eu(self):
        zeilen = text().splitlines()
        self.assertEqual(zeilen[0], "#!/bin/sh")
        self.assertIn("set -eu", [z.strip() for z in zeilen[:30]])
        code = ohne_kommentare()
        for bash_nur in ("[[", "<<<", "pipefail"):
            self.assertFalse(bash_nur in code, bash_nur)
        self.assertIsNone(re.search(r"(^|[\s=(])\$'", code), "kein $'…' (bash)")
        for bash_befehl in ("local", "declare", "function", "typeset", "source"):
            self.assertNotIn(bash_befehl, befehle())


class Schritte(unittest.TestCase):
    def test_s1_jeder_pflichtschritt_mit_ausgabezeile(self):
        gefunden = {k for k, _, _ in schritte()} | set(re.findall(r'^\s+melden (\w+) ', text(), re.M))
        self.assertLessEqual(PFLICHT_SCHRITTE, gefunden)
        melden = funktion("melden")
        self.assertIn('echo "[$1] $2: $3"', melden)
        schritt = funktion("schritt")
        self.assertEqual(schritt.count("melden "), 2, "je Schritt genau eine Zeile: schon da oder eingerichtet")

    def test_s1_b2_pakete_python_benutzer(self):
        pakete = wert("PAKETE").split()
        for paket in ("git", "sqlite3", "bubblewrap", "socat"):
            self.assertIn(paket, pakete)
        self.assertEqual(wert("PYTHON_PREFIX"), "/usr/local")
        self.assertEqual(wert("PYTHON"), "/usr/local/bin/python3")
        self.assertEqual(wert("FIRMENBENUTZER"), "coase-firma")
        tun = funktion("python_tun")
        self.assertIn('--prefix="$PYTHON_PREFIX"', tun)
        self.assertIn("--with-ensurepip=install", tun)
        self.assertLess(tun.index("sha256sum -c"), tun.index("tar -xJf"), "erst die Prüfsumme, dann entpacken")
        self.assertRegex(tun, r'"https://www\.python\.org/ftp/python/\$PY_VERSION/Python-\$PY_VERSION\.tar\.xz"')
        self.assertIn("--proto '=https'", tun)
        self.assertIn("useradd", funktion("benutzer_tun"))

    def test_s1_pyyaml_wie_spawn_und_mit_pruefsumme(self):
        spec = importlib.util.spec_from_file_location("spawn_fuer_u16c", REPO / "bootstrap" / "spawn.py")
        spawn = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(spawn)
        self.assertEqual(wert("PYYAML"), spawn.PYYAML)
        tun = funktion("pyyaml_tun")
        self.assertIn("--require-hashes", tun)
        self.assertIn("--hash=sha256:", tun)
        self.assertIn("--only-binary=:all:", tun)

    def test_s1_b3_claude_code_nur_vorbereitet(self):
        tun = funktion("claude_tun")
        self.assertIn('"DISABLE_AUTOUPDATER": "1"', tun)
        self.assertIn("verweigern claude_einstellungen_vorhanden", tun, "eine vorhandene Datei wird nie überschrieben")
        self.assertNotIn("claude", befehle(), "das Skript startet claude nie")
        self.assertFalse("claude.ai" in text())
        self.assertRegex(funktion("teil1"), r'echo ".*B3: Als \$FIRMENBENUTZER Claude Code installieren.*anmelden')

    def test_s1_teil2_c1_c2_c5_c4_in_reihenfolge(self):
        teil2 = funktion("teil2")
        neu = teil2[teil2.index("QUELLE=$(mktemp -d)"):]
        reihe = ["geruest_holen", 'melden C1 ', "spawn.py", 'melden C2 ', "schritt C5 ", "./firma pruefen", 'melden C4 ']
        stellen = [neu.index(wort) for wort in reihe]
        self.assertEqual(stellen, sorted(stellen), list(zip(reihe, stellen)))
        aufruf = re.search(r'"\$PYTHON" "\$QUELLE/geruest/bootstrap/spawn\.py" (.*)', teil2).group(1)
        self.assertEqual(aufruf.split(" || ")[0], '"$ZIEL" --aus-sicherung "$ARCHIV" --git-name "$GIT_NAME" --git-email "$GIT_EMAIL"')
        holen = funktion("geruest_holen")
        self.assertIn('{"manifest.json", "geruest.bundle"}', holen)
        self.assertIn('filter="data"', holen)
        self.assertIn('git clone --quiet "$QUELLE/geruest.bundle"', holen)
        self.assertIn('checkout --quiet "$g_commit"', holen)
        # U16d (k4): `./firma` direkt über seine erste Zeile, nicht über `sh` (bis U16c: `sh ./firma stop`).
        self.assertIn('( cd "$ZIEL" && ./firma stop )', funktion("stop_tun"))

    def test_s1_negativ_rote_firma_steht_trotzdem_unter_stop(self):
        teil2 = funktion("teil2")
        fehler = teil2[teil2.index('if [ "$t2_code" -ne 0 ]'):teil2.index('melden C2 "Firma unter $ZIEL" "eingerichtet"')]
        self.assertIn("stop_tun", fehler)
        self.assertIn("exit 1", fehler)

    def test_s1_kein_port_kein_laufwerk_kein_dienst(self):
        code = ohne_kommentare()
        for verboten in ("enable-linger", "drvfs", "http.server", "LISTEN", "./firma takt", "./firma start", "./firma lauf", "./firma stab",
                         "bind(", ".listen("):
            self.assertFalse(verboten in code, verboten)
        self.assertEqual(befehle() & {"systemctl", "loginctl", "mount", "umount", "nc", "ncat", "socat", "ss", "wsl.exe", "cmd.exe"}, set())
        for zeile in text().splitlines():
            if "/mnt/" in zeile:
                self.assertIn("ziel_auf_windows_laufwerk", zeile, zeile)

    def test_s1_netz_nur_in_teil1(self):
        teil1 = {"pakete_tun": "apt-get", "python_tun": "curl", "pyyaml_tun": "pip download"}
        for name, erwartet in teil1.items():
            self.assertIn(erwartet, funktion(name))
        rest = text()
        for name in teil1:
            rest = rest.replace(funktion(name), "")
        self.assertEqual(befehle(rest) & {"curl", "wget", "apt-get", "apt", "ssh", "scp", "rsync", "pip", "pip3"}, set())
        code = ohne_kommentare(rest)
        for wort in ("pip download", "pip install", "git fetch", "git push", "git pull", "git remote"):
            self.assertFalse(wort in code, wort)
        teil2 = funktion("teil2")
        self.assertIn('PIP_NO_INDEX=1 PIP_FIND_LINKS="$RAD"', teil2)
        urls = re.findall(r"https?://[^\s\"']+", text())
        self.assertEqual({u.split("/")[2] for u in urls}, {"www.python.org"})


class Waechter(_Lauf):
    def test_s2_jeder_schritt_hat_waechter_und_tun(self):
        alle = schritte()
        self.assertGreaterEqual(len(alle), 8)
        for kennung, waechter, tun in alle:
            with self.subTest(kennung=kennung, waechter=waechter):
                self.assertTrue(waechter.endswith("_da"), waechter)
                self.assertTrue(tun.endswith("_tun"), tun)
                funktion(waechter)
                funktion(tun)
        definiert = set(re.findall(r"^(\w+_tun)\(\) \{", text(), re.M))
        self.assertEqual(definiert, {t for _, _, t in alle}, "jede Funktion mit Wirkung läuft nur hinter ihrem Wächter")
        self.assertEqual({k for k, _, _ in schritte(funktion("teil1"))}, {"B2", "B3", "B5"})

    def test_s2_schritt_zweiter_lauf_schon_da(self):
        code = mit_funktionen(("melden", "schritt"), 'w_da() { [ -e "$D/da" ]; }\nw_tun() { : >"$D/da"; echo getan; }\n'
                                                     'schritt B9 "Probe" w_da w_tun\nschritt B9 "Probe" w_da w_tun\n')
        lauf = self.sh(code)
        self.assertEqual((lauf.returncode, lauf.stdout, lauf.stderr), (0, "getan\n[B9] Probe: eingerichtet\n[B9] Probe: schon da\n", ""))

    def test_s2_negativ_waechter_bleibt_rot_bricht_ab(self):
        code = mit_funktionen(("melden", "schritt"), 'w_da() { false; }\nw_tun() { :; }\nschritt B9 "Probe" w_da w_tun\necho weiter\n')
        lauf = self.sh(code)
        self.assertEqual(lauf.returncode, 1)
        self.assertEqual(lauf.stdout, "")
        self.assertIn("FEHLER [B9] Probe", lauf.stderr)

    def test_s2_negativ_fehler_im_tun_bricht_ab(self):
        code = mit_funktionen(("melden", "schritt"), 'w_da() { false; }\nw_tun() { false; echo nie; }\nschritt B9 "Probe" w_da w_tun\necho weiter\n')
        lauf = self.sh(code)
        self.assertNotEqual(lauf.returncode, 0)
        self.assertEqual(lauf.stdout, "")

    def test_s2_wsl_conf_zweimal(self):
        """U16d: Bis U16c wurde die Datei ganz ersetzt (Befund 1, `[user]` fiel weg). Seit U16d bleiben alle Zeilen, verlangte Schlüssel werden gesetzt."""
        ziel = self.tmp / "wsl.conf"
        ziel.write_text("[user]\ndefault=x\n", encoding="utf-8")
        code = mit_funktionen(("melden", "schritt", "wsl_conf_inhalt", "wsl_conf_soll", "wsl_conf_programm", "wsl_conf_da", "wsl_conf_tun"),
                              'schritt B5 "wsl" wsl_conf_da wsl_conf_tun\nschritt B5 "wsl" wsl_conf_da wsl_conf_tun\n')
        lauf = self.sh(code, WSL_CONF=str(ziel), FIRMENBENUTZER="coase-firma")
        self.assertEqual((lauf.returncode, lauf.stdout), (0, "[B5] wsl: eingerichtet\n[B5] wsl: schon da\n"), lauf.stderr)
        self.assertEqual(ziel.read_text(encoding="utf-8"), "[user]\ndefault=coase-firma\n\n" + WSL_VERLANGT)
        self.assertEqual((self.tmp / "wsl.conf.vor-einrichten").read_text(encoding="utf-8"), "[user]\ndefault=x\n")
        ziel.write_text("anders\n", encoding="utf-8")
        lauf = self.sh(code, WSL_CONF=str(ziel), FIRMENBENUTZER="coase-firma")
        self.assertEqual(lauf.stdout, "[B5] wsl: eingerichtet\n[B5] wsl: schon da\n")
        self.assertEqual(ziel.read_text(encoding="utf-8"), "anders\n\n" + WSL_VERLANGT + "\n[user]\ndefault=coase-firma\n")
        self.assertEqual((self.tmp / "wsl.conf.vor-einrichten").read_text(encoding="utf-8"), "[user]\ndefault=x\n", "die erste Sicherung bleibt")

    def test_s2_apparmor_zweimal(self):
        ziel = self.tmp / "coaseai-bwrap"
        code = mit_funktionen(("melden", "schritt", "apparmor_profil", "apparmor_aktiv", "apparmor_da", "apparmor_tun"),
                              'apparmor_aktiv() { false; }\nschritt B2 "aa" apparmor_da apparmor_tun\nschritt B2 "aa" apparmor_da apparmor_tun\n')
        lauf = self.sh(code, APPARMOR_PROFIL=str(ziel))
        self.assertEqual((lauf.returncode, lauf.stdout), (0, "[B2] aa: eingerichtet\n[B2] aa: schon da\n"), lauf.stderr)
        self.assertEqual(ziel.read_text(encoding="utf-8"), heredoc("APPARMOR"))

    def test_s2_stop_zweimal(self):
        firma = self.tmp / "firma"
        (firma / "laufzeit").mkdir(parents=True)
        (firma / "firma").write_text('#!/bin/sh\necho "$1" >>aufrufe\n[ "$1" = stop ] && : >laufzeit/STOP\n', encoding="utf-8")
        (firma / "firma").chmod(0o755)  # U16d: wie die echte Datei (`erzeugen.py`: 0o755), das Skript ruft `./firma` direkt
        code = mit_funktionen(("melden", "schritt", "stop_da", "stop_tun"),
                              'schritt C5 "stop" stop_da stop_tun\nschritt C5 "stop" stop_da stop_tun\n')
        lauf = self.sh(code, ZIEL=str(firma))
        self.assertEqual((lauf.returncode, lauf.stdout), (0, "[C5] stop: eingerichtet\n[C5] stop: schon da\n"), lauf.stderr)
        self.assertEqual((firma / "aufrufe").read_text(encoding="utf-8"), "stop\n", "genau ein ./firma stop")

    def test_s2_teil2_zweiter_lauf_ohne_aufbau(self):
        """U16d: bis U16c `…_ohne_aufbau_und_ohne_pruefung`; der zweite Lauf übersprang `./firma pruefen` (Befund high der blinden Prüfung).
        Seit U16d läuft C4 bei jedem Lauf nach C5, außerhalb der Verzweigung; der zweite Lauf baut weiter nicht neu auf."""
        teil2 = funktion("teil2")
        zweig = teil2[teil2.index("if firma_da; then"):teil2.index("    else\n")]
        self.assertIn('melden C1 "Gerüst aus dem Bündel im Archiv" "schon da"', zweig)
        self.assertIn('melden C2 "Firma unter $ZIEL" "schon da"', zweig)
        self.assertNotIn("spawn.py", zweig)
        nach = teil2[teil2.index('    schritt C5 "./firma stop" stop_da stop_tun\n'):]
        self.assertIn('    ( cd "$ZIEL" && ./firma pruefen ) || c4_code=$?\n', nach, "C4 nach C5, auf oberster Ebene von teil2, bei jedem Lauf")
        self.assertNotIn("T2_NEU", teil2)
        self.assertIn('[ -e "$ZIEL/laufzeit/STOP" ]', funktion("stop_da"))
        self.assertIn('[ -d "$ZIEL/geruest/.git" ]', funktion("firma_da"))


class Weigerungen(_Lauf):
    def teil2(self, *ohne, **ersatz):
        archiv = self.tmp / "archiv.tar.gz"
        archiv.write_bytes(b"x")
        werte = {"--archiv": str(archiv), "--ziel": str(self.tmp / "ziel"), "--git-name": "Vorname Nachname", "--git-email": "a@example.invalid"}
        werte.update(ersatz)
        argumente = []
        for schluessel, wert_ in werte.items():
            if schluessel not in ohne:
                argumente += [schluessel, wert_]
        return argumente

    def test_s3_git_name_und_email_sind_pflicht(self):
        self.verweigert(self.skript("teil2", *self.teil2("--git-name")), "git_name_fehlt")
        self.verweigert(self.skript("teil2", *self.teil2("--git-email")), "git_email_fehlt")
        self.verweigert(self.skript("teil2", *self.teil2(**{"--git-name": ""})), "git_name_fehlt")

    def test_s3_negativ_git_identitaet_ungueltig(self):
        self.verweigert(self.skript("teil2", *self.teil2(**{"--git-name": "a\nb"})), "git_name_ungueltig")
        for adresse in ("ohne-at", "a@b@c", "a b@c", "@c", "a@"):
            with self.subTest(adresse=adresse):
                self.verweigert(self.skript("teil2", *self.teil2(**{"--git-email": adresse})), "git_email_fehlt")

    def test_s3_negativ_teil2_archiv_und_ziel(self):
        self.verweigert(self.skript("teil2", *self.teil2("--archiv")), "archiv_fehlt")
        self.verweigert(self.skript("teil2", *self.teil2(**{"--archiv": str(self.tmp / "fehlt.tar.gz")})), "archiv_fehlt")
        self.verweigert(self.skript("teil2", *self.teil2("--ziel")), "ziel_fehlt")
        self.verweigert(self.skript("teil2", *self.teil2(**{"--ziel": "firma"})), "ziel_nicht_absolut")
        self.verweigert(self.skript("teil2", *self.teil2(**{"--ziel": "/mnt/c/firma"})), "ziel_auf_windows_laufwerk")

    def test_s3_negativ_teil2_nur_als_firmenbenutzer(self):
        self.verweigert(self.skript("teil2", *self.teil2(), uid="0", name="root"), "teil2_nicht_als_root")
        self.verweigert(self.skript("teil2", *self.teil2(), uid="0", name="coase-firma"), "teil2_nicht_als_root")
        self.verweigert(self.skript("teil2", *self.teil2(), uid="1000", name="jemand"), "falscher_benutzer")

    def test_s3_negativ_teil1_version_und_pruefsummen_pflicht(self):
        gut = ["--python-version", "3.14.2", "--python-sha256", SHA, "--pyyaml-sha256", SHA]
        faelle = [
            ([], "python_version_ungueltig"),
            (["--python-version", "3.13.1", "--python-sha256", SHA, "--pyyaml-sha256", SHA], "python_version_ungueltig"),
            (["--python-version", "3.14", "--python-sha256", SHA, "--pyyaml-sha256", SHA], "python_version_ungueltig"),
            (["--python-version", "3.14.2", "--pyyaml-sha256", SHA], "python_sha256_ungueltig"),
            (["--python-version", "3.14.2", "--python-sha256", "A" * 64, "--pyyaml-sha256", SHA], "python_sha256_ungueltig"),
            (["--python-version", "3.14.2", "--python-sha256", "a" * 63, "--pyyaml-sha256", SHA], "python_sha256_ungueltig"),
            (["--python-version", "3.14.2", "--python-sha256", SHA], "pyyaml_sha256_ungueltig"),
            ([*gut, "--weiter"], "argument_unbekannt"),
            (["--python-version"], "argument_ohne_wert"),
        ]
        for argumente, grund in faelle:
            with self.subTest(argumente=argumente):
                self.verweigert(self.skript("teil1", *argumente, uid="0", name="root"), grund)
        self.verweigert(self.skript("teil1", *gut, uid="1000", name="jemand"), "teil1_nicht_als_root")

    def test_s3_negativ_aufruf_unbekannt(self):
        for argumente in ((), ("teil3",), ("--git-name", "x")):
            with self.subTest(argumente=argumente):
                self.verweigert(self.skript(*argumente), "aufruf_unbekannt")
        self.verweigert(self.skript("teil2", *self.teil2(), "--weiter"), "argument_unbekannt")

    def test_s3_keine_namen_adressen_und_geheimnisse(self):
        inhalt = text()
        self.assertIsNone(re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", inhalt), "keine E-Mail-Adresse im Skript")
        self.assertIsNone(re.search(r"\b\d{1,3}(\.\d{1,3}){3}\b", inhalt), "keine IP-Adresse im Skript")
        for verboten in ("git config", "user.name", "user.email", "GIT_AUTHOR", "GIT_COMMITTER", "/Users/", "/home/", "/private/", "/root/", "~/"):
            self.assertFalse(verboten in inhalt, verboten)
        spec = importlib.util.spec_from_file_location("sicherung_fuer_u16c", REPO / "plattformen" / "sicherung.py")
        sicherung = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sicherung)
        self.assertIsNone(sicherung.SECRET.search(inhalt))
        self.assertEqual(re.findall(r'^GIT_(NAME|EMAIL)=(.*)$', funktion("teil2"), re.M), [], "Name und Adresse nur aus den Argumenten")
        self.assertIn('GIT_NAME=""', funktion("teil2"))
        self.assertIn('GIT_EMAIL=""', funktion("teil2"))


class Entscheidungen(unittest.TestCase):
    def test_s4_wsl_conf_wie_entschieden_und_wie_vorlage(self):
        def lesen(inhalt):
            conf = configparser.ConfigParser(interpolation=None)
            conf.optionxform = str
            conf.read_string(inhalt)
            return {abschnitt: dict(conf[abschnitt]) for abschnitt in conf.sections()}

        im_skript = lesen(heredoc("WSLCONF"))
        self.assertEqual(im_skript, lesen(VORLAGE_WSL.read_text(encoding="utf-8")))
        self.assertEqual(im_skript["boot"], {"systemd": "true"})
        self.assertEqual(im_skript["interop"], {"enabled": "false", "appendWindowsPath": "false"})
        self.assertEqual(im_skript["automount"]["enabled"], "false")
        self.assertEqual(wert("WSL_CONF"), "/etc/wsl.conf")

    def test_s4_gpu_aus_in_skript_und_vorlage(self):
        """OPL-138: [gpu] enabled=false steht im geschriebenen Inhalt und in der Vorlage (Eintrag per Suche, nicht Zeile 1)."""
        for inhalt in (heredoc("WSLCONF"), VORLAGE_WSL.read_text(encoding="utf-8")):
            conf = configparser.ConfigParser(interpolation=None)
            conf.optionxform = str
            conf.read_string(inhalt)
            self.assertEqual(dict(conf["gpu"]), {"enabled": "false"})

    def test_s4_python_venv_paket_in_teil1(self):
        """OPL-136: Teil 1 installiert python3.12-venv als Laufzeitpaket."""
        self.assertIn("python3.12-venv", wert("PAKETE").split())
        self.assertIn("pakete_da pakete_tun", funktion("teil1"))

    def test_s4_apparmor_nur_fuer_usr_bin_bwrap(self):
        profil = heredoc("APPARMOR")
        regeln = [z.strip() for z in profil.splitlines() if z.strip() and not z.strip().startswith("#")]
        self.assertEqual(regeln, ["abi <abi/4.0>,", "include <tunables/global>", "profile coaseai-bwrap /usr/bin/bwrap flags=(unconfined) {", "userns,", "}"])
        self.assertEqual(wert("APPARMOR_PROFIL"), "/etc/apparmor.d/coaseai-bwrap")
        code = ohne_kommentare()
        for verboten in ("sysctl", "apparmor_restrict_unprivileged_userns", "aa-disable", "aa-complain", "teardown", "apparmor=0", "include if exists"):
            self.assertFalse(verboten in code or verboten in profil, verboten)
        self.assertEqual(re.findall(r"apparmor_parser[^\n]*", funktion("apparmor_tun")), ['apparmor_parser -r "$APPARMOR_PROFIL"'])

    def test_s4_kein_sudo_fuer_den_firmenbenutzer(self):
        code = ohne_kommentare()
        self.assertEqual(befehle() & {"sudo", "usermod", "gpasswd", "adduser", "visudo", "passwd"}, set())
        for verboten in ("-G sudo", "--groups", "NOPASSWD"):
            self.assertFalse(verboten in code, verboten)
        self.assertNotRegex(code, r">>?\s*/etc/sudoers", "nie in sudoers schreiben")
        self.assertEqual(funktion("benutzer_tun").strip().splitlines()[1].strip(), 'useradd --create-home --user-group --shell /bin/bash "$FIRMENBENUTZER"')
        teil1 = funktion("teil1")
        self.assertLess(teil1.index("benutzer_da benutzer_tun"), teil1.index("ohne_sudo_pruefen"))
        self.assertIn("verweigern firmenbenutzer_mit_sudo", funktion("ohne_sudo_pruefen"))


class Doku(unittest.TestCase):
    def test_s5_anleitung_im_abschnitt_u16a(self):
        zeilen = (REPO / "bootstrap" / "repo-inhalt-und-sicherung.md").read_text(encoding="utf-8").splitlines()
        start = next(i for i, z in enumerate(zeilen) if z.startswith("**U16a (Umzug WSL): Probeumzug nach Main.**"))
        ende = next((j for j in range(start + 1, len(zeilen)) if zeilen[j].startswith("## ")), len(zeilen))
        abschnitt = "\n".join(zeilen[start:ende])
        for wort in ("U16c", "umzug/einrichten.sh", "teil1", "teil2", "--python-sha256", "--pyyaml-sha256", "--git-name", "--git-email", "schon da",
                     "wsl --shutdown", "coase-firma"):
            self.assertIn(wort, abschnitt, wort)


# --- U16d: Nachbesserung nach der Durchsicht auf Main und der blinden Prüfung von U16c ------------------------------------------------------------

def ausfuehrbar(pfad, inhalt):
    pfad.write_text(inhalt, encoding="utf-8")
    pfad.chmod(0o755)
    return pfad


def sha256sum_attrappe(ordner):
    """U16e: `sha256sum <Datei>…` wie coreutils (Zeile `<summe>  <pfad>`), in Python; auf dem Mac liegt kein sha256sum in /usr/bin:/bin."""
    return ausfuehrbar(ordner / "sha256sum", f"#!{sys.executable}\nimport hashlib, sys\nfor p in sys.argv[1:]:\n"
                                             "    print(hashlib.sha256(open(p, 'rb').read()).hexdigest() + '  ' + p)\n")


def ini(text_):
    conf = configparser.ConfigParser(interpolation=None)
    conf.optionxform = str
    conf.read_string(text_)
    return {abschnitt: dict(conf[abschnitt]) for abschnitt in conf.sections()}


WSL_FUNKTIONEN = ("melden", "schritt", "wsl_conf_inhalt", "wsl_conf_soll", "wsl_conf_programm", "wsl_conf_da", "wsl_conf_tun")
WSL_ZWEIMAL = 'schritt B5 "wsl" wsl_conf_da wsl_conf_tun\nschritt B5 "wsl" wsl_conf_da wsl_conf_tun\n'
VERLANGT = {"boot": {"systemd": "true"}, "interop": {"enabled": "false", "appendWindowsPath": "false"},
            "automount": {"enabled": "false", "mountFsTab": "false"}, "gpu": {"enabled": "false"}, "user": {"default": "coase-firma"}}


class U16dWslConf(_Lauf):
    """k1: Nur die verlangten Schlüssel werden geprüft und gesetzt, alle anderen Zeilen bleiben; neu `[user] default=<Firmenbenutzer>`."""

    def lauf(self, inhalt, rumpf=WSL_ZWEIMAL, funktionen=WSL_FUNKTIONEN):
        ziel = self.tmp / "wsl.conf"
        if inhalt is not None:
            ziel.write_text(inhalt, encoding="utf-8")
        return ziel, self.sh(mit_funktionen(funktionen, rumpf), WSL_CONF=str(ziel), FIRMENBENUTZER="coase-firma")

    def test_s1_vorhandener_user_und_fremde_zeilen_bleiben(self):
        vorher = ("# eigene Notiz\n[user]\ndefault=coase-firma\n\n[network]\nhostname=probe\ngenerateHosts = false\n\n"
                  "[boot]\nsystemd=false\ncommand=echo hallo\n")
        ziel, lauf = self.lauf(vorher)
        self.assertEqual((lauf.returncode, lauf.stdout), (0, "[B5] wsl: eingerichtet\n[B5] wsl: schon da\n"), lauf.stderr)
        nachher = ziel.read_text(encoding="utf-8")
        self.assertEqual(nachher, "# eigene Notiz\n[user]\ndefault=coase-firma\n\n[network]\nhostname=probe\ngenerateHosts = false\n\n"
                                  "[boot]\nsystemd=true\ncommand=echo hallo\n\n[interop]\nenabled=false\nappendWindowsPath=false\n\n"
                                  "[automount]\nenabled=false\nmountFsTab=false\n\n[gpu]\nenabled=false\n")
        werte = ini(nachher)
        for abschnitt, schluessel in VERLANGT.items():
            self.assertEqual({k: werte[abschnitt][k] for k in schluessel}, schluessel, abschnitt)
        self.assertEqual(werte["network"], {"hostname": "probe", "generateHosts": "false"}, "fremde Zeilen bleiben")
        self.assertEqual(werte["boot"]["command"], "echo hallo")
        self.assertEqual((self.tmp / "wsl.conf.vor-einrichten").read_text(encoding="utf-8"), vorher)

    def test_s1_zweiter_lauf_schon_da_und_unveraendert(self):
        ziel, lauf = self.lauf("[user]\ndefault=coase-firma\n# Rest\n[x]\ny=1\n")
        self.assertEqual(lauf.returncode, 0, lauf.stderr)
        stand = ziel.read_bytes()
        _, lauf = self.lauf(None)
        self.assertEqual((lauf.returncode, lauf.stdout), (0, "[B5] wsl: schon da\n[B5] wsl: schon da\n"), lauf.stderr)
        self.assertEqual(ziel.read_bytes(), stand)

    def test_s1_gegenprobe_ohne_user_wird_er_gesetzt(self):
        ziel, lauf = self.lauf("[boot]\nsystemd=true\n")
        self.assertEqual((lauf.returncode, lauf.stdout), (0, "[B5] wsl: eingerichtet\n[B5] wsl: schon da\n"), lauf.stderr)
        self.assertEqual(ini(ziel.read_text(encoding="utf-8")), VERLANGT)

    def test_s1_negativ_anderer_standardbenutzer_wird_ersetzt(self):
        ziel, lauf = self.lauf("[user]\ndefault=root\n")
        self.assertEqual(lauf.stdout, "[B5] wsl: eingerichtet\n[B5] wsl: schon da\n", lauf.stderr)
        self.assertEqual(ini(ziel.read_text(encoding="utf-8"))["user"], {"default": "coase-firma"})

    def test_s1_waechter_nur_die_verlangten_schluessel(self):
        voll = "[boot]\nsystemd=true\n[interop]\nenabled=false\nappendWindowsPath=false\n[automount]\nenabled=false\nmountFsTab=false\n[gpu]\nenabled=false\n"
        faelle = [(voll + "[user]\ndefault=coase-firma\n[network]\nhostname=x\n", "gruen"),
                  (voll + "[user]\ndefault = coase-firma\n", "gruen"),
                  (voll + "[user]\ndefault=root\n", "rot"),
                  (voll, "rot"),
                  (voll.replace("systemd=true", "systemd=false") + "[user]\ndefault=coase-firma\n", "rot"),
                  (None, "rot")]
        for inhalt, erwartet in faelle:
            with self.subTest(inhalt=inhalt):
                (self.tmp / "wsl.conf").unlink(missing_ok=True)
                _, lauf = self.lauf(inhalt, 'if wsl_conf_da; then echo gruen; else echo rot; fi\n')
                self.assertEqual((lauf.returncode, lauf.stdout), (0, erwartet + "\n"), lauf.stderr)

    def test_s1_negativ_ohne_programm_rot_und_datei_bleibt(self):
        vorher = "[user]\ndefault=coase-firma\n"
        ziel, lauf = self.lauf(vorher, 'wsl_conf_programm() { :; }\nschritt B5 "wsl" wsl_conf_da wsl_conf_tun\necho weiter\n')
        self.assertEqual(lauf.returncode, 1)
        self.assertEqual(lauf.stdout, "")
        self.assertIn("FEHLER [B5]", lauf.stderr)
        self.assertEqual(ziel.read_text(encoding="utf-8"), vorher, "ein leerer Inhalt ersetzt die Datei nie")


class U16dBauPakete(_Lauf):
    """k2: Bau-Pakete nur bei rotem Python-Wächter, nach dem Bau wieder entfernt; Laufzeitpakete immer."""

    def setUp(self):
        super().setUp()
        self.falsch = self.tmp / "falsch"
        self.falsch.mkdir()
        self.log = self.tmp / "apt.log"
        ausfuehrbar(self.falsch / "apt-get", '#!/bin/sh\necho "$*" >>"$LOG"\n')
        ausfuehrbar(self.falsch / "dpkg-query", '#!/bin/sh\ncase " $INSTALLIERT " in *" $3 "*) printf "install ok installed" ;; *) exit 1 ;; esac\n')
        ausfuehrbar(self.falsch / "curl", "#!/bin/sh\nexit 0\n")
        ausfuehrbar(self.falsch / "sha256sum", "#!/bin/sh\ncat >/dev/null\nexit 0\n")
        ausfuehrbar(self.falsch / "tar", '#!/bin/sh\nmkdir -p "$4/Python-$PY_VERSION"\nprintf \'#!/bin/sh\\nexit 0\\n\' >"$4/Python-$PY_VERSION/configure"\n'
                                         'chmod 755 "$4/Python-$PY_VERSION/configure"\n')
        ausfuehrbar(self.falsch / "make", "#!/bin/sh\nexit 0\n")
        ausfuehrbar(self.falsch / "nproc", "#!/bin/sh\necho 1\n")
        self.merker = self.tmp / "lib" / "bau-pakete"

    def lauf(self, rumpf, funktionen, installiert):
        umgebung = {"PATH": f"{self.falsch}:/usr/bin:/bin", "LOG": str(self.log), "INSTALLIERT": " ".join(installiert), "PY_VERSION": "3.14.2",
                    "PAKETE": wert("PAKETE"), "BAU_PAKETE": wert("BAU_PAKETE"), "BAU_MERKER": str(self.merker), "PYTHON_PREFIX": str(self.tmp / "prefix"),
                    "PY_SHA256": SHA, "TMPDIR": str(self.tmp)}
        return self.sh(mit_funktionen(funktionen, rumpf), **umgebung)

    def apt(self):
        return self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []

    def test_s2_laufzeitpakete_ohne_bau_pakete(self):
        pakete, bau = wert("PAKETE").split(), wert("BAU_PAKETE").split()
        self.assertEqual(pakete, ["git", "sqlite3", "bubblewrap", "socat", "ca-certificates", "python3.12-venv"])
        for paket in ("build-essential", "pkg-config", "xz-utils", "curl", "libssl-dev", "libsqlite3-dev"):
            self.assertIn(paket, bau)
            self.assertNotIn(paket, pakete)
        self.assertEqual([p for p in bau if not (p.endswith("-dev") or p in {"build-essential", "pkg-config", "xz-utils", "curl"})], [])

    def test_s2_python_gruen_keine_bau_pakete(self):
        rumpf = 'python_da() { :; }\nschritt B2 "Pakete" pakete_da pakete_tun\nschritt B2 "Python" python_da python_tun\n'
        lauf = self.lauf(rumpf, ("melden", "schritt", "paket_da", "pakete_da", "pakete_tun", "python_tun"), wert("PAKETE").split())
        self.assertEqual((lauf.returncode, lauf.stdout), (0, "[B2] Pakete: schon da\n[B2] Python: schon da\n"), lauf.stderr)
        self.assertEqual(self.apt(), [], "kein apt-get: keine Bau-Pakete verlangt, keine installiert")

    def test_s2_python_rot_bau_pakete_installiert_und_entfernt(self):
        fehlend = ["build-essential", "libssl-dev"]
        installiert = [p for p in wert("BAU_PAKETE").split() if p not in fehlend] + wert("PAKETE").split()
        lauf = self.lauf("python_tun\n", ("melden", "paket_da", "python_tun"), installiert)
        self.assertEqual(lauf.returncode, 0, lauf.stderr)
        self.assertEqual(self.apt(), ["update -q", "install -y -q --no-install-recommends build-essential libssl-dev",
                                      "purge -y -q --auto-remove build-essential libssl-dev"])
        self.assertEqual(lauf.stdout, "[B2] Bau-Pakete für Python: installiert: build-essential libssl-dev\n"
                                      "[B2] Bau-Pakete für Python: nach dem Bau entfernt: build-essential libssl-dev\n")
        self.assertFalse(self.merker.exists())
        # Gegenprobe: sind alle Bau-Pakete schon da, gehören sie nicht dem Skript; nichts installiert, nichts entfernt.
        self.log.unlink()
        lauf = self.lauf("python_tun\n", ("melden", "paket_da", "python_tun"), wert("BAU_PAKETE").split())
        self.assertEqual((lauf.returncode, lauf.stdout), (0, ""), lauf.stderr)
        self.assertEqual(self.apt(), [])

    def test_s2_negativ_nach_gescheitertem_bau_entfernt_der_naechste_bau_sie(self):
        self.merker.parent.mkdir(parents=True)
        self.merker.write_text("libgdbm-dev\n", encoding="utf-8")
        lauf = self.lauf("python_tun\n", ("melden", "paket_da", "python_tun"), wert("BAU_PAKETE").split())
        self.assertEqual(lauf.returncode, 0, lauf.stderr)
        self.assertEqual(self.apt(), ["purge -y -q --auto-remove libgdbm-dev"])
        self.assertEqual(lauf.stdout, "[B2] Bau-Pakete für Python: nach dem Bau entfernt: libgdbm-dev\n")
        ausfuehrbar(self.falsch / "make", "#!/bin/sh\nexit 1\n")
        self.log.unlink()
        lauf = self.lauf("python_tun\n", ("melden", "paket_da", "python_tun"), [p for p in wert("BAU_PAKETE").split() if p != "uuid-dev"])
        self.assertEqual(lauf.returncode, 1)
        self.assertIn("FEHLER [B2]", lauf.stderr)
        self.assertEqual(self.apt(), ["update -q", "install -y -q --no-install-recommends uuid-dev"], "ohne Bau kein Entfernen")
        self.assertEqual(self.merker.read_text(encoding="utf-8"), "uuid-dev\n", "der Merker überlebt den gescheiterten Bau")


class U16dPython(_Lauf):
    """k3 und Festlegung 3: Python 3.14.x mit venv, ensurepip, ssl, sqlite3 ist „schon da“; die Meldung nennt die Quelle (aufgelöster Pfad)."""

    def falsches_python(self):
        return ausfuehrbar(self.tmp / "python3", '#!/bin/sh\ncase "$3" in *version_info*) echo "$PV" ;; *venv*) exit "$IMP" ;; esac\n')

    def test_s3_waechter_nimmt_jedes_3_14(self):
        python = self.falsches_python()
        rumpf = f'PYTHON="{python}"\nPYTHON_PREFIX="$D/prefix"\nPY_VERSION=3.14.2\nif python_da; then echo gruen; else echo rot; fi\n'
        for pv, imp, erwartet in (("3.14", "0", "gruen"), ("3.13", "0", "rot"), ("3.15", "0", "rot"), ("3.14", "1", "rot")):
            with self.subTest(pv=pv, imp=imp):
                lauf = self.sh(mit_funktionen(("python_da",), rumpf), PV=pv, IMP=imp)
                self.assertEqual((lauf.returncode, lauf.stdout), (0, erwartet + "\n"), lauf.stderr)
        python.unlink()
        lauf = self.sh(mit_funktionen(("python_da",), rumpf), PV="3.14", IMP="0")
        self.assertEqual(lauf.stdout, "rot\n", "ohne Python rot")

    def test_s3_meldung_nennt_die_quelle(self):
        verweis = self.tmp / "bin" / "python3"
        verweis.symlink_to(sys.executable)
        echt = os.path.realpath(sys.executable)
        version = "%d.%d.%d" % sys.version_info[:3]
        faelle = ((str(self.tmp / "prefix"), f"[B2] Python-Quelle: {echt} (Python {version}, Verweis von {verweis} auf ein Python außerhalb von "
                                              f"{self.tmp / 'prefix'}, etwa deadsnakes)\n"),
                  (os.path.dirname(os.path.dirname(echt)), f"[B2] Python-Quelle: {echt} (Python {version}, unter "
                                                           f"{os.path.dirname(os.path.dirname(echt))}, aus der Quelle gebaut)\n"))
        for prefix, erwartet in faelle:
            with self.subTest(prefix=prefix):
                lauf = self.sh(mit_funktionen(("melden", "python_quelle"), f'PYTHON="{verweis}"\nPYTHON_PREFIX="{prefix}"\npython_quelle\n'))
                self.assertEqual((lauf.returncode, lauf.stdout), (0, erwartet), lauf.stderr)

    def test_s3_teil1_meldet_die_quelle_nach_dem_python_schritt(self):
        teil1 = funktion("teil1")
        self.assertLess(teil1.index("python_da python_tun\n"), teil1.index("    python_quelle\n"))
        self.assertLess(teil1.index("    python_quelle\n"), teil1.index("pyyaml_da pyyaml_tun"))


class U16dFirmaDirekt(_Lauf):
    """k4: `./firma` läuft über seine erste Zeile, nicht über `sh`. Belegt mit einer ersten Zeile `#!/usr/bin/touch`: direkt legt touch die Datei
    `stop` bzw. `pruefen` an, über `sh` liefe der Rumpf und legte `ueber-sh` an."""

    def firma(self):
        firma = self.tmp / "firma"
        (firma / "laufzeit").mkdir(parents=True)
        (firma / "geruest" / ".git").mkdir(parents=True)
        ausfuehrbar(firma / "firma", "#!/usr/bin/touch\n: >ueber-sh\n")
        return firma

    def test_s4_stop_direkt(self):
        firma = self.firma()
        lauf = self.sh(mit_funktionen(("stop_tun",), "stop_tun\n"), ZIEL=str(firma))
        self.assertEqual(lauf.returncode, 0, lauf.stderr)
        self.assertTrue((firma / "stop").exists())
        self.assertFalse((firma / "ueber-sh").exists())

    def test_s4_pruefen_direkt(self):
        firma = self.firma()
        (firma / "laufzeit" / "STOP").write_text("", encoding="utf-8")
        lauf = U16dTeil2.teil2_lauf(self, firma)
        self.assertEqual(lauf.returncode, 0, lauf.stderr)
        self.assertIn("[C4] ./firma pruefen: grün\n", lauf.stdout)
        self.assertTrue((firma / "pruefen").exists())
        self.assertFalse((firma / "ueber-sh").exists())

    def test_s4_kein_sh_vor_firma(self):
        self.assertIsNone(re.search(r"\bsh \./firma", ohne_kommentare()))
        self.assertEqual(len(re.findall(r"\(\s*cd \"\$ZIEL\" && \./firma (?:stop|pruefen) \)", text())), 2)


TEIL2_FUNKTIONEN = ("verweigern", "melden", "schritt", "pfad_real", "firma_da", "stop_da", "stop_tun", "geruest_holen", "teil2")


class U16dTeil2(_Lauf):
    """k6 (high, low): C4 läuft bei jedem Lauf, Rot endet rot; Weigerungen während eines Schritts enden mit Exit 2."""

    def teil2_lauf(self, ziel, vorher="", python="/bin/sh", **mehr):
        archiv = self.tmp / "archiv.tar.gz"
        archiv.write_bytes(b"x")
        rumpf = (f'FIRMENBENUTZER=coase-firma\nPYTHON="{python}"\nRAD="$D/rad"\nINTEROP_EINTRAG="$D/binfmt_misc/WSLInterop"\n{vorher}'
                 f'teil2 --archiv "{archiv}" --ziel "{ziel}" --git-name "Vorname Nachname" --git-email a@example.invalid\n')
        return self.sh(mit_funktionen(TEIL2_FUNKTIONEN, rumpf), PATH=f"{self.bin}:/usr/bin:/bin", FALSCH_UID="1000", FALSCH_NAME="coase-firma",
                       TMPDIR=str(self.tmp), **mehr)

    def rote_oder_gruene_firma(self):
        firma = self.tmp / "firma"
        (firma / "laufzeit").mkdir(parents=True)
        (firma / "geruest" / ".git").mkdir(parents=True)
        ausfuehrbar(firma / "firma", '#!/bin/sh\ncase "$1" in\n  stop) : >laufzeit/STOP ;;\n  pruefen) echo pruefen >>aufrufe; exit "$ROT" ;;\nesac\n')
        return firma

    def test_s6_zweiter_lauf_rote_firma_endet_rot(self):
        firma = self.rote_oder_gruene_firma()
        lauf = self.teil2_lauf(firma, ROT="1")
        self.assertEqual(lauf.returncode, 1, (lauf.stdout, lauf.stderr))
        self.assertIn("[C1] Gerüst aus dem Bündel im Archiv: schon da\n", lauf.stdout)
        self.assertIn("[C5] ./firma stop: eingerichtet\n", lauf.stdout)
        self.assertNotIn("[C4]", lauf.stdout)
        self.assertNotIn("Teil 2 fertig", lauf.stdout)
        self.assertIn("FEHLER [C4] ./firma pruefen endete mit 1", lauf.stderr)
        self.assertEqual((firma / "aufrufe").read_text(encoding="utf-8"), "pruefen\n")
        self.assertTrue((firma / "laufzeit" / "STOP").exists(), "auch rot unter STOP")

    def test_s6_gegenprobe_zweiter_lauf_gruene_firma(self):
        firma = self.rote_oder_gruene_firma()
        (firma / "laufzeit" / "STOP").write_text("", encoding="utf-8")
        lauf = self.teil2_lauf(firma, ROT="0")
        self.assertEqual(lauf.returncode, 0, lauf.stderr)
        self.assertIn("[C5] ./firma stop: schon da\n[C4] ./firma pruefen: grün\nTeil 2 fertig", lauf.stdout)
        self.assertEqual((firma / "aufrufe").read_text(encoding="utf-8"), "pruefen\n", "C4 läuft auch im zweiten Lauf")

    def test_s6_spawn_verweigert_exit_2(self):
        python = ausfuehrbar(self.tmp / "spawn-python", '#!/bin/sh\necho "REFUSED probe_grund" >&2\nexit "$CODE"\n')
        vorher = 'geruest_holen() { mkdir -p "$QUELLE/geruest/bootstrap"; }\n'
        lauf = self.teil2_lauf(self.tmp / "ziel", vorher, python, CODE="2")
        self.assertEqual(lauf.returncode, 2, (lauf.stdout, lauf.stderr))
        self.assertIn("REFUSED probe_grund", lauf.stderr)
        self.assertIn("FEHLER [C2] spawn.py endete mit 2", lauf.stderr)
        lauf = self.teil2_lauf(self.tmp / "ziel", vorher, python, CODE="1")
        self.assertEqual(lauf.returncode, 1, "Gegenprobe: eine rote Prüfung von spawn.py bleibt Exit 1")


# O168: Die Attrappe `firma` in S807RechnerNachStop reicht `rechner …` an die echte CLI weiter, wie Gruender sie im eigenen Terminal aufruft. Das Terminal kommt
# über die Testnaht im Prozess (`kern._TESTNAHT`, wie `terminal._TREIBER_NAHT`), nie über eine Umgebungsvariable; COASE_HOME setzt die Attrappe wie
# `bootstrap/vorlagen/firma`. Ob der echte Weg ohne Naht ein Terminal verlangt, prüfen tests/test_s807_rechner.py (O168Rechte, O168Terminal).
RECHNER_ECHT = """import sys
sys.path.insert(0, @PLATTFORMEN@)
import kern
kern._TESTNAHT.set({"terminal": True})
import cli
sys.exit(cli.main(sys.argv[1:]))
"""
# Was die echte CLI in laufzeit/ für die Kette anlegt (`kern.db_pfad`, `kern.nachweis_pfad`, Dateien von SQLite im WAL-Modus).
KETTE_DATEIEN = ("firma.sqlite", "firma.sqlite-wal", "firma.sqlite-shm", "nachweis.jsonl")


def plattform_funktion(modul, name):
    """Der Quelltext der Funktion `name` aus plattformen/<modul>.py, ohne das Modul zu importieren (dieser Test setzt den Ordner nicht in den Suchpfad)."""
    quelle = (REPO / "plattformen" / f"{modul}.py").read_text(encoding="utf-8")
    knoten = next(k for k in ast.parse(quelle).body if isinstance(k, ast.FunctionDef) and k.name == name)
    return ast.get_source_segment(quelle, knoten)


class S807RechnerNachStop(_Lauf):
    """S-807, FR-313: C3 (Schlüssel `rechner`) läuft erst nach C5; scheitert C3, steht die Firma trotzdem unter STOP (B1). Geschrieben wird atomar (B2).
    O168 (geänderte Prüfgrundlage, Grund in Ergebnisdatei der Umsetzung): C3 läuft über die Verben `./firma rechner zeigen` und `./firma rechner setzen`. Die Attrappe
    `firma` reicht `rechner` darum an die echte CLI weiter (`RECHNER_ECHT`), am Terminal des Gründers über die Testnaht wie `terminal._TREIBER_NAHT`; `stop`
    und `pruefen` bleiben Attrappe. Die echte CLI schreibt dabei die Kette (`firma.sqlite`, `nachweis.jsonl`); „keine temporäre Datei“ gilt weiter streng."""

    def lauf(self, firma, konfiguration):
        (firma / "laufzeit" / "konfiguration.json").write_text(konfiguration, encoding="utf-8")
        archiv = self.tmp / "archiv.tar.gz"
        archiv.write_bytes(b"x")
        rumpf = (f'FIRMENBENUTZER=coase-firma\nPYTHON="{sys.executable}"\nRAD="$D/rad"\nINTEROP_EINTRAG="$D/binfmt_misc/WSLInterop"\n'
                 f'teil2 --archiv "{archiv}" --ziel "{firma}" --git-name "Vorname Nachname" --git-email a@example.invalid --rechner main\n')
        return self.sh(mit_funktionen(TEIL2_FUNKTIONEN + ("rechner_da", "rechner_tun"), rumpf), PATH=f"{self.bin}:/usr/bin:/bin",
                       FALSCH_UID="1000", FALSCH_NAME="coase-firma", TMPDIR=str(self.tmp))

    def firma(self):
        firma = self.tmp / "firma"
        (firma / "laufzeit").mkdir(parents=True)
        (firma / "geruest" / ".git").mkdir(parents=True)
        naht = ausfuehrbar(self.tmp / "rechner_echt.py", RECHNER_ECHT.replace("@PLATTFORMEN@", repr(str(REPO / "plattformen"))))
        ausfuehrbar(firma / "firma", '#!/bin/sh\ncase "$1" in\n  stop) : >laufzeit/STOP ;;\n  pruefen) echo pruefen >>aufrufe ;;\n'
                                     f'  rechner) echo "rechner $2" >>aufrufe; COASE_HOME={shlex.quote(str(firma))}; export COASE_HOME; '
                                     f'exec {shlex.quote(sys.executable)} {shlex.quote(str(naht))} "$@" ;;\nesac\n')
        return firma

    def laufzeit_ohne_kette(self, firma):
        """Die Dateien in laufzeit/ ohne die der Kette, die die echte CLI schreibt; keine temporäre Datei (`.konfiguration-…tmp`) darf darunter sein."""
        namen = sorted(p.name for p in (firma / "laufzeit").iterdir())
        self.assertEqual([n for n in namen if n.endswith(".tmp")], [], "keine temporäre Datei bleibt")
        return [n for n in namen if n not in KETTE_DATEIEN]

    def test_reihenfolge_c5_vor_c3_vor_c4(self):
        teil2 = funktion("teil2")
        stellen = [teil2.index(w) for w in ("schritt C5 ", "schritt C3 ", "./firma pruefen")]
        self.assertEqual(stellen, sorted(stellen))

    def test_negativ_kaputte_konfiguration_firma_steht_unter_stop(self):
        firma = self.firma()
        for kaputt, code in (("{kein json", 1), ("[1, 2]", 3)):
            with self.subTest(konfiguration=kaputt):
                (firma / "laufzeit" / "STOP").unlink(missing_ok=True)
                lauf = self.lauf(firma, kaputt)
                self.assertNotEqual(lauf.returncode, 0, (lauf.stdout, lauf.stderr))
                self.assertEqual(lauf.returncode, code, "Exit wie bis O168: kein JSON 1, kein JSON-Objekt 3")
                self.assertIn("[C5] ./firma stop: eingerichtet\n", lauf.stdout)
                self.assertTrue((firma / "laufzeit" / "STOP").exists(), "C3 rot, die Firma steht trotzdem unter STOP")
                self.assertNotIn("Teil 2 fertig", lauf.stdout)
                self.assertEqual((firma / "laufzeit" / "konfiguration.json").read_text(encoding="utf-8"), kaputt, "nichts geschrieben")
                self.assertEqual(self.laufzeit_ohne_kette(firma), ["STOP", "konfiguration.json"], "keine temporäre Datei bleibt")

    def test_gegenprobe_rechner_gesetzt_andere_schluessel_bleiben_atomar(self):
        firma = self.firma()
        ziel = firma / "laufzeit" / "konfiguration.json"
        ziel.write_text("{}", encoding="utf-8")
        ziel.chmod(0o640)
        lauf = self.lauf(firma, '{"anders": 1}')
        self.assertEqual(lauf.returncode, 0, (lauf.stdout, lauf.stderr))
        self.assertIn("[C5] ./firma stop: eingerichtet\n[C3] Schlüssel rechner=main in laufzeit/konfiguration.json: eingerichtet\n[C4]", lauf.stdout)
        self.assertEqual(json.loads(ziel.read_text(encoding="utf-8")), {"anders": 1, "rechner": "main"})
        self.assertEqual(ziel.stat().st_mode & 0o777, 0o640, "Rechte der Datei bleiben")
        self.assertEqual(self.laufzeit_ohne_kette(firma), ["STOP", "konfiguration.json"])
        # O168: der atomare Schreibweg steht seit O168 in der Plattform (eine Funktion), rechner_tun ruft nur das Verb
        weg = plattform_funktion("container_lauf", "rechner_schreiben")
        self.assertIn("os.replace(tmp, pfad)", weg)
        self.assertIn("os.fsync(", weg)
        self.assertNotIn('open(pfad, "w"', weg)
        self.assertIn('./firma rechner setzen "$RECHNER_KENNUNG" --mensch gruender', funktion("rechner_tun"))
        lauf = self.lauf(firma, '{"anders": 1, "rechner": "main"}')
        self.assertIn("[C3] Schlüssel rechner=main in laufzeit/konfiguration.json: schon da\n", lauf.stdout)

    def test_s168_k4_c3_ueber_die_verben_ohne_eigenes_python(self):
        """O168 (k4): Wächter und Tat von C3 rufen nur `./firma rechner zeigen` bzw. `./firma rechner setzen`, kein `$PYTHON` und kein Programmtext im
        Skript. Am alten Stand rot: rechner_da und rechner_tun riefen `"$PYTHON" -I` mit eigenem Python (Heredoc PYTHON in rechner_tun)."""
        for name, verb in (("rechner_da", "./firma rechner zeigen"), ("rechner_tun", "./firma rechner setzen")):
            with self.subTest(funktion=name):
                rumpf = funktion(name)
                self.assertIn(verb, rumpf)
                self.assertIn('cd "$ZIEL" && ', rumpf)
                for fremd in ("$PYTHON", "json", "tempfile", "os.replace"):
                    self.assertNotIn(fremd, rumpf, fremd)
                self.assertIsNone(HEREDOC.search(rumpf), "kein Programmtext im Skript")

    def test_s168_k4_zweiter_lauf_schon_da_ohne_schreiben(self):
        """O168 (k4): Verhalten unverändert, jetzt über das Verb: Steht der Wert schon, fragt C3 nur `./firma rechner zeigen`, meldet „schon da“, ruft
        `setzen` nicht, und die Datei bleibt dieselbe (Inode, Zeitstempel, Inhalt). Am alten Stand rot: Der Wächter las die Datei mit eigenem Python, die Firma
        sah keinen Aufruf `rechner zeigen`."""
        firma = self.firma()
        ziel = firma / "laufzeit" / "konfiguration.json"
        ziel.write_text('{"anders": 1, "rechner": "main"}', encoding="utf-8")
        os.utime(ziel, ns=(10**18, 10**18))
        vorher = (ziel.stat().st_ino, ziel.stat().st_mtime_ns, ziel.read_bytes())
        (firma / "laufzeit" / "STOP").write_text("", encoding="utf-8")
        archiv = self.tmp / "archiv.tar.gz"
        archiv.write_bytes(b"x")
        rumpf = (f'FIRMENBENUTZER=coase-firma\nPYTHON="{sys.executable}"\nRAD="$D/rad"\nINTEROP_EINTRAG="$D/binfmt_misc/WSLInterop"\n'
                 f'teil2 --archiv "{archiv}" --ziel "{firma}" --git-name "Vorname Nachname" --git-email a@example.invalid --rechner main\n')
        lauf = self.sh(mit_funktionen(TEIL2_FUNKTIONEN + ("rechner_da", "rechner_tun"), rumpf), PATH=f"{self.bin}:/usr/bin:/bin",
                       FALSCH_UID="1000", FALSCH_NAME="coase-firma", TMPDIR=str(self.tmp))
        self.assertEqual(lauf.returncode, 0, (lauf.stdout, lauf.stderr))
        self.assertIn("[C5] ./firma stop: schon da\n[C3] Schlüssel rechner=main in laufzeit/konfiguration.json: schon da\n[C4]", lauf.stdout)
        self.assertEqual((ziel.stat().st_ino, ziel.stat().st_mtime_ns, ziel.read_bytes()), vorher, "nicht geschrieben")
        self.assertEqual((firma / "aufrufe").read_text(encoding="utf-8").splitlines(), ["rechner zeigen", "pruefen"], "nur der Wächter, kein setzen")


class U16dGeruest(_Lauf):
    """k6 (low): manifest ohne `commit` ist `REFUSED manifest_ohne_commit`, kein Traceback; ein Archiv ohne Gerüst endet mit Exit 2."""

    def holen(self, mitglieder):
        archiv = self.tmp / "archiv.tar.gz"
        with tarfile.open(archiv, "w:gz") as tar:
            for name, inhalt in mitglieder.items():
                info = tarfile.TarInfo(name)
                info.size = len(inhalt)
                tar.addfile(info, io.BytesIO(inhalt))
        quelle = self.tmp / "quelle"
        quelle.mkdir(exist_ok=True)
        rumpf = f'PYTHON="{sys.executable}"\nARCHIV="{archiv}"\nQUELLE="{quelle}"\ngeruest_holen\necho weiter\n'
        return self.sh(mit_funktionen(("verweigern", "geruest_holen"), rumpf))

    def test_s6_manifest_ohne_commit_verweigert(self):
        for manifest in (b"{}", b"[]", b'{"commit": 5}', b'{"commit": ""}', b"kein json"):
            with self.subTest(manifest=manifest):
                lauf = self.holen({"manifest.json": manifest, "geruest.bundle": b"x"})
                self.assertEqual(lauf.returncode, 2, lauf.stderr)
                self.assertEqual(lauf.stderr.splitlines()[0], "REFUSED manifest_ohne_commit", lauf.stderr)
                self.assertNotIn("Traceback", lauf.stderr)
                self.assertEqual(lauf.stdout, "")

    def test_s6_archiv_ohne_geruest_exit_2(self):
        lauf = self.holen({"manifest.json": b'{"commit": "abcdef1"}'})
        self.assertEqual(lauf.returncode, 2, lauf.stderr)
        self.assertEqual(lauf.stderr.splitlines()[0], "REFUSED archiv_ohne_geruest", lauf.stderr)
        self.assertEqual(lauf.stdout, "")

    def test_s6_weigerungen_im_schritt_mit_exit_2_in_der_doku(self):
        zeilen = (REPO / "plattformen" / "SCHNITTSTELLEN.md").read_text(encoding="utf-8").splitlines()
        start = zeilen.index("## U16c Einrichtungsskript für Main (`umzug/einrichten.sh`)")
        abschnitt = "\n".join(zeilen[start:next(i for i in range(start + 1, len(zeilen)) if zeilen[i].startswith("## "))])
        self.assertNotIn("Exit 1)", abschnitt)
        self.assertIn("auch während eines Schritts Exit 2", abschnitt)


class U16dPip(_Lauf):
    """k6 (medium): `pip download` ohne `--root-user-action` (die Option gibt es nur für `pip install`)."""

    def test_s6_pip_download_ohne_root_user_action(self):
        """U16e: pip läuft aus dem Wegwerf-venv (Festlegung 1), und das Wheel wird vor dem Ablegen gegen --pyyaml-sha256 geprüft. Die Attrappe legt darum
        beim Aufruf `-m venv <Ordner>` ein `bin/pip` mit derselben Prüfung an wie bis U16d das falsche Python selbst, und die Prüfsumme ist die des
        (leeren) Wheels; bis U16d prüfte das falsche Python die Argumente von `$PYTHON -m pip download`, die Summe blieb ungeprüft."""
        pip = ('#!/bin/sh\nfor a in "$@"; do case "$a" in --root-user-action*) echo "no such option: $a" >&2; exit 2 ;; esac; done\n'
               'while [ $# -gt 0 ]; do if [ "$1" = -d ]; then mkdir -p "$2"; : >"$2/PyYAML-6.0.3-cp314-cp314-linux_x86_64.whl"; fi; shift; done\n')
        python = ausfuehrbar(self.tmp / "python3", '#!/bin/sh\nfor v in "$@"; do :; done\nmkdir -p "$v/bin"\n'
                                                   f"cat >\"$v/bin/pip\" <<'PIP'\n{pip}PIP\nchmod 755 \"$v/bin/pip\"\n")
        falsch = self.tmp / "falsch"
        falsch.mkdir()
        sha256sum_attrappe(falsch)
        rumpf = f'PYTHON="{python}"\nRAD="$D/rad"\nPYYAML=PyYAML==6.0.3\nYAML_SHA256={hashlib.sha256(b"").hexdigest()}\npyyaml_tun\n'
        lauf = self.sh(mit_funktionen(("verweigern", "pyyaml_tun"), rumpf), TMPDIR=str(self.tmp), PATH=f"{falsch}:/usr/bin:/bin")
        self.assertEqual(lauf.returncode, 0, lauf.stderr)
        self.assertEqual([p.name for p in (self.tmp / "rad").iterdir()], ["PyYAML-6.0.3-cp314-cp314-linux_x86_64.whl"])
        self.assertNotIn("--root-user-action", funktion("pyyaml_tun"))


class U16dZiel(_Lauf):
    """k6 (low): Windows-Laufwerke am aufgelösten Pfad; `/mnt` selbst und alles darunter, auch über `..` und Verknüpfungen."""

    def ziel(self, ziel):
        return self.skript("teil2", *Weigerungen.teil2(self, **{"--ziel": ziel}))

    def test_s6_mnt_aufgeloest_verweigert(self):
        wurzel = self.tmp / "wurzel"
        wurzel.symlink_to("/")
        for ziel in ("/mnt", "/mnt/", "/mnt/./c", "/../mnt/c/firma", "/gibt-es-nicht-u16d/../mnt/c/firma", f"{wurzel}/mnt/c/firma",
                     f"{self.tmp}/a/../../../../../../../../../../../../../../../../mnt/c"):
            with self.subTest(ziel=ziel):
                self.verweigert(self.ziel(ziel), "ziel_auf_windows_laufwerk")
        # Gegenprobe: andere Pfade gelten nicht als Laufwerk, die Prüfung geht bis zur nächsten Weigerung weiter.
        for ziel in (f"{self.tmp}/a/../ziel", "/mntx/firma", f"{self.tmp}/mnt/c"):
            with self.subTest(gegenprobe=ziel):
                self.verweigert(self.ziel(ziel), "falscher_benutzer")


class U16dDoku(unittest.TestCase):
    def test_s5_anleitung_nennt_u16d(self):
        text_ = (REPO / "bootstrap" / "repo-inhalt-und-sicherung.md").read_text(encoding="utf-8")
        for wort in ("U16d", "`[user] default=coase-firma`", "deadsnakes"):
            self.assertIn(wort, text_, wort)


# --- U16e: Teil 1 auf Main grün (Python ohne pip-Modul), kein Abbruch ohne Zeile, Aufräumen per trap, Lows der blinden Prüfung von U16d -----------

PYYAML_RAD = "PyYAML-6.0.3-cp314-cp314-manylinux_2_17_x86_64.whl"
# Ein Python wie deadsnakes auf Main: 3.14 mit venv, aber ohne Modul pip. `-m pip` und `-m ensurepip` scheitern mit „No module named pip“;
# `-m venv <Ordner>` legt `<Ordner>/bin/pip` an (die Attrappe von pip im venv). Jeder Aufruf steht in $PYLOG, jeder Aufruf von pip in $PIPLOG.
PYTHON_OHNE_PIP = r'''#!/bin/sh
echo "$*" >>"$PYLOG"
case " $* " in
  *" -m pip "*|*" -m ensurepip "*) echo "python3.14: No module named pip" >&2; exit 1 ;;
  *" -m venv "*) ;;
  *) exit 0 ;;
esac
if [ -n "${VENV_FEHLER:-}" ]; then echo "Error: venv kaputt" >&2; exit 1; fi
for v in "$@"; do :; done
mkdir -p "$v/bin"
cat >"$v/bin/pip" <<'PIP'
#!/bin/sh
echo "$*" >>"$PIPLOG"
[ "$1" = download ] || exit 3
case " $* " in *" --require-hashes "*) ;; *) echo "ohne --require-hashes" >&2; exit 4 ;; esac
if [ -n "${PIP_FEHLER:-}" ]; then echo "$PIP_FEHLER" >&2; exit 1; fi
while [ $# -gt 0 ]; do
  if [ "$1" = -d ]; then mkdir -p "$2"; printf '%s' "$INHALT" >"$2/PyYAML-6.0.3-cp314-cp314-manylinux_2_17_x86_64.whl"; fi
  shift
done
PIP
chmod 755 "$v/bin/pip"
'''
PYYAML_FUNKTIONEN = ("verweigern", "melden", "schritt", "ende", "pyyaml_da", "pyyaml_tun")
HASH_FALSCH = "ERROR: THESE PACKAGES DO NOT MATCH THE HASHES FROM THE REQUIREMENTS FILE."


class _U16eWheel(_Lauf):
    def setUp(self):
        super().setUp()
        self.falsch = self.tmp / "falsch"
        self.falsch.mkdir()
        sha256sum_attrappe(self.falsch)
        self.python = ausfuehrbar(self.tmp / "python3.14", PYTHON_OHNE_PIP)
        self.temp = self.tmp / "temp"
        self.temp.mkdir()
        (self.tmp / "opt").mkdir()
        self.rad = self.tmp / "opt" / "coaseai" / "wheels"
        self.pylog, self.piplog = self.tmp / "python.log", self.tmp / "pip.log"

    def wheel(self, inhalt="wheel", summe_von="wheel", **mehr):
        """Der Schritt B2 für PyYAML wie in teil1 (mit `trap ende EXIT`), danach `echo weiter`."""
        rumpf = (f'PYTHON="{self.python}"\nRAD="{self.rad}"\nPYYAML=PyYAML==6.0.3\nYAML_SHA256={hashlib.sha256(summe_von.encode()).hexdigest()}\n'
                 'trap ende EXIT\nschritt B2 "PyYAML" pyyaml_da pyyaml_tun\necho weiter\n')
        umgebung = {"PATH": f"{self.falsch}:/usr/bin:/bin", "TMPDIR": str(self.temp), "PYLOG": str(self.pylog), "PIPLOG": str(self.piplog),
                    "INHALT": inhalt, **mehr}
        return self.sh(mit_funktionen(PYYAML_FUNKTIONEN, rumpf), **umgebung)

    def zeilen(self, pfad):
        return pfad.read_text(encoding="utf-8").splitlines() if pfad.exists() else []

    def temp_leer(self):
        self.assertEqual(sorted(p.name for p in self.temp.iterdir()), [], "kein Temp-Ordner bleibt zurück")


class U16eOhnePip(_U16eWheel):
    """k1: Ein Python ohne Modul pip (deadsnakes auf Main) kommt durch den Schritt PyYAML; pip kommt aus einem Wegwerf-venv, kein systemweites pip."""

    def test_s1_python_ohne_pip_kommt_durch_den_pyyaml_schritt(self):
        # Gegenprobe zuerst: die Attrappe hat wirklich kein pip (wie deadsnakes auf Main, Messung 06:41).
        ohne = subprocess.run([str(self.python), "-m", "pip", "--version"], capture_output=True, text=True,
                              env={"PATH": "/usr/bin:/bin", "PYLOG": str(self.tmp / "gegenprobe.log")})
        self.assertEqual(ohne.returncode, 1)
        self.assertIn("No module named pip", ohne.stderr)
        lauf = self.wheel()
        self.assertEqual((lauf.returncode, lauf.stdout, lauf.stderr), (0, "[B2] PyYAML: eingerichtet\nweiter\n", ""))
        self.assertEqual([p.name for p in self.rad.iterdir()], [PYYAML_RAD])
        self.assertEqual((self.rad / PYYAML_RAD).read_text(encoding="utf-8"), "wheel")
        self.temp_leer()

    def test_s1_kein_systemweites_pip(self):
        self.assertEqual(self.wheel().returncode, 0)
        aufrufe = self.zeilen(self.pylog)
        self.assertEqual(len(aufrufe), 1, aufrufe)
        self.assertRegex(aufrufe[0], r"^-I -m venv \S+/v$", "genau ein Aufruf des Pythons: das Wegwerf-venv")
        self.assertFalse(any("-m pip" in a or "ensurepip" in a for a in aufrufe), aufrufe)
        pip = self.zeilen(self.piplog)
        self.assertEqual(len(pip), 1, pip)
        self.assertTrue(pip[0].startswith("download "), pip)
        for wort in ("--require-hashes", "--only-binary=:all:", "--no-deps"):
            self.assertIn(wort, pip[0].split())
        code = ohne_kommentare(funktion("pyyaml_tun"))
        self.assertIn('"$PYTHON" -I -m venv "$y_tmp/v"', code)
        self.assertIn('"$y_tmp/v/bin/pip" download', code)
        self.assertNotIn("ensurepip", code, "kein pip für das System-Python")
        for verboten in ('"$PYTHON" -m pip', "python3-pip", "get-pip"):
            self.assertNotIn(verboten, ohne_kommentare(), verboten)

    def test_s1_zweiter_lauf_schon_da(self):
        self.assertEqual(self.wheel().returncode, 0)
        self.pylog.unlink()
        lauf = self.wheel()
        self.assertEqual((lauf.returncode, lauf.stdout), (0, "[B2] PyYAML: schon da\nweiter\n"), lauf.stderr)
        self.assertFalse(self.pylog.exists(), "kein venv im zweiten Lauf")

    def test_s1_negativ_venv_scheitert_mit_zeile(self):
        lauf = self.wheel(VENV_FEHLER="1")
        self.assertEqual((lauf.returncode, lauf.stdout), (1, ""), lauf.stderr)
        self.assertIn("FEHLER [B2] PyYAML==6.0.3: Wegwerf-venv mit pip nicht angelegt", lauf.stderr)
        self.assertIn("Exit 1", lauf.stderr)
        self.assertNotIn("abgebrochen mit Exit", lauf.stderr, "genau eine Zeile")
        self.assertFalse(self.rad.exists())
        self.temp_leer()


class U16eWheelFehler(_U16eWheel):
    """k2: Fehler im Schritt PyYAML: REFUSED bzw. FEHLER mit Exit-Code, Temp-Ordner weg, kein leerer Ordner der Wheels."""

    def ohne_rad(self):
        self.assertFalse(self.rad.exists(), "kein leerer Ordner der Wheels")
        self.assertFalse(self.rad.parent.exists(), "auch /opt/coaseai nicht, wenn das Skript ihn angelegt hätte")
        self.assertTrue((self.tmp / "opt").is_dir())
        self.temp_leer()

    def test_s2_falsche_pruefsumme_des_wheels_refused(self):
        lauf = self.wheel(inhalt="anders", summe_von="wheel")
        self.assertEqual((lauf.returncode, lauf.stdout), (2, ""), lauf.stderr)
        self.assertEqual(lauf.stderr.splitlines()[0], "REFUSED pyyaml_pruefsumme_falsch", lauf.stderr)
        self.assertNotIn("FEHLER", lauf.stderr)
        self.ohne_rad()

    def test_s2_pip_meldet_falsche_pruefsumme_refused(self):
        lauf = self.wheel(PIP_FEHLER=HASH_FALSCH)
        self.assertEqual((lauf.returncode, lauf.stdout), (2, ""), lauf.stderr)
        self.assertEqual(lauf.stderr.splitlines()[0], "REFUSED pyyaml_pruefsumme_falsch", lauf.stderr)
        self.ohne_rad()

    def test_s2_negativ_pip_scheitert_anders_fehler_mit_exit(self):
        lauf = self.wheel(PIP_FEHLER="ERROR: No matching distribution found for PyYAML==6.0.3")
        self.assertEqual((lauf.returncode, lauf.stdout), (1, ""), lauf.stderr)
        self.assertIn("No matching distribution", lauf.stderr, "der Grund von pip steht mit da")
        self.assertIn("FEHLER [B2] PyYAML==6.0.3: pip download endete mit 1, Exit 1", lauf.stderr)
        self.assertNotIn("REFUSED", lauf.stderr)
        self.ohne_rad()

    def test_s2_abbruch_nach_dem_anlegen_raeumt_den_leeren_ordner(self):
        """Scheitert das Ablegen nach dem Anlegen (Attrappe `install`: Ordner ja, Datei nein), bleibt kein leerer Ordner und kein Temp-Ordner."""
        ausfuehrbar(self.falsch / "install", '#!/bin/sh\nif [ "$1" = -d ]; then for a in "$@"; do :; done; mkdir -p "$a"; exit 0; fi\nexit 1\n')
        lauf = self.wheel()
        self.assertEqual((lauf.returncode, lauf.stdout), (1, ""), lauf.stderr)
        self.assertEqual(lauf.stderr, "FEHLER [B2] PyYAML: abgebrochen mit Exit 1\n")
        self.ohne_rad()

    def test_s2_gegenprobe_vorhandene_ordner_bleiben(self):
        ausfuehrbar(self.falsch / "install", '#!/bin/sh\nif [ "$1" = -d ]; then for a in "$@"; do :; done; mkdir -p "$a"; exit 0; fi\nexit 1\n')
        self.rad.parent.mkdir()
        self.assertEqual(self.wheel().returncode, 1)
        self.assertFalse(self.rad.exists())
        self.assertTrue(self.rad.parent.is_dir(), "/opt/coaseai war schon da und bleibt")
        self.rad.mkdir()
        self.assertEqual(self.wheel(inhalt="anders").returncode, 2)
        self.assertTrue(self.rad.is_dir(), "ein Ordner der Wheels, den es schon gab, bleibt, auch leer")
        self.temp_leer()


class U16eMeldung(_Lauf):
    """Festlegung 3 (k2): kein Abbruch ohne Zeile. `ende` meldet einen Abbruch ohne eigene Zeile mit Schritt und Exit-Code, sonst nichts doppelt."""

    def lauf(self, rumpf):
        return self.sh(mit_funktionen(("verweigern", "melden", "schritt", "ende"), "trap ende EXIT\n" + rumpf))

    def test_s2_abbruch_ueber_set_e_mit_zeile(self):
        lauf = self.lauf('w_da() { false; }\nw_tun() { false; echo nie; }\nschritt B9 "Probe" w_da w_tun\necho weiter\n')
        self.assertEqual((lauf.returncode, lauf.stdout, lauf.stderr), (1, "", "FEHLER [B9] Probe: abgebrochen mit Exit 1\n"))

    def test_s2_exit_code_bleibt(self):
        lauf = self.lauf('w_da() { false; }\nw_tun() { exit 7; }\nschritt B9 "Probe" w_da w_tun\n')
        self.assertEqual((lauf.returncode, lauf.stderr), (7, "FEHLER [B9] Probe: abgebrochen mit Exit 7\n"))

    def test_s2_abbruch_zwischen_den_schritten(self):
        lauf = self.lauf('w_da() { :; }\nw_tun() { :; }\nschritt B9 "Probe" w_da w_tun\nfalse\n')
        self.assertEqual((lauf.returncode, lauf.stdout, lauf.stderr), (1, "[B9] Probe: schon da\n", "FEHLER [teil1] außerhalb eines Schritts: abgebrochen mit Exit 1\n"))

    def test_s2_gegenprobe_refused_und_eigene_fehler_nicht_doppelt(self):
        lauf = self.lauf('w_da() { false; }\nw_tun() { verweigern probe_grund "Erklärung"; }\nschritt B9 "Probe" w_da w_tun\n')
        self.assertEqual((lauf.returncode, lauf.stderr), (2, "REFUSED probe_grund\nErklärung\n"))
        lauf = self.lauf('w_da() { false; }\nw_tun() { :; }\nschritt B9 "Probe" w_da w_tun\n')
        self.assertEqual((lauf.returncode, lauf.stderr), (1, "FEHLER [B9] Probe: nach dem Einrichten nicht wie verlangt, Exit 1\n"))
        lauf = self.lauf('w_da() { false; }\nw_tun() { : >"$D/da"; }\nw_da() { [ -e "$D/da" ]; }\nschritt B9 "Probe" w_da w_tun\n')
        self.assertEqual((lauf.returncode, lauf.stdout, lauf.stderr), (0, "[B9] Probe: eingerichtet\n", ""), "grün: keine Zeile von ende")

    def test_s2_teil1_setzt_den_trap_vor_dem_ersten_schritt(self):
        teil1 = funktion("teil1")
        self.assertIn("    trap ende EXIT\n", teil1)
        self.assertLess(teil1.index("teil1_nicht_als_root"), teil1.index("    trap ende EXIT\n"), "Weigerungen vor jeder Wirkung bleiben wie bisher")
        self.assertLess(teil1.index("    trap ende EXIT\n"), teil1.index("    schritt "))
        self.assertIn("GEMELDET=1", funktion("verweigern"))

    def test_s2_jede_fehlerzeile_in_teil1_mit_exit(self):
        zeilen = [z for name in ("schritt", "python_tun", "pyyaml_tun", "wsl_conf_tun") for z in funktion(name).splitlines() if 'echo "FEHLER' in z]
        self.assertGreaterEqual(len(zeilen), 5, zeilen)
        for zeile in zeilen:
            with self.subTest(zeile=zeile):
                self.assertRegex(zeile, r"Exit 1|Exit \$", "FEHLER-Zeile mit Exit-Code")


BAU_FUNKTIONEN = ("verweigern", "melden", "schritt", "paket_da", "python_tun", "ende")


class U16eBauPakete(_Lauf):
    """k3 (c): Bau-Pakete auch nach falscher Prüfsumme, gescheitertem Bau oder Abbruch über `set -e` wieder entfernt (Merker vor dem Installieren, trap)."""

    def setUp(self):
        super().setUp()
        self.falsch = self.tmp / "falsch"
        self.falsch.mkdir()
        self.log = self.tmp / "apt.log"
        ausfuehrbar(self.falsch / "apt-get", '#!/bin/sh\necho "$*" >>"$LOG"\n')
        ausfuehrbar(self.falsch / "dpkg-query", '#!/bin/sh\ncase " $INSTALLIERT " in *" $3 "*) printf "install ok installed" ;; *) exit 1 ;; esac\n')
        ausfuehrbar(self.falsch / "curl", '#!/bin/sh\nexit "${CURL_CODE:-0}"\n')
        ausfuehrbar(self.falsch / "sha256sum", '#!/bin/sh\ncat >/dev/null\nexit "${SUMME_CODE:-0}"\n')
        ausfuehrbar(self.falsch / "tar", '#!/bin/sh\nmkdir -p "$4/Python-$PY_VERSION"\nprintf \'#!/bin/sh\\nexit 0\\n\' >"$4/Python-$PY_VERSION/configure"\n'
                                         'chmod 755 "$4/Python-$PY_VERSION/configure"\n')
        ausfuehrbar(self.falsch / "make", '#!/bin/sh\nexit "${MAKE_CODE:-0}"\n')
        ausfuehrbar(self.falsch / "nproc", "#!/bin/sh\necho 1\n")
        self.merker = self.tmp / "lib" / "bau-pakete"
        self.temp = self.tmp / "temp"
        self.temp.mkdir()
        self.fehlend = ["uuid-dev", "libgdbm-dev"]

    def lauf(self, installiert=None, **mehr):
        if installiert is None:
            installiert = [p for p in wert("BAU_PAKETE").split() if p not in self.fehlend]
        umgebung = {"PATH": f"{self.falsch}:/usr/bin:/bin", "LOG": str(self.log), "INSTALLIERT": " ".join(installiert), "PY_VERSION": "3.14.2",
                    "BAU_PAKETE": wert("BAU_PAKETE"), "BAU_MERKER": str(self.merker), "PYTHON_PREFIX": str(self.tmp / "prefix"),
                    "PY_SHA256": SHA, "TMPDIR": str(self.temp), **mehr}
        rumpf = 'py_rot() { false; }\ntrap ende EXIT\nschritt B2 "Python" py_rot python_tun\n'
        return self.sh(mit_funktionen(BAU_FUNKTIONEN, rumpf), **umgebung)

    def apt(self):
        return self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []

    def entfernt(self, lauf):
        self.assertEqual(self.apt(), ["update -q", "install -y -q --no-install-recommends uuid-dev libgdbm-dev",
                                      "purge -y -q --auto-remove libgdbm-dev uuid-dev"])
        self.assertIn("[B2] Bau-Pakete für Python: nach dem Abbruch entfernt: libgdbm-dev uuid-dev\n", lauf.stdout)
        self.assertFalse(self.merker.exists(), "Merker leer, also weg")
        self.assertEqual(sorted(p.name for p in self.temp.iterdir()), [], "kein Temp-Ordner des Baus bleibt")

    def test_s3_gescheiterter_bau_entfernt_die_bau_pakete(self):
        lauf = self.lauf(MAKE_CODE="2")
        self.assertEqual(lauf.returncode, 1, lauf.stderr)
        self.assertIn("FEHLER [B2] Python 3.14.2: Bau aus der Quelle gescheitert, Exit 1", lauf.stderr)
        self.assertNotIn("abgebrochen mit Exit", lauf.stderr)
        self.entfernt(lauf)

    def test_s3_falsche_pruefsumme_entfernt_die_bau_pakete(self):
        lauf = self.lauf(SUMME_CODE="1")
        self.assertEqual(lauf.returncode, 2, lauf.stderr)
        self.assertEqual(lauf.stderr.splitlines()[0], "REFUSED python_pruefsumme_falsch", lauf.stderr)
        self.entfernt(lauf)

    def test_s3_abbruch_ueber_set_e_entfernt_die_bau_pakete(self):
        lauf = self.lauf(CURL_CODE="22")
        self.assertEqual(lauf.returncode, 22, lauf.stderr)
        self.assertEqual(lauf.stderr, "FEHLER [B2] Python: abgebrochen mit Exit 22\n")
        self.entfernt(lauf)

    def test_s3_gegenprobe_erfolg_entfernt_genau_einmal(self):
        lauf = self.lauf()
        self.assertEqual(lauf.returncode, 1, "py_rot bleibt rot, der Schritt endet mit FEHLER nach dem Bau")
        self.assertEqual(self.apt(), ["update -q", "install -y -q --no-install-recommends uuid-dev libgdbm-dev",
                                      "purge -y -q --auto-remove libgdbm-dev uuid-dev"])
        self.assertIn("[B2] Bau-Pakete für Python: nach dem Bau entfernt: libgdbm-dev uuid-dev\n", lauf.stdout)
        self.assertNotIn("nach dem Abbruch", lauf.stdout)
        self.assertFalse(self.merker.exists())

    def test_s3_gegenprobe_fremde_bau_pakete_bleiben(self):
        self.fehlend = []
        lauf = self.lauf(MAKE_CODE="2")
        self.assertEqual(lauf.returncode, 1, lauf.stderr)
        self.assertEqual(self.apt(), [], "alles war schon da: nichts installiert, nichts entfernt")
        self.assertFalse(self.merker.exists() and self.merker.read_text(encoding="utf-8").strip())


class U16eZiel(_Lauf):
    """k3 (a) und (b): Ein Verweis ins Leere auf ein Windows-Laufwerk geht nicht an der Sperre vorbei; ein Kreis von Verweisen ist ziel_nicht_aufloesbar."""

    def ziel(self, ziel):
        return self.skript("teil2", *Weigerungen.teil2(self, **{"--ziel": str(ziel)}))

    def test_s3_verweis_ins_leere_auf_mnt_verweigert(self):
        direkt = self.tmp / "verweis"
        direkt.symlink_to("/mnt/c/firma-u16e")
        mittel = self.tmp / "laufwerk"
        mittel.symlink_to("/mnt/c")
        relativ = self.tmp / "relativ"
        relativ.symlink_to("../" * 40 + "mnt/c/firma-u16e")
        kette = self.tmp / "kette"
        kette.symlink_to("verweis")
        for ziel in (direkt, f"{direkt}/", mittel / "firma", relativ, kette, self.tmp / "kette" / "unter"):
            with self.subTest(ziel=ziel):
                self.verweigert(self.ziel(ziel), "ziel_auf_windows_laufwerk")
        # Gegenprobe: ein Verweis ins Leere anderswohin ist kein Laufwerk, die Prüfung geht bis zur nächsten Weigerung weiter.
        woanders = self.tmp / "verweis-woanders"
        woanders.symlink_to(self.tmp / "gibt-es-nicht" / "firma")
        mnt_name = self.tmp / "verweis-mntx"
        mnt_name.symlink_to("/mntx/firma")
        for ziel in (woanders, mnt_name, woanders / "unter"):
            with self.subTest(gegenprobe=ziel):
                self.verweigert(self.ziel(ziel), "falscher_benutzer")

    def test_s3_negativ_ziel_nicht_aufloesbar(self):
        (self.tmp / "a").symlink_to("b")
        (self.tmp / "b").symlink_to("a")
        for ziel in (self.tmp / "a", self.tmp / "a" / "firma"):
            with self.subTest(ziel=ziel):
                self.verweigert(self.ziel(ziel), "ziel_nicht_aufloesbar")
        if os.geteuid() != 0:  # root betritt jeden Ordner; dann prüft dieser Teil nichts (kein Übersprung, wie test_s6_shellcheck_wenn_verfuegbar)
            zu = self.tmp / "zu"
            (zu / "drin").mkdir(parents=True)
            zu.chmod(0)
            self.addCleanup(zu.chmod, 0o755)
            self.verweigert(self.ziel(zu / "drin" / "firma"), "ziel_nicht_aufloesbar")


# --- U16f: Unit coaseai-kein-interop meldet WSLInterop beim Boot ab (Linux → Windows), Teil 2 verweigert, solange der Eintrag registriert ist -------

INTEROP_FUNKTIONEN = ("verweigern", "melden", "schritt", "interop_unit", "interop_da", "interop_tun")
INTEROP_EINMAL = 'schritt B5 "interop" interop_da interop_tun\n'
INTEROP_NAME = "coaseai-kein-interop.service"
# Die Unit, wie auf Main von Hand angelegt und grün gemessen (Auftrag U16f, Messung 13.12.), ohne Kopfkommentar.
INTEROP_DIREKTIVEN = ["[Unit]", "DefaultDependencies=no", "After=systemd-binfmt.service proc-sys-fs-binfmt_misc.mount", "Before=sysinit.target",
                      "[Service]", "Type=oneshot",
                      "ExecStart=/bin/sh -c 'test -e /proc/sys/fs/binfmt_misc/WSLInterop && echo -1 > /proc/sys/fs/binfmt_misc/WSLInterop || true'",
                      "[Install]", "WantedBy=sysinit.target"]


class U16fUnit(_Lauf):
    """k1: Teil 1 legt die Unit an und verknüpft sie wie `systemctl enable` (Verweis in sysinit.target.wants, Antwort 2 des Architekten); ein zweiter
    Lauf meldet „schon da“ und ändert nichts. Pfade über die Variablen des Skripts im Temp."""

    def setUp(self):
        super().setUp()
        self.system = self.tmp / "system"
        self.system.mkdir()
        self.unit = self.system / INTEROP_NAME
        self.verweis = self.system / "sysinit.target.wants" / INTEROP_NAME

    def lauf(self, rumpf=INTEROP_EINMAL * 2):
        return self.sh(mit_funktionen(INTEROP_FUNKTIONEN, rumpf), INTEROP_UNIT=str(self.unit), INTEROP_VERWEIS=str(self.verweis), TMPDIR=str(self.tmp))

    def stand(self):
        return (self.unit.stat().st_ino, self.unit.stat().st_mtime_ns, os.lstat(self.verweis).st_ino, os.readlink(self.verweis))

    def test_s1_unit_und_verweis_zweimal(self):
        lauf = self.lauf()
        self.assertEqual((lauf.returncode, lauf.stdout), (0, "[B5] interop: eingerichtet\n[B5] interop: schon da\n"), lauf.stderr)
        self.assertEqual(self.unit.read_text(encoding="utf-8"), heredoc("INTEROP"))
        self.assertFalse(self.unit.is_symlink())
        self.assertEqual(self.unit.stat().st_mode & 0o777, 0o644)
        self.assertTrue(self.verweis.is_symlink())
        self.assertEqual(os.readlink(self.verweis), "../" + INTEROP_NAME, "genau der Verweis, den systemctl enable anlegt")
        self.assertEqual(self.verweis.resolve(), self.unit.resolve())

    def test_s1_zweiter_lauf_aendert_nichts(self):
        self.assertEqual(self.lauf(INTEROP_EINMAL).returncode, 0)
        os.utime(self.unit, ns=(10**18, 10**18))
        vorher = self.stand()
        lauf = self.lauf(INTEROP_EINMAL)
        self.assertEqual((lauf.returncode, lauf.stdout), (0, "[B5] interop: schon da\n"), lauf.stderr)
        self.assertEqual(self.stand(), vorher, "weder Unit noch Verweis neu geschrieben")

    def test_s1_gleicher_inhalt_ohne_verweis_nur_verweis_neu(self):
        self.unit.write_text(heredoc("INTEROP"), encoding="utf-8")
        os.utime(self.unit, ns=(10**18, 10**18))
        vorher = (self.unit.stat().st_ino, self.unit.stat().st_mtime_ns)
        lauf = self.lauf()
        self.assertEqual((lauf.returncode, lauf.stdout), (0, "[B5] interop: eingerichtet\n[B5] interop: schon da\n"), lauf.stderr)
        self.assertEqual((self.unit.stat().st_ino, self.unit.stat().st_mtime_ns), vorher, "bei gleichem Inhalt keine Änderung an der Unit")
        self.assertEqual(os.readlink(self.verweis), "../" + INTEROP_NAME)

    def test_s1_anderer_inhalt_und_falscher_verweis_werden_ersetzt(self):
        self.unit.write_text("[Service]\nExecStart=/bin/true\n", encoding="utf-8")
        self.verweis.parent.mkdir()
        self.verweis.symlink_to("/dev/null")
        lauf = self.lauf()
        self.assertEqual((lauf.returncode, lauf.stdout), (0, "[B5] interop: eingerichtet\n[B5] interop: schon da\n"), lauf.stderr)
        self.assertEqual(self.unit.read_text(encoding="utf-8"), heredoc("INTEROP"))
        self.assertEqual(os.readlink(self.verweis), "../" + INTEROP_NAME)

    def test_s1_waechter_unit_gleich_und_verweis_genau_darauf(self):
        rumpf = "if interop_da; then echo gruen; else echo rot; fi\n"
        andere = self.tmp / "andere.service"
        andere.write_text(heredoc("INTEROP"), encoding="utf-8")

        def fall(unit, ziel):
            for pfad in (self.unit, self.verweis):
                if pfad.is_symlink() or pfad.exists():
                    pfad.unlink()
            if unit == "datei":
                self.unit.write_text(heredoc("INTEROP"), encoding="utf-8")
            elif unit == "anders":
                self.unit.write_text(heredoc("INTEROP") + "# mehr\n", encoding="utf-8")
            elif unit == "verknuepfung":
                self.unit.symlink_to(andere)
            if ziel is not None:
                self.verweis.parent.mkdir(exist_ok=True)
                self.verweis.symlink_to(ziel)
            return self.lauf(rumpf)

        faelle = [(None, None, "rot"), ("datei", None, "rot"), ("datei", "../" + INTEROP_NAME, "gruen"), ("datei", str(self.unit), "rot"),
                  ("datei", "/dev/null", "rot"), ("anders", "../" + INTEROP_NAME, "rot"), ("verknuepfung", "../" + INTEROP_NAME, "rot"),
                  (None, "../" + INTEROP_NAME, "rot")]
        for unit, ziel, erwartet in faelle:
            with self.subTest(unit=unit, ziel=ziel):
                lauf = fall(unit, ziel)
                self.assertEqual((lauf.returncode, lauf.stdout), (0, erwartet + "\n"), lauf.stderr)

    def test_s1_negativ_verweis_ist_keine_verknuepfung(self):
        self.verweis.parent.mkdir()
        self.verweis.write_text("fremd\n", encoding="utf-8")
        lauf = self.lauf(INTEROP_EINMAL + "echo weiter\n")
        self.verweigert(lauf, "interop_verweis_belegt")
        self.assertEqual(self.verweis.read_text(encoding="utf-8"), "fremd\n")
        self.assertFalse(self.unit.exists(), "vor der Weigerung nichts geschrieben")

    def test_s1_negativ_unit_ist_verknuepfung(self):
        self.unit.symlink_to("/dev/null")
        lauf = self.lauf(INTEROP_EINMAL + "echo weiter\n")
        self.verweigert(lauf, "interop_unit_verknuepfung")
        self.assertEqual(os.readlink(self.unit), "/dev/null", "eine maskierte Unit bleibt maskiert")
        self.assertFalse(self.verweis.is_symlink() or self.verweis.exists())

    def test_s1_unit_wie_gemessen_mit_umkehrweg(self):
        unit = heredoc("INTEROP")
        zeilen = [z.strip() for z in unit.splitlines() if z.strip()]
        self.assertEqual([z for z in zeilen if not z.startswith("#")], INTEROP_DIREKTIVEN)
        kopf = "\n".join(z for z in zeilen if z.startswith("#"))
        self.assertTrue(unit.startswith("# coaseAI (U16f)"), "Kopfkommentar zuerst")
        self.assertIn("Umkehr", kopf)
        self.assertIn("rm /etc/systemd/system/sysinit.target.wants/coaseai-kein-interop.service /etc/systemd/system/coaseai-kein-interop.service", kopf)
        self.assertIn("wsl --terminate coase-firma", kopf)
        self.assertEqual(wert("INTEROP_UNIT"), "/etc/systemd/system/" + INTEROP_NAME)
        self.assertEqual(wert("INTEROP_VERWEIS"), "/etc/systemd/system/sysinit.target.wants/" + INTEROP_NAME)
        self.assertEqual(wert("INTEROP_EINTRAG"), "/proc/sys/fs/binfmt_misc/WSLInterop")

    def test_s1_teil1_ohne_systemctl_und_daemon_reload_mit_hinweis(self):
        teil1 = funktion("teil1")
        self.assertIn(("B5", "interop_da", "interop_tun"), schritte(teil1))
        self.assertLess(teil1.index("wsl_conf_da wsl_conf_tun"), teil1.index("interop_da interop_tun"))
        self.assertLess(teil1.index("interop_da interop_tun"), teil1.index('echo "Teil 1 fertig.'))
        self.assertRegex(teil1, r'echo ".*coaseai-kein-interop.*wsl --terminate coase-firma')
        self.assertNotIn("daemon-reload", ohne_kommentare())
        self.assertNotIn("systemctl", befehle(), "enable nur über den Verweis")
        self.assertIn('ln -sfn "../${INTEROP_UNIT##*/}" "$INTEROP_VERWEIS"', funktion("interop_tun"))
        kopf = "\n".join(text().splitlines()[:30])
        self.assertIn("U16f", kopf)
        self.assertIn("einzige Ausnahme", kopf)
        self.assertIn("coaseai-kein-interop", kopf)


class U16fTeil2(_Lauf):
    """k2: Ist der binfmt-Eintrag WSLInterop registriert, verweigert Teil 2 vor jeder Wirkung (`REFUSED wsl_interop_aktiv`, Exit 2, mit Hinweis auf
    `wsl --terminate`); fehlt er, geht Teil 2 grün weiter. Der Pfad kommt über `INTEROP_EINTRAG` aus dem Temp (`U16dTeil2.teil2_lauf`)."""

    def eintrag(self):
        pfad = self.tmp / "binfmt_misc" / "WSLInterop"
        pfad.parent.mkdir()
        pfad.write_text("enabled\ninterpreter /init\nflags: F\noffset 0\nmagic 4d5a\n", encoding="utf-8")
        return pfad

    def firma(self):
        firma = U16dTeil2.rote_oder_gruene_firma(self)
        (firma / "laufzeit" / "STOP").write_text("", encoding="utf-8")
        return firma

    def test_s2_eintrag_registriert_refused(self):
        firma = self.firma()
        self.eintrag()
        lauf = U16dTeil2.teil2_lauf(self, firma, ROT="0")
        self.verweigert(lauf, "wsl_interop_aktiv")
        self.assertIn("wsl --terminate coase-firma", lauf.stderr, "Hinweis: wirksam erst nach wsl --terminate")
        self.assertIn("coaseai-kein-interop", lauf.stderr)
        self.assertFalse((firma / "aufrufe").exists(), "kein ./firma pruefen")

    def test_s2_negativ_vor_jeder_wirkung(self):
        self.eintrag()
        ziel = self.tmp / "ziel"
        lauf = U16dTeil2.teil2_lauf(self, ziel, 'geruest_holen() { echo geholt >"$D/geholt"; }\n', ROT="0")
        self.verweigert(lauf, "wsl_interop_aktiv")
        self.assertFalse(ziel.exists())
        self.assertFalse((self.tmp / "geholt").exists(), "kein Gerüst geholt")
        teil2 = funktion("teil2")
        stelle = teil2.index('[ -e "$INTEROP_EINTRAG" ]')
        self.assertLess(teil2.index("teil1_fehlt"), stelle)
        self.assertLess(stelle, teil2.index("if firma_da; then"))

    def test_s2_gegenprobe_eintrag_fehlt_gruen(self):
        firma = self.firma()
        lauf = U16dTeil2.teil2_lauf(self, firma, ROT="0")
        self.assertEqual(lauf.returncode, 0, lauf.stderr)
        self.assertTrue(lauf.stdout.startswith("[C0] WSLInterop (Linux → Windows): abgemeldet\n[C1] "), lauf.stdout)
        self.assertIn("[C4] ./firma pruefen: grün\n", lauf.stdout)
        self.assertNotIn("REFUSED", lauf.stderr)


# --- U16g: Teil 2 reicht das Umzugsarchiv an spawn.py durch (--umzug-archiv) -----------------------------------------------------------------------

# Attrappe für spawn.py (als $PYTHON): schreibt jedes Argument als eigene Zeile nach $SPAWNLOG und legt am Ziel ($2) eine Firma an, deren `./firma stop`
# STOP setzt und deren `./firma pruefen` grün ist.
SPAWN_ATTRAPPE = r'''#!/bin/sh
for a in "$@"; do printf '%s\n' "$a" >>"$SPAWNLOG"; done
mkdir -p "$2/laufzeit" "$2/geruest/.git"
printf '#!/bin/sh\ncase "$1" in stop) : >laufzeit/STOP ;; esac\nexit 0\n' >"$2/firma"
chmod 755 "$2/firma"
'''


class U16gUmzugArchiv(_Lauf):
    """k1 und k2: Mit `--umzug-archiv <Datei>` steht genau dieses Argument im Aufruf von spawn.py, ohne die Option ist der Aufruf unverändert; fehlt die Datei
    oder ist sie unlesbar, verweigert Teil 2 mit eigenem Grund vor jedem Schreiben (Exit 2). spawn.py ist eine Attrappe (`SPAWN_ATTRAPPE`), Pfade im Temp."""

    def setUp(self):
        super().setUp()
        self.archiv = self.tmp / "archiv.tar.gz"
        self.archiv.write_bytes(b"x")
        self.umzug = self.tmp / "umzug-1.tar.gz"
        self.umzug.write_bytes(b"u")
        self.ziel = self.tmp / "ziel"
        self.log = self.tmp / "spawn.log"
        self.python = ausfuehrbar(self.tmp / "spawn-python", SPAWN_ATTRAPPE)

    def lauf(self, *mehr):
        """teil2 aus dem Skript mit Attrappe für spawn.py und ein leeres Gerüst aus `geruest_holen`; `mehr` sind weitere Argumente von teil2."""
        rest = "".join(" " + shlex.quote(str(a)) for a in mehr)
        rumpf = (f'FIRMENBENUTZER=coase-firma\nPYTHON="{self.python}"\nRAD="$D/rad"\nINTEROP_EINTRAG="$D/binfmt_misc/WSLInterop"\n'
                 'geruest_holen() { mkdir -p "$QUELLE/geruest/bootstrap"; }\n'
                 f'teil2 --archiv "{self.archiv}" --ziel "{self.ziel}" --git-name "Vorname Nachname" --git-email a@example.invalid{rest}\n')
        return self.sh(mit_funktionen(TEIL2_FUNKTIONEN, rumpf), PATH=f"{self.bin}:/usr/bin:/bin", FALSCH_UID="1000", FALSCH_NAME="coase-firma",
                       TMPDIR=str(self.tmp), SPAWNLOG=str(self.log))

    def aufruf(self):
        """Die Argumente von spawn.py ohne den Pfad des Skripts (der liegt in einem Temp-Ordner von teil2)."""
        zeilen = self.log.read_text(encoding="utf-8").splitlines()
        self.assertTrue(zeilen[0].endswith("/geruest/bootstrap/spawn.py"), zeilen[0])
        return zeilen[1:]

    def ohne(self):
        return [str(self.ziel), "--aus-sicherung", str(self.archiv), "--git-name", "Vorname Nachname", "--git-email", "a@example.invalid"]

    def gruen(self, lauf):
        self.assertEqual(lauf.returncode, 0, (lauf.stdout, lauf.stderr))
        self.assertIn("[C2] Firma unter " + str(self.ziel) + ": eingerichtet\n", lauf.stdout)
        self.assertIn("[C4] ./firma pruefen: grün\n", lauf.stdout)
        self.assertTrue((self.ziel / "laufzeit" / "STOP").exists(), "auch mit Umzugsarchiv unter STOP (C5)")

    def test_s1_mit_option_genau_dieses_argument_im_spawn_aufruf(self):
        lauf = self.lauf("--umzug-archiv", self.umzug)
        self.gruen(lauf)
        aufruf = self.aufruf()
        self.assertEqual(aufruf, [str(self.ziel), "--aus-sicherung", str(self.archiv), "--umzug-archiv", str(self.umzug),
                                  "--git-name", "Vorname Nachname", "--git-email", "a@example.invalid"])
        self.assertEqual(aufruf.count("--umzug-archiv"), 1)
        self.assertEqual(aufruf[aufruf.index("--umzug-archiv") + 1], str(self.umzug), "genau die angegebene Datei")

    def test_s1_ohne_option_unveraendert_und_differenz_genau_das_argument(self):
        lauf = self.lauf()
        self.gruen(lauf)
        ohne = self.aufruf()
        self.assertEqual(ohne, self.ohne(), "ohne --umzug-archiv der Aufruf wie bis U16f")
        self.assertNotIn("--umzug-archiv", ohne)
        # Gegenprobe in einem frischen Ziel: der Aufruf mit Option ist derselbe plus genau das Paar --umzug-archiv <Datei>.
        shutil.rmtree(self.ziel)
        self.log.unlink()
        self.gruen(self.lauf("--umzug-archiv", self.umzug))
        mit = self.aufruf()
        stelle = mit.index("--umzug-archiv")
        self.assertEqual(mit[:stelle] + mit[stelle + 2:], ohne)
        self.assertEqual(mit[stelle:stelle + 2], ["--umzug-archiv", str(self.umzug)])

    def test_s1_reihenfolge_der_optionen_beliebig(self):
        lauf = self.lauf("--umzug-archiv", self.umzug, "--git-name", "Vorname Nachname")
        self.gruen(lauf)
        self.assertEqual(self.aufruf()[3:5], ["--umzug-archiv", str(self.umzug)])

    def test_s2_negativ_umzug_archiv_fehlt_nichts_geschrieben(self):
        vorher = sorted(p.name for p in self.tmp.iterdir())
        for wert_ in (self.tmp / "fehlt.tar.gz", self.tmp, ""):
            with self.subTest(wert=wert_):
                lauf = self.lauf("--umzug-archiv", wert_)
                self.verweigert(lauf, "umzug_archiv_fehlt")
                self.assertIn("--umzug-archiv", lauf.stderr)
                self.assertFalse(self.log.exists(), "spawn.py nicht aufgerufen")
                self.assertFalse(self.ziel.exists(), "kein Ziel angelegt")
                self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), vorher, "kein Temp-Ordner, nichts geschrieben")
        # Auch über das ganze Skript (falsches `id`): die Weigerung kommt vor der Prüfung des Benutzers.
        lauf = self.skript("teil2", "--archiv", str(self.archiv), "--ziel", str(self.ziel), "--git-name", "Vorname Nachname",
                           "--git-email", "a@example.invalid", "--umzug-archiv", str(self.tmp / "fehlt.tar.gz"))
        self.verweigert(lauf, "umzug_archiv_fehlt")
        self.assertFalse(self.ziel.exists())

    def test_s2_negativ_umzug_archiv_unlesbar(self):
        if os.geteuid() == 0:  # root liest jede Datei; dann prüft dieser Test nur den Weg ohne Wirkung (kein Übersprung, wie U16eZiel)
            lauf = self.lauf("--umzug-archiv", self.umzug)
            self.gruen(lauf)
            return
        self.umzug.chmod(0)
        self.addCleanup(self.umzug.chmod, 0o644)
        lauf = self.lauf("--umzug-archiv", self.umzug)
        self.verweigert(lauf, "umzug_archiv_unlesbar")
        self.assertFalse(self.log.exists(), "spawn.py nicht aufgerufen")
        self.assertFalse(self.ziel.exists(), "kein Ziel angelegt")

    def test_s2_negativ_umzug_archiv_ohne_wert(self):
        lauf = self.lauf("--umzug-archiv")
        self.verweigert(lauf, "argument_ohne_wert")
        self.assertEqual(lauf.stderr.splitlines()[1], "--umzug-archiv")
        self.assertFalse(self.log.exists())
        self.assertFalse(self.ziel.exists())

    def test_s2_pruefung_vor_jedem_schreiben(self):
        teil2 = funktion("teil2")
        stelle = teil2.index("verweigern umzug_archiv_fehlt")
        self.assertLess(teil2.index("verweigern archiv_fehlt"), stelle)
        self.assertLess(teil2.index("verweigern umzug_archiv_unlesbar"), teil2.index('[ -e "$INTEROP_EINTRAG" ]'))
        for spaeter in ('melden C0 ', "if firma_da; then", "QUELLE=$(mktemp -d)", "geruest_holen\n", '"$QUELLE/geruest/bootstrap/spawn.py"'):
            self.assertLess(stelle, teil2.index(spaeter), spaeter)

    def test_s2_nutzung_nennt_die_option(self):
        lauf = self.skript()
        self.verweigert(lauf, "aufruf_unbekannt")
        self.assertIn("--umzug-archiv <Umzugsarchiv>", lauf.stderr)
        teil2_zeile = [z for z in lauf.stderr.splitlines() if "einrichten.sh teil2" in z]
        self.assertEqual(len(teil2_zeile), 1, lauf.stderr)
        self.assertIn("[--umzug-archiv <Umzugsarchiv>]", teil2_zeile[0], "optional")


def abschnitt_7():
    zeilen = (REPO / "bootstrap" / "vorlagen" / "linux" / "README.md").read_text(encoding="utf-8").splitlines()
    start = zeilen.index("## 7. Umzug vom Mac auf Main (U17)")
    ende = next((i for i in range(start + 1, len(zeilen)) if zeilen[i].startswith("## ")), len(zeilen))
    return zeilen[start:ende]


def schritt_7(nummer):
    """Der Text von Schritt `nummer` in Abschnitt 7 (die Zeile `<n>. …` samt eingerückter Folgezeilen)."""
    zeilen = abschnitt_7()
    start = next(i for i, z in enumerate(zeilen) if z.startswith(f"{nummer}. "))
    ende = next((i for i in range(start + 1, len(zeilen)) if not zeilen[i].startswith(" ")), len(zeilen))
    return "\n".join(zeilen[start:ende])


class U16gDoku(unittest.TestCase):
    """Festlegung 3 und k3: Abschnitt 7 der Linux-Anleitung nennt `./firma sicherung umzug` und `--umzug-archiv`; CHANGELOG und OFFEN."""

    def test_s3_schritt_6_sicherung_umzug_beide_dateien(self):
        sechs = schritt_7(6)
        self.assertIn("`./firma sicherung umzug --mensch gruender`", sechs)
        self.assertNotIn("`./firma sichern`.", sechs, "nicht mehr nur die normale Sicherung")
        for wort in ("Safe State", "sicherung/umzug/", "zwei Dateien"):
            self.assertIn(wort, sechs, wort)

    def test_s3_schritt_8_beide_dateien_kopieren(self):
        acht = schritt_7(8)
        self.assertIn("Beide Dateien aus Schritt 6", acht)
        self.assertIn("Umzugsarchiv", acht)
        self.assertIn("sudo umount <Übergabeordner>", acht)

    def test_s3_schritt_10_mit_umzug_archiv(self):
        zehn = schritt_7(10)
        self.assertIn("umzug/einrichten.sh teil2", zehn)
        self.assertIn("--archiv <Archiv> --umzug-archiv <Umzugsarchiv>", zehn)
        self.assertIn("--aus-sicherung <Archiv> --umzug-archiv <Umzugsarchiv>", zehn)
        self.assertIn("unter STOP", zehn, "über Teil 2 steht die Firma danach unter STOP (C5)")


# --- U16h: Befunde der blinden Prüfung von U16g ---------------------------------------------------------------------------------------------------

def baum(ordner):
    """{relativer Pfad: Bytes oder None für Ordner} unter `ordner`, für „nichts geschrieben“."""
    stand = {}
    for wurzel, ordner_, dateien in os.walk(ordner):
        for name in ordner_:
            stand[os.path.relpath(os.path.join(wurzel, name), ordner)] = None
        for name in dateien:
            pfad = os.path.join(wurzel, name)
            stand[os.path.relpath(pfad, ordner)] = Path(pfad).read_bytes()
    return stand


class U16hFirmaVorhanden(_Lauf):
    """k1 (Festlegung 1): Steht am Ziel schon eine Firma und ist `--umzug-archiv` gesetzt, verweigert Teil 2 `umzug_archiv_firma_vorhanden` (Exit 2) mit
    Hinweis, vor jeder Zeile eines Schritts, ohne spawn.py, ohne `./firma`, nichts geschrieben. Bis U16g: C1 und C2 „schon da“, C4 grün, Exit 0.
    Lauf und Attrappe wie `U16gUmzugArchiv` (`U16gUmzugArchiv.lauf`, `SPAWN_ATTRAPPE`)."""

    def setUp(self):
        super().setUp()
        self.archiv = self.tmp / "archiv.tar.gz"
        self.archiv.write_bytes(b"x")
        self.umzug = self.tmp / "umzug-1.tar.gz"
        self.umzug.write_bytes(b"u")
        self.ziel = self.tmp / "ziel"
        self.log = self.tmp / "spawn.log"
        self.python = ausfuehrbar(self.tmp / "spawn-python", SPAWN_ATTRAPPE)

    def lauf(self, *mehr):
        return U16gUmzugArchiv.lauf(self, *mehr)

    def erster_lauf_ohne_umzugsarchiv(self):
        """Szenario des Befunds, Schritt 1: Umzugsarchiv vergessen, die Firma steht (grün, unter STOP)."""
        lauf = self.lauf()
        U16gUmzugArchiv.gruen(self, lauf)
        self.assertNotIn("--umzug-archiv", U16gUmzugArchiv.aufruf(self))
        # `./firma pruefen` und `./firma stop` sollen beim zweiten Lauf sichtbar werden, falls sie laufen.
        ausfuehrbar(self.ziel / "firma", '#!/bin/sh\necho "$1" >>aufrufe\ncase "$1" in stop) : >laufzeit/STOP ;; esac\nexit 0\n')
        return baum(self.tmp)

    def test_s1_negativ_firma_vorhanden_mit_umzug_archiv_refused(self):
        vorher = self.erster_lauf_ohne_umzugsarchiv()
        lauf = self.lauf("--umzug-archiv", self.umzug)
        self.verweigert(lauf, "umzug_archiv_firma_vorhanden")
        self.assertNotIn("[C1]", lauf.stdout)
        self.assertNotIn("[C4]", lauf.stdout)
        self.assertNotIn("FEHLER", lauf.stderr)
        self.assertEqual(baum(self.tmp), vorher, "nichts geschrieben: kein spawn.py, kein ./firma, kein Temp-Ordner")
        self.assertFalse((self.ziel / "aufrufe").exists(), "weder ./firma stop noch ./firma pruefen")
        # Gegenprobe am selben Ziel: ohne die Option bleibt eine vorhandene Firma „schon da“ und grün, spawn.py läuft nicht.
        self.log.unlink()
        lauf = self.lauf()
        self.assertEqual(lauf.returncode, 0, (lauf.stdout, lauf.stderr))
        self.assertIn("[C1] Gerüst aus dem Bündel im Archiv: schon da\n[C2] Firma unter " + str(self.ziel) + ": schon da\n", lauf.stdout)
        self.assertIn("[C4] ./firma pruefen: grün\n", lauf.stdout)
        self.assertFalse(self.log.exists(), "eine vorhandene Firma ruft spawn.py nicht")

    def test_s1_negativ_hinweis_ziel_leeren_oder_frische_distribution(self):
        self.erster_lauf_ohne_umzugsarchiv()
        lauf = self.lauf("--umzug-archiv", self.umzug)
        self.verweigert(lauf, "umzug_archiv_firma_vorhanden")
        hinweis = "\n".join(lauf.stderr.splitlines()[1:])
        for wort in (str(self.ziel), "--umzug-archiv", "Ziel leeren", "frische Distribution"):
            self.assertIn(wort, hinweis, wort)

    def test_s1_weigerung_nach_interop_und_vor_c0(self):
        teil2 = funktion("teil2")
        stelle = teil2.index("verweigern umzug_archiv_firma_vorhanden")
        self.assertIn('if [ -n "$UMZUG" ] && firma_da; then', teil2)
        self.assertLess(teil2.index('[ -e "$INTEROP_EINTRAG" ]'), stelle)
        for spaeter in ('melden C0 ', "if firma_da; then", "QUELLE=$(mktemp -d)", '"$QUELLE/geruest/bootstrap/spawn.py"', "schritt C5 "):
            self.assertLess(stelle, teil2.index(spaeter), spaeter)


# Attrappen für teil1: jeder Wächter grün, keine Wirkung; so läuft teil1 bis zu den Schritten für Gruender.
TEIL1_GRUEN = ("".join(f"{name}() {{ :; }}\n" for name in ("pakete_da", "python_da", "pyyaml_da", "benutzer_da", "apparmor_da", "apparmor_aktiv",
                                                           "claude_da", "wsl_conf_da", "interop_da", "python_quelle", "ohne_sudo_pruefen")))


class U16hTeil1Hinweis(_Lauf):
    """k2 (Festlegung 2): Der Abschlusshinweis von Teil 1 nennt den Aufruf von Teil 2 mit `--umzug-archiv`. Teil 1 läuft mit grünen Attrappen der
    Wächter und falschem `id` (uid 0) bis zu den Schritten für Gruender."""

    def hinweis(self):
        rumpf = (f'BAU_MERKER="$D/bau-pakete"\nRAD="$D/rad"\nPYTHON_PREFIX="$D/prefix"\nPYTHON="$D/prefix/bin/python3"\nPYYAML=PyYAML==6.0.3\n'
                 f'WSL_CONF="$D/wsl.conf"\n{TEIL1_GRUEN}'
                 f'teil1 --python-version 3.14.2 --python-sha256 {SHA} --pyyaml-sha256 {SHA}\n')
        lauf = self.sh(mit_funktionen(("verweigern", "melden", "schritt", "ende", "ist_sha256", "teil1"), rumpf),
                       PATH=f"{self.bin}:/usr/bin:/bin", FALSCH_UID="0", FALSCH_NAME="root", FIRMENBENUTZER="coase-firma")
        self.assertEqual(lauf.returncode, 0, (lauf.stdout, lauf.stderr))
        zeilen = lauf.stdout.splitlines()
        return zeilen[zeilen.index("Teil 1 fertig. Schritte für Gruender:") + 1:]

    def test_s2_schritt_3_nennt_teil2_mit_umzug_archiv(self):
        schritt3 = [z for z in self.hinweis() if z.lstrip().startswith("3. ")]
        self.assertEqual(len(schritt3), 1, self.hinweis())
        self.assertIn("Als coase-firma Teil 2: sh einrichten.sh teil2 --archiv <Archiv> --umzug-archiv <Umzugsarchiv> --ziel <Firmenordner> "
                      '--git-name "<Name>" --git-email "<Adresse>"', schritt3[0])

    def test_s2_hinweis_nennt_beide_dateien_und_was_sonst_fehlt(self):
        rest = "\n".join(self.hinweis())
        rest = rest[rest.index("  3. "):]
        for wort in ("./firma sicherung umzug", "laufzeit/detail/", "laufzeit/laeufe/"):
            self.assertIn(wort, rest, wort)

    def test_s2_hinweis_passt_zur_nutzung(self):
        nutzung = self.skript()
        self.verweigert(nutzung, "aufruf_unbekannt")
        optionen = set(re.findall(r"--[a-z-]+", next(z for z in nutzung.stderr.splitlines() if "einrichten.sh teil2" in z)))
        schritt3 = next(z for z in self.hinweis() if z.lstrip().startswith("3. "))
        self.assertEqual(set(re.findall(r"--[a-z-]+", schritt3)), optionen, "der Hinweis nennt genau die Optionen von Teil 2")


class U16hDoku(unittest.TestCase):
    """k3 (Festlegung 3): CHANGELOG-Eintrag von U16h, per Suche gefunden; der CHANGELOG-Test von U16g nagelt Zeile 1 nicht mehr fest."""

    def test_s3_abschnitt_7_schritt_10_nennt_die_weigerung(self):
        zehn = schritt_7(10)
        self.assertIn("umzug_archiv_firma_vorhanden", zehn)
        self.assertIn("leer", zehn)


if __name__ == "__main__":
    unittest.main()
