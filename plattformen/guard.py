"""Guard: PreToolUse-Hook, scheitert geschlossen. Liest JSON von stdin. Die Identität kommt aus der Umgebung, die Teil-Identität eines Subagenten aus stdin
(`agent_type`, `agent_id`; 0.14.0, K3): Die Umgebung nennt den Auftraggeber, stdin den Teil. Je Aufruf entsteht ein Detailsatz (`detail.py`).

Exit 0: erlaubt (mit JSON auf stdout: Rückfrage). Exit 2: gesperrt, Grund auf stderr, Eintrag REFUSED in der Nachweiskette.
Bash wird zerlegt wie von der Shell: Verkettung, Unterbefehle, Quotes, Backslashes, Heredocs. Was sich nicht bestimmen lässt, gilt als verboten.
Grenze: Der Guard sieht die Befehlszeile, nicht den Inhalt eines aufgerufenen Skripts. Das fangen die Bash-Muster der Profile ab.
U8 (Umzug WSL): Unter linux/wsl (`kern.betriebsart`) sperrt der Guard zusätzlich Windows-Programme (`cmd`, `wsl`, jede Endung `.exe`) und prüft die Linux-Wrapper
wie `nohup`. Grenze: Die `.exe`-Regel prüft den Namen. Die Interop erkennt Windows-Programme nach Annahme am Inhalt (binfmt_misc). Eine umbenannte PE-Datei ohne
Endung hält deshalb nur `[interop] enabled=false` auf (U1).
U7ba (Umzug WSL): Read, NotebookRead, Grep, Glob und LS lesen `~/.claude` auf keiner Plattform (Entscheidung Gruender 10.12.); `.claude/` der Firma bleibt lesbar; Bash regelt die Sandbox (`denyRead`, U7a).
U15c (Umzug WSL): `sicherung/umzug/` (Umzugsarchive) ist für jeden Agenten verdeckt (`UMZUG`, Regel `umzug_verdeckt`), wie `laufzeit/detail/`.
S-1616: ganz `sicherung/` ist für jeden Agenten verdeckt (`SICHERUNG`, Regel `sicherung_verdeckt`).
U17f: SendMessage und ListAgents nur in der Stab-Sitzung des Gründers hinter dem Schalter `stab_nachrichten`, jede SendMessage mit Nachweis (`Pruefung.nachricht`).
U17h: Der Schalter ist ein k9-Schalter (`backlog.schalter_an`); die Sitzung prüft der Guard als erste Prüfung (`Pruefung.stab_sitzung_pruefen`), und die
Nachweiszeile `guard.nachricht` entsteht erst nach dem Detailsatz.
U17m: Bash mit `dangerouslyDisableSandbox` sperrt der Guard jedem Agenten (`ohne_sandbox`), auch in der Stab-Sitzung mit Bash ohne Rückfrage.
U17u: In der vollen Stab-Sitzung (`Pruefung.voll_werkzeug`) sind nur reine Werkzeug-Verbote frei; Geheimnisse, Schreibschutz, Interpreter-Code, Umgebung und
Tore prüft der Guard dort wie sonst, dazu den Inhalt gestarteter Skripte (`Pruefung._skript`).
U17v: Grep, Glob und LS verweigern jeden Suchort, der einen Geheimpfad enthält oder selbst einer ist (`Pruefung._suchort`), mit und ohne Schalter. Die
Skriptprüfung der vollen Sitzung bleibt eine Hürde nach bestem Bemühen; die tragende Schranke gegen push, gh und ssh ist die Sandbox ohne Anmeldedaten.
Der Hook-Befehl in internes Dokument muss auf `|| exit 2` enden: Ein fehlender Interpreter gäbe sonst Exit 127, und den wertet Claude Code nicht als Sperre.
"""
import contextvars
import fnmatch
import hashlib
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    import detail
    import handlung_weg
    import kern
    import profile
except Exception:  # Scheitert geschlossen: main() sperrt dann alles.
    kern = None

DYN = "\x00"  # Teil eines Wortes, den erst die Shell bestimmt
VAR_AUF, VAR_ZU = "\x01", "\x02"
MAX_LAENGE = 100_000
MAX_TIEFE = 16
# S-894 (P0-4): erlaubte Zeile mit Firma-Aufruf: einfache Wörter, einfache Quotes ohne Inhalt außer Text, doppelte Quotes ohne $ ` \ ! (nichts davon ist ein Trenner)
_FIRMA_WORT = r"(?:[A-Za-z0-9_.:=/@,+%-]|\$COASE_HOME(?![A-Za-z0-9_])|\$\{COASE_HOME\}|'[^'\n]*'|\"[^\"\n$`\\!]*\")+"
FIRMA_ZEILE = re.compile(rf"[ \t]*{_FIRMA_WORT}(?:[ \t]+{_FIRMA_WORT})*[ \t]*\n?")
_ARBEITSBAUM_WORT = r"""(?:[\w.:=/@,+%*?\[\]-]|'[^'\n]*'|"[^"\n$`\\!]*")+"""
ARBEITSBAUM_ZEILE = re.compile(rf"[ \t]*(?:rm|cp)(?:[ \t]+{_ARBEITSBAUM_WORT})*[ \t]*\n?")  # S-1060 (k3): geschlossene Form, genau ein einfacher Befehl
MAX_WOERTER = 4096
MAX_SCHRITTE = 20_000

VERBOTEN = {
    "gh", "curl", "wget", "ssh", "scp", "sftp", "nc", "ncat", "netcat", "socat", "telnet", "ftp", "aws", "sudo", "su", "doas",
    "git-push", "git-send-email", "git-receive-pack", "powershell", "pwsh",
}
UNBESTIMMBAR = {"source", ".", "alias", "trap", "bind", "enable", "hash"}
WERKZEUG_GESPERRT = {"WebFetch", "WebSearch", "PowerShell"}
SUBAGENT_WERKZEUGE = {"Agent", "Task"}
WERKZEUG_LESEN = {"Read", "NotebookRead", "Grep", "Glob", "LS"}
WERKZEUG_SCHREIBEN = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
PFAD_FELDER = ("file_path", "notebook_path", "path")

WRAPPER = {
    "env", "command", "builtin", "exec", "nohup", "nice", "ionice", "timeout", "gtimeout", "stdbuf", "setsid", "caffeinate", "xargs", "parallel", "watch", "flock",
    "chronic", "busybox", "toybox", "script", "unbuffer", "time", "rlwrap",
}
# U8 (Umzug WSL), Frage 9: nur unter linux/wsl. Windows-Programme über die Interop; `cmd.exe` und `wsl.exe` behalten über `_name` diese Regel.
VERBOTEN_LINUX = {"cmd", "wsl"}
# U8 (Umzug WSL), Frage 9: nur unter linux/wsl. Geprüft wie `nohup`; sie setzen immer `ordner_gewechselt` und sperren Umgebungswege im Teilwort (`_wrapper`).
WRAPPER_LINUX = {"systemd-run", "systemd-inhibit", "unshare", "nsenter", "setpriv", "bwrap"}
# U8 (Umzug WSL), Frage 9: nur unter linux/wsl. Option, die die Umgebung leert, → kürzester Anfang, ab dem die Sperre greift (getopt_long nimmt Anfänge an, Annahme).
UMGEBUNG_LEEREN_LINUX = {"--clearenv": "--cl", "--reset-env": "--res"}
SHELLS = {"bash", "sh", "zsh", "dash", "ksh", "fish", "csh", "tcsh", "ash"}
INTERPRETER = re.compile(r"(python[\d.]*|pypy[\d.]*|perl|ruby|node|nodejs|php|lua|deno|bun|osascript|tclsh|rscript)")
INLINE_OPTION = re.compile(r"-[a-zA-Z]*[cer]|--(eval|print|command)(=.*)?")
MODUL_OPTION = re.compile(r"-[bBdEhiIOPqsSuvVx]*m(.*)")  # Prüfung zu 048: `-m cli`, `-mcli`, `-Imcli`; vor dem m nur Schalter ohne Wert
PYTHON_OPTION_MIT_WERT = re.compile(r"-[bBdEhiIOPqsSuvVx]*[WX]")  # Prüfung zu 048: `-W ignore`, `-X dev`; der Wert ist kein Skript
AGENT_VARIABLEN = {"CLAUDECODE"}  # Prüfung zu 048: Daran und an COASE_* erkennt `kern.mensch_pruefen` einen Agenten.
UMGEBUNG_LEEREN = {"env": ("i", "uCSP"), "exec": ("c", "a")}  # Prüfung zu 048: Schalter, der die ganze Umgebung leert, und Schalter mit Wert
SCHLUESSELWORTE = {"if", "then", "elif", "else", "fi", "while", "until", "do", "done", "esac", "{", "}", "!", "[[", "]]", "coproc", "function"}
ZUWEISUNG = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\+?=(.*)", re.S)
FORCE = re.compile(r"--force(-with-lease|-if-includes)?(=.*)?", re.I)
EXPORT_ARTIG = {"export", "unset", "declare", "typeset", "readonly", "local", "read", "printf", "getopts", "mapfile", "readarray"}

# Befehle, die in geschützten Bereichen nur lesen. Alles andere gilt dort als Schreiben: lieber zu viel sperren.
LESER = {
    "cat", "head", "tail", "less", "more", "grep", "egrep", "fgrep", "rg", "ag", "ack", "ls", "tree", "diff", "wc", "stat", "file", "du", "echo", "printf", "sort", "uniq",
    "cut", "tr", "md5sum", "shasum", "sha256sum", "realpath", "readlink", "basename", "dirname", "test", "[", "true", "false", "cd", "pushd", "popd", "pwd", "which", "type",
    "for", "case", "select", "od", "xxd", "strings", "base64", "jq", "awk", "gawk", "mawk", "nawk", "find",
}
LESEN_MUSS_KLAR_SEIN = {"cat", "less", "more", "head", "tail", "od", "xxd", "strings", "base64", "cp", "mv", "tar", "zip", "rsync"}
REKURSIV_IMMER = {"rg", "ag", "ack", "find", "tree", "tar"}
REKURSIV_OPTION = {"grep": "rR", "egrep": "rR", "fgrep": "rR", "ls": "R", "cp": "rRa", "zip": "r", "rsync": "ra"}
NUR_ZIEL_SCHREIBT = {"cp", "rsync", "install"}
GIT_LESEN = {"status", "diff", "log", "show", "blame", "rev-parse", "ls-files", "ls-tree", "describe", "shortlog", "grep", "cat-file", "for-each-ref", "merge-base", "name-rev"}
GIT_NETZ = {"clone", "fetch", "pull", "ls-remote", "remote", "submodule"}
# S-690: Unterbefehle, die über ein eigenes Wort pushen (`git subtree push`, `git lfs push`, `git svn dcommit`).
GIT_PUSH_UEBER_ZUSATZ = {"subtree": {"push"}, "lfs": {"push"}, "svn": {"dcommit"}}
# S-690 (U8): Quelle oder Ziel von rsync auf einem anderen Rechner: `rsync://…`, `host:pfad`, `host::modul` (ein Doppelpunkt vor dem ersten Schrägstrich).
RSYNC_FERN = re.compile(r"rsync://|[^/]*:", re.I)
# S-690: Ablageort der Go-Pakete in laufzeit/konfiguration.json, derselbe Schlüssel wie `aussen.ABLAGE_SCHLUESSEL`. Dorthin schreibt nur `aussen.ablegen`
# (Plattform, außerhalb des Guards) nach gültigem Go; kein Werkzeugaufruf eines Agenten.
ABLAGE_SCHLUESSEL = "ablage_go"
# 0.15.0, Baustein b (B4, e049-19): In `werkstatt/` lässt der Guard Agenten nur lesendes git zu, als Liste der erlaubten Befehle (`_git_liest`). Erzwingt:
# Committen und Einarbeiten gehen nur über die Werkzeuge `commit_erstellen` und `einarbeiten_anfordern` (Plattform backlog), mit dem Agenten als Autor und
# einem Eintrag in der Kette; ein Versuch im Bash steht als `guard.sperre` mit Regel `git_schreiben_ueber_werkzeug` in der Kette. Die Sandbox hielte
# denselben Befehl erst am Schreibschutz für `./produkte` auf (B1), ohne Spur. Ausgenommen ist nur der Architekt in `werkstatt/architekt/` (eigener Klon).
GIT_LESEN_ZUSATZ = {"rev-list", "show-ref", "check-ignore", "check-attr", "count-objects", "var", "help", "version", "show-branch", "cherry", "range-diff",
                    "whatchanged", "verify-commit", "verify-tag"}
GIT_LESEN_MIT_UNTERBEFEHL = {"worktree": {"list"}, "stash": {"list", "show"}, "notes": {"list", "show"}}
# Eintrag 042 (Prüfung, Befund 1): Ein Agent verschiebt keinen Ref außer über den Commit in seinem Arbeitsbaum. Sonst verschöbe ein T-UT den Hauptzweig des
# Produkts (`update-ref refs/heads/main`), und die Konfiguration aus dem Hauptzweig wäre seine eigene.
GIT_REFS_GESPERRT = {"update-ref", "symbolic-ref", "reflog", "replace", "filter-branch", "filter-repo", "fast-import", "send-pack", "receive-pack", "pack-refs"}
GIT_BRANCH_SCHREIBEN = {"-f", "--force", "-m", "-M", "--move", "-c", "-C", "--copy", "-d", "-D", "--delete", "--set-upstream-to", "-u", "--unset-upstream", "--edit-description"}
GIT_CHECKOUT_GESPERRT = {"--ignore-other-worktrees", "-B", "-C", "--force-create"}
# Schlüssel, über die Git Befehle ausführt oder das Ziel eines Pushs umlenkt. `git push` des Architekten läuft außerhalb der Sandbox.
GIT_C_VERBOTEN = (
    "alias.", "core.sshcommand", "core.hookspath", "core.fsmonitor", "core.gitproxy", "core.askpass", "core.editor", "core.pager", "credential.",
    "include", "remote.", "url.", "gpg.", "sequence.editor", "filter.", "uploadpack.", "receive.", "protocol.", "http.", "hook.",
    "core.worktree",  # Prüfung zu Eintrag 052: wie `--work-tree`, ein Checkout schriebe in einen anderen Ordner (`geruest/`, Arbeitsbäume anderer)
    # Blinde Sicherheitsprüfung 0.15.0, sicherheit-b-5: `pager.<befehl>` nennt ein Programm, `diff.<treiber>.textconv`/`.command` (und `diff.external`) und
    # `merge.<treiber>.driver` starten eins, `core.attributesFile` ordnet Dateien an `.gitattributes` vorbei einem Filter oder Treiber zu,
    # `core.excludesFile` blendet Dateien aus. Ganze Abschnitte statt einzelner Schlüssel: Der Treibername ist frei. Abgleich nach `casefold`, wie git Abschnitt
    # und Schlüssel ohne Rücksicht auf Groß- und Kleinschreibung liest (`-c Core.AttributesFile=…`).
    "pager.", "diff.", "merge.", "core.attributesfile", "core.excludesfile",
)
# Vor einem Push: Abschnitte und Schlüsselnamen (letzter Teil) in der Konfiguration des Klons, die Befehle ausführen oder das Ziel umlenken.
GIT_ABSCHNITT_VOR_PUSH = {"include", "includeif", "filter", "hook"}
GIT_SCHLUESSEL_VOR_PUSH = {"hookspath", "fsmonitor", "sshcommand", "askpass", "gitproxy", "editor", "pager", "helper", "program", "pushurl", "receivepack",
                           "uploadpack", "insteadof", "pushinsteadof", "proxy", "proxycommand", "external", "command", "textconv", "driver", "exec", "packobjectshook", "vcs"}
# Namen, die Git als Hook ausführt.
GIT_HOOKS = {"applypatch-msg", "pre-applypatch", "post-applypatch", "pre-commit", "pre-merge-commit", "prepare-commit-msg", "commit-msg", "post-commit",
             "pre-rebase", "post-checkout", "post-merge", "pre-push", "pre-receive", "update", "proc-receive", "post-receive", "post-update",
             "reference-transaction", "push-to-checkout", "pre-auto-gc", "post-rewrite", "sendemail-validate", "fsmonitor-watchman", "post-index-change",
             "p4-changelist", "p4-prepare-changelist", "p4-post-changelist", "p4-pre-submit"}
GIT_CONFIG_LESEN = {"--get", "--get-all", "--get-regexp", "--get-urlmatch", "--list", "-l", "--get-color", "--get-colorbool", "--show-origin", "--show-scope", "--name-only", "-z", "--null"}
GIT_CONFIG_SCHREIBEN = {"--add", "--replace-all", "--unset", "--unset-all", "--rename-section", "--remove-section", "-e", "--edit"}
# Blinde Sicherheitsprüfung 0.15.0, sicherheit-b-5: Die neue Syntax (`git config edit|set|unset|rename-section|remove-section`) schreibt, gleich wie viele Werte
# folgen; `git config edit` zählte als ein Wert und damit als lesend und startete den Editor. git nimmt auch eindeutige Abkürzungen langer Optionen
# (`--ed`, `--ad`, `--repl`, `--unset-a`, nachgestellt mit git 2.53) und gebündelte Kurzoptionen (`-ze` startet den Editor): siehe `_git_config_liest`.
GIT_CONFIG_UNTERBEFEHLE_SCHREIBEN = {"edit", "set", "unset", "rename-section", "remove-section"}
# Blinde Sicherheitsprüfung 0.15.0, sicherheit-b-1: `git grep -O<programm>` und `--open-files-in-pager=<programm>` starten das Programm mit den Treffern, auch
# ohne Terminal; ohne Wert den Pager aus Konfiguration oder Umgebung (nachgestellt mit git 2.53). Gesperrt für jede Rolle, auch den Architekten, an jedem Ort
# (`git_startet_programm`, `_git_startet_programm`): `-O` auch gebündelt (`-nO`, `-3O`), die lange Option in jeder Abkürzung, die git annimmt (ab `--op`;
# `--o` ist mehrdeutig und gesperrt). Kurzoptionen mit Wert beenden ein Bündel (`-eO` sucht das Muster „O“) und nehmen sonst das nächste Wort.
GIT_GREP_PROGRAMM = "open-files-in-pager"
GIT_GREP_MIT_WERT = frozenset("ABCefm")  # `git grep -h` (git 2.53): -A, -B, -C, -e, -f, -m nehmen einen Wert
# sicherheit-b-5: `cat-file --textconv` und `--filters` wenden Treiber und Filter aus der Konfiguration auf den Inhalt an (ab `--t` bzw. `--filters`; `--fi`
# bis `--filte` sind mehrdeutig und mitgesperrt; `--filter=<art>` für `--batch` bleibt erlaubt).
GIT_CAT_FILE_PROGRAMM = ("textconv", "filters")
_GIT_ABSCHNITT = re.compile(r'\[\s*([A-Za-z0-9.-]+)(?:\s+"(?:[^"\\]|\\.)*")?\s*\]')
_GIT_SCHLUESSEL = re.compile(r"([A-Za-z][A-Za-z0-9-]*)\s*(?:=(.*))?")
# Ziel eines Pushs nur über das Netz: Bei einem Pfad startet Git `receive-pack` lokal, und die Hooks des Ziels liefen außerhalb der Sandbox.
GIT_NETZ_ZIEL = re.compile(r"(https://|ssh://)[^\s]+|git@[A-Za-z0-9.-]+:[^\s]+")


def git_konfig_gefaehrlich(text, remotes=None):
    """Liest eine Git-Konfiguration als Abschnitte und Schlüssel, nicht als Text: Ein Remote `…/program-tools.git` ist kein Befund.
    Gibt den ersten gefährlichen Schlüssel zurück, None wenn sauber. Was sich nicht lesen lässt, gilt als gefährlich.
    `remotes`: dict, bekommt Name → URL jedes Remotes. Eine URL, die kein Netzziel ist, ist ein Befund."""
    abschnitt, unter = "", ""
    for roh in text.splitlines():
        zeile = roh.strip()
        if not zeile or zeile[0] in "#;":
            continue
        while zeile.startswith("["):
            treffer = _GIT_ABSCHNITT.match(zeile)
            if not treffer:
                return "unlesbar"
            abschnitt = treffer.group(1).casefold().split(".")[0]
            kopf = treffer.group(0)
            unter = kopf[kopf.find('"') + 1:kopf.rfind('"')] if '"' in kopf else ".".join(treffer.group(1).split(".")[1:])
            if abschnitt in GIT_ABSCHNITT_VOR_PUSH:
                return abschnitt
            zeile = zeile[treffer.end():].strip()
        if not zeile or zeile[0] in "#;":
            continue
        treffer = _GIT_SCHLUESSEL.fullmatch(zeile)
        if not treffer or zeile.endswith("\\"):
            return "unlesbar"
        if treffer.group(1).casefold() in GIT_SCHLUESSEL_VOR_PUSH:
            return f"{abschnitt}.{treffer.group(1).casefold()}"
        if abschnitt == "remote" and treffer.group(1).casefold() == "url":
            wert = (treffer.group(2) or "").strip().strip('"')
            if not GIT_NETZ_ZIEL.fullmatch(wert):
                return "remote.url"
            if remotes is not None:
                remotes[unter] = wert
    return None

GEHEIM = (".env", ".env.*", "*.pem", "*.key", ".ssh", ".aws", ".netrc", ".git-credentials", ".gnupg", ".credentials.json",
          ".coase-arbeitsplatz")  # S-441 (SV-08): Ordner des privaten Schlüssels des Browser-Arbeitsplatzes
GEHEIM_BEISPIELE = (".env", ".env.x", "x.pem", "x.key", ".ssh", ".aws", ".netrc", ".git-credentials", ".gnupg", ".credentials.json", ".coase-arbeitsplatz")
# U17u (k1): Geheime Ordner aus mehr als einem Pfadteil, geprüft wie GEHEIM (`Pruefung._geheim_pfad`): `~/.config/gh` hält das Token von gh. Die Sandbox
# sperrt denselben Ordner (`bootstrap/erzeugen.sandbox`, `denyRead`). S-1615: `~/.config/coase-kanaele` hält die Zugangsdaten der Kanäle für Anfragen
# von außen (internes Dokument).
GEHEIM_PFADE = ((".config", "gh"), (".config", "coase-kanaele"))
NAMENSSPERRE = ("claude.md", "claude.local.md", "agents.md", ".mcp.json", ".claude")  # S-909 (BF-466): Claude Code lädt sie beim Lesen als Anweisung
SCHREIBSCHUTZ = (
    ("geruest",), ("laufzeit",), (".claude",), (".venv",), ("sicherung",), ("postfach", "von-grundstruktur"),
    (".mcp.json",), ("claude.md",), ("firma",), ("firma.cmd",),
    ("produkte",),  # Eintrag 042 (Prüfung): Den Hauptzweig der Produkte bewegt nur die Plattform (Abnahme) oder Gruender, nie ein Agent.
)
# U17u (Nachbesserung U17t nach blinder Prüfung; Entscheidung des Architekten 14.12.: „Freigegeben werden die Werkzeuge. Alle Schutzregeln für Geheimnisse,
# Gründer-Dateien und Tore bleiben.“): In der vollen Stab-Sitzung (`Pruefung.voll_werkzeug`) prüft der Guard jeden Aufruf wie sonst auch (Geheimnisse,
# Verdecktes, `~/.claude`, der ganze SCHREIBSCHUTZ, Interpreter-Code, Umgebung, `./firma` als Tor). Gelockert sind nur reine Werkzeug-Verbote: WebFetch,
# WebSearch, Agent und Task, MCP-Server außerhalb der Firma, Werkzeuge außerhalb des Profils (CronCreate, ScheduleWakeup, Monitor, Workflow, NotebookEdit, …),
# SendMessage und ListAgents ohne den Schalter `stab_nachrichten`, dazu in Bash die Netzprogramme aus VERBOTEN (curl, wget, nc, ncat, netcat, socat, telnet,
# ftp, aws): Ihr Netz regelt die Sandbox. Gesperrt bleiben in Bash diese Programme (die harten Sperren `gh`, `ssh`, `sudo` aus dem Auftrag, dazu was ssh
# ist oder Rechte wechselt, und die Windows-Shells, die den Guard umgingen) und der Push in jeder Form (`VOLL_PUSH`, Regel `git_push`).
VOLL_VERBOTEN = {"gh", "ssh", "scp", "sftp", "sudo", "su", "doas", "powershell", "pwsh"}
VOLL_PUSH = {"git-push", "git-send-email", "git-receive-pack"}
# U17u: das Werkzeug PowerShell führt Befehle aus, die der Guard nicht als Bash liest; es bleibt auch in der vollen Sitzung gesperrt.
VOLL_WERKZEUG_GESPERRT = {"PowerShell"}
# U17u (k3): Skripte, die die volle Stab-Sitzung startet (`Pruefung._skript`). Shell-Skripte liest der Guard wie eine Befehlszeile; in Code anderer Sprachen
# sucht er die harten Sperren als Text (Push mit git in einer Zeile, eines der Programme aus VOLL_VERBOTEN als Wort in Anführungszeichen). Das ist eine
# Suche nach Mustern, kein Lesen des Codes; die Grenze für alles andere bleibt die Sandbox (OFFEN U17u-2).
SKRIPT_MARKEN = (
    (re.compile(r"(?<![\w.-])git-(?:push|send-email|receive-pack)(?![\w-])"
                r"|(?<![\w.-])git(?![\w-])[^\n]{0,80}?(?<![\w-])(?:push|send-email|request-pull|dcommit)(?![\w-])", re.I), "git_push"),
    (re.compile(r"""["'`](?:[^"'`\n]*/)?(gh|ssh|scp|sftp|sudo|su|doas|powershell|pwsh)(?=["'`\s])""", re.I), None),
)
SKRIPT_BINAER = 8192  # so viele Bytes am Anfang entscheiden, ob eine gestartete Datei ein Programm (Nullbyte) oder ein Skript ist
# U17v (k2): Endungen, an denen der Guard ein Shell-Skript erkennt, auch ohne Zeile `#!`. Ein Skript (mit `#!` oder einer dieser Endungen) mit Nullbyte
# startet er nicht (`skript_nullbyte`): Ein Nullbyte machte es sonst zum „Programm“, das ungelesen bliebe.
SKRIPT_ENDUNGEN = (".sh", ".bash", ".zsh", ".ksh", ".dash", ".ash", ".fish", ".csh", ".tcsh", ".command")
# U17v (k3): Befehle, die an ihren Pfadargumenten nicht den Inhalt ändern; ihre Ziele zählen nicht als „in derselben Zeile geschrieben“ (`_skript`).
SKRIPT_INHALT_BLEIBT = {"chmod", "chown", "chgrp", "touch", "mkdir", "rm", "rmdir"}
# U17v (k3): Programme, deren Schreibziele auch zählen, wenn `_wrapper` sie nur vorsorglich als Befehl liest (`vermutet`).
SKRIPT_SCHREIBER = {"cp", "mv", "tee", "sed", "gsed", "install", "rsync", "ln", "dd", "tar", "unzip", "patch", "git"}
# U17v (k4): Optionen eines Interpreters (nicht Python), deren Wert Code lädt (`node --require x.js`). Der Wert wird wie ein Skript gelesen, wenn er eine
# Datei ist, und verschiebt die Erkennung des Skripts nicht (`Pruefung._interpreter`).
CODE_OPTIONEN = {"--require", "--import", "--loader", "--experimental-loader", "--preload"}
# U17v (k1): Höchstzahl der Einträge, die der Guard für einen Suchort von Grep, Glob und LS durchgeht (`Pruefung._suchort`); darüber sperrt er.
SUCHE_HOECHSTENS = 100_000
ANKER = ("laufzeit", "pruefung", "anker")
INJEKTIONSREGISTER = ("laufzeit", "pruefung", "injektionsregister")
DETAIL = ("laufzeit", "detail")  # S-616 (T-79): Detailprotokoll, kein Agent ohne Leserecht (`detail.darf_lesen`), nie ein Subagent
# U15c: Ablage der Umzugsarchive (`sicherung.UMZUG_ABLAGE`). Ein Umzugsarchiv trägt `laufzeit/detail/` ganz und ohne den Nachweis je Ziel aus S-616, darum
# für jeden Agenten und jeden Subagenten verdeckt, auch mit Leserecht auf das Detailprotokoll. Die Sandbox sperrt denselben Ordner (`denyRead`).
UMZUG = ("sicherung", "umzug")
# S-1616: die ganze Ablage der Sicherungen. Jedes Archiv trägt die Anfragetexte, darum liest kein Agent und kein Subagent sie, auch nicht die normale
# Sicherung (bis S-1616 lesbar). `./firma` läuft außerhalb der Sandbox (`profile.SANDBOX_AUSNAHMEN`) und vergleicht die Sicherungen weiter mit der Kette.
SICHERUNG = ("sicherung",)
# S-1497: Absenderangaben und zurückgehaltener Text der Anfragen von außen (`anfrage_eingang.ORDNER`), für jeden Agenten verdeckt. Er liegt unter
# `laufzeit/pruefung`, dessen Lesen die Sandbox schon sperrt (`denyRead`).
ANFRAGE = ("laufzeit", "pruefung", "anfrage_gesperrt")
# S-1676: die eingebauten Fehler eines Probelaufs (`planpruefung._loesung_pfad`), die Lösung für den geprüften Planprüfer. Kein Agent liest sie.
PROBELAUF = ("laufzeit", "pruefung", "probelauf")
# S-1498: die bereinigten Texte der Anfragen (`anfrage_eingang._text_pfad`). Kein Agent liest die Dateien: Der Weg ist `anfrage_text_lesen`, der Q8 verweigert.
ANFRAGE_TEXTE = ("laufzeit", "anfrage_texte")
VERDECKT = {ANFRAGE_TEXTE: "anfrage_freitext_verdeckt", ANKER: "anker_verdeckt", INJEKTIONSREGISTER: "injektionsregister_verdeckt", DETAIL: "detail_verdeckt", UMZUG: "umzug_verdeckt",
            ANFRAGE: "anfrage_gesperrt_verdeckt", PROBELAUF: "probelauf_verdeckt", SICHERUNG: "sicherung_verdeckt"}
FIRMA_NAMEN = {"firma", "firma.cmd", "cli.py"}
# S-731: die Startdateien der Firma. Als Befehl nur die Dateien selbst in der Wurzel der Firma (`Pruefung._firma_datei`).
FIRMA_DATEIEN = {"firma", "firma.cmd"}
# S-731: Befehle, nach denen der Ordner der Shell nicht mehr feststeht (`cd` und `pushd` prüft `_cd`).
ORDNER_WECHSLER = {"popd", "chdir", "setopt"}
FIRMA_LESEN = {"status", "lage", "dashboard", "bericht", "pruefen"}
FIRMA_STARTEN = {"lauf", "takt", "sitzung", "stop"}


class Sperre(Exception):
    def __init__(self, regel):
        super().__init__(regel)
        self.regel = regel


class Unlesbar(Exception):
    pass


# --- Zerlegen -------------------------------------------------------------

class Zerleger:
    """Liest Shell-Text wie Bash in einfache Befehle: (Wörter, Umleitungen). Unterbefehle landen flach mit in der Liste."""

    TRENNER = " \t\r\n;|&()<>"

    def __init__(self, text):
        self.t = text
        self.i = 0
        self.befehle = []
        self.heredocs = []
        self.trenner = False  # S-894: ein `;`, `|`, `&`, `&&` oder `||` kam im Text vor (auch am Ende)
        self.umleitung_gesehen = False  # S-894: eine Umleitung oder ein Heredoc kam vor

    def zerlegen(self):
        self.liste(None)
        self.heredocs_lesen()
        return self.befehle

    def liste(self, ende):
        woerter, umleitungen = [], []

        def fertig():
            nonlocal woerter, umleitungen
            if woerter or umleitungen:
                self.befehle.append((woerter, umleitungen))
            woerter, umleitungen = [], []

        while self.i < len(self.t):
            c = self.t[self.i]
            if c == "\n":
                self.i += 1
                fertig()
                self.heredocs_lesen()
            elif c in " \t\r":
                self.i += 1
            elif c == "\\" and self.t.startswith("\\\n", self.i):
                self.i += 2
            elif c == "#":
                while self.i < len(self.t) and self.t[self.i] != "\n":
                    self.i += 1
            elif c == ")":
                self.i += 1
                fertig()
                if ende == ")":
                    return
            elif c == "&" and self.t.startswith("&>", self.i):
                self.i += 3 if self.t.startswith("&>>", self.i) else 2
                self.umleitung_gesehen = True
                umleitungen.append((">", self.wort_nach_leerraum()))
            elif c in ";|&":
                self.i += 1
                self.trenner = True
                fertig()
            elif c == "(":
                self.i += 1
                fertig()
                self.liste(")")
            elif c in "<>":
                self.umleitung(woerter, umleitungen)
            else:
                wort = self.wort()
                if wort.isdigit() and self.i < len(self.t) and self.t[self.i] in "<>":
                    continue  # Dateideskriptor vor der Umleitung
                woerter.append(wort)
        if ende:
            raise Unlesbar("klammer_offen")
        fertig()

    def wort_nach_leerraum(self):
        while self.i < len(self.t) and self.t[self.i] in " \t":
            self.i += 1
        wort = self.wort()
        if not wort:
            raise Unlesbar("umleitung_ohne_ziel")
        return wort

    def umleitung(self, woerter, umleitungen):
        t, i = self.t, self.i
        self.umleitung_gesehen = True
        if t.startswith("<<<", i):
            self.i += 3
            self.wort_nach_leerraum()
        elif t.startswith("<<", i):
            self.i += 2
            streifen = t.startswith("-", self.i)
            self.i += 1 if streifen else 0
            while self.i < len(t) and t[self.i] in " \t":
                self.i += 1
            anfang = self.i
            marke = self.wort()
            if not marke:
                raise Unlesbar("heredoc_ohne_marke")
            self.heredocs.append((marke, streifen, any(z in t[anfang:self.i] for z in "'\"\\")))
        elif t.startswith(("<(", ">("), i):
            self.i += 2
            self.liste(")")
            woerter.append(DYN)
        elif t.startswith((">&", "<&"), i):
            self.i += 2
            ziel = self.wort_nach_leerraum()
            if not re.fullmatch(r"\d+-?|-", ziel):
                umleitungen.append((t[i], ziel))
        elif t.startswith(("<>", ">>", ">|"), i):
            self.i += 2
            umleitungen.append((">", self.wort_nach_leerraum()))
        else:
            self.i += 1
            umleitungen.append((t[i], self.wort_nach_leerraum()))

    def heredocs_lesen(self):
        for marke, streifen, gequotet in self.heredocs:
            zeilen = []
            while self.i < len(self.t):
                ende = self.t.find("\n", self.i)
                ende = len(self.t) if ende < 0 else ende
                zeile = self.t[self.i:ende]
                self.i = min(ende + 1, len(self.t))
                if (zeile.lstrip("\t") if streifen else zeile) == marke:
                    break
                zeilen.append(zeile)
            if not gequotet:
                self.befehle += Zerleger("").unterbefehle("\n".join(zeilen))
        self.heredocs = []

    def unterbefehle(self, text):
        """Sucht in einem Text, der wie in doppelten Quotes gelesen wird, nach $(...) und Backticks."""
        self.t = text
        while self.i < len(self.t):
            c = self.t[self.i]
            if c == "\\":
                self.i += 2
            elif c == "$":
                self.dollar()
            elif c == "`":
                self.backtick()
            else:
                self.i += 1
        return self.befehle

    def wort(self):
        teile = []
        while self.i < len(self.t):
            c = self.t[self.i]
            if c == "(" and teile and (teile[-1][-1:] in ("@", "!", "+", "?", "*") or "|" in self.t[self.i:self.t.find(")", self.i) if ")" in self.t[self.i:] else len(self.t)]):
                # S-909, FR-370 (B1): Extglob (`@(d)`, `+(d)`, zsh `(md|x)`) ohne Rücksicht auf den Shell-Zustand als Joker lesen: Gruppe samt Endzeichen
                # wird zu `*` (weiter als jede Auswahl der Gruppe, fail-closed), damit die Namenssperre am Wort greift.
                tiefe, j = 0, self.i
                while j < len(self.t):
                    if self.t[j] == "(":
                        tiefe += 1
                    elif self.t[j] == ")":
                        tiefe -= 1
                        if tiefe == 0:
                            break
                    j += 1
                if j >= len(self.t):
                    raise Unlesbar("klammer_offen")
                if teile[-1][-1:] in ("@", "!", "+", "?", "*"):
                    teile[-1] = teile[-1][:-1]
                teile.append("*")
                self.i = j + 1
                continue
            if c in self.TRENNER:
                break
            if c == "\\":
                if self.i + 1 >= len(self.t):
                    raise Unlesbar("backslash_am_ende")
                if self.t[self.i + 1] != "\n":
                    teile.append(self.t[self.i + 1])
                self.i += 2
            elif c == "'":
                ende = self.t.find("'", self.i + 1)
                if ende < 0:
                    raise Unlesbar("quote_offen")
                teile.append(self.t[self.i + 1:ende])
                self.i = ende + 1
            elif c == '"':
                teile.append(self.doppelt())
            elif c == "`":
                teile.append(self.backtick())
            elif c == "$":
                teile.append(self.dollar())
            else:
                teile.append(c)
                self.i += 1
        return "".join(teile)

    def doppelt(self):
        self.i += 1
        teile = []
        while self.i < len(self.t):
            c = self.t[self.i]
            if c == '"':
                self.i += 1
                return "".join(teile)
            if c == "\\":
                if self.i + 1 >= len(self.t):
                    raise Unlesbar("quote_offen")
                folge = self.t[self.i + 1]
                if folge != "\n":
                    teile.append(folge if folge in '$`"\\' else c + folge)
                self.i += 2
            elif c == "$":
                teile.append(self.dollar())
            elif c == "`":
                teile.append(self.backtick())
            else:
                teile.append(c)
                self.i += 1
        raise Unlesbar("quote_offen")

    def backtick(self):
        ende = self.i + 1
        while ende < len(self.t) and self.t[ende] != "`":
            ende += 2 if self.t[ende] == "\\" else 1
        if ende >= len(self.t):
            raise Unlesbar("backtick_offen")
        self.befehle += Zerleger(re.sub(r"\\([`\\$])", r"\1", self.t[self.i + 1:ende])).zerlegen()
        self.i = ende + 1
        return DYN

    def dollar(self):
        t, i = self.t, self.i
        if t.startswith("$(", i):
            self.i += 2
            self.liste(")")
            return DYN
        if t.startswith("${", i):
            tiefe, ende = 1, i + 2
            while ende < len(t) and tiefe:
                tiefe += {"{": 1, "}": -1}.get(t[ende], 0)
                ende += 1
            if tiefe:
                raise Unlesbar("klammer_offen")
            innen = t[i + 2:ende - 1]
            self.i = ende
            if re.fullmatch(r"[A-Za-z_]\w*", innen):
                return VAR_AUF + innen + VAR_ZU
            self.befehle += Zerleger("").unterbefehle(innen)
            return DYN
        if t.startswith("$'", i):
            ende = i + 2
            while ende < len(t) and t[ende] != "'":
                ende += 2 if t[ende] == "\\" else 1
            if ende >= len(t):
                raise Unlesbar("quote_offen")
            self.i = ende + 1
            return DYN
        if t.startswith('$"', i):
            self.i += 1
            return self.doppelt()
        treffer = re.compile(r"[A-Za-z_]\w*").match(t, i + 1)
        if treffer:
            self.i = treffer.end()
            return VAR_AUF + treffer.group() + VAR_ZU
        if i + 1 < len(t) and t[i + 1] in "0123456789@*#?$!-":
            self.i += 2
            return DYN
        self.i += 1
        return "$"


def _klammern(wort, grenze=512):
    """Klammerexpansion wie die Shell: `{cu,rl}` wird zu zwei Wörtern, `{a..z}` wird zum Joker."""
    wort = re.sub(r"\{[^{},]*\.\.[^{},]*\}", "*", wort)
    ergebnis, offen = [], [wort]
    while offen:
        aktuell = offen.pop()
        treffer = re.search(r"\{([^{}]*,[^{}]*)\}", aktuell)
        if not treffer:
            ergebnis.append(aktuell)
            continue
        for teil in treffer.group(1).split(","):
            offen.append(aktuell[:treffer.start()] + teil + aktuell[treffer.end():])
        if len(offen) + len(ergebnis) > grenze:
            raise Unlesbar("klammern_zu_viele")
    return ergebnis[::-1]


def _hat_joker(text):
    return any(z in text for z in "*?[")


def _name(wort):
    name = wort.replace("\\", "/").rsplit("/", 1)[-1].casefold().lstrip("=")  # zsh: `=curl` ist der Pfad von curl
    return name[:-4] if name.endswith(".exe") else name


def _linux():
    """U8 (Umzug WSL): Weiche für die Linux-Regeln, bei jedem Aufruf neu gelesen. Ein Fehler in `kern.betriebsart` läuft durch und sperrt (`_ausfuehren`)."""
    return kern.betriebsart() in ("linux", "wsl")


# --- Prüfen ---------------------------------------------------------------

class Pruefung:
    """Prüft einen Werkzeugaufruf für eine Identität. Wirft Sperre. `rueckfrage` wird gesetzt, wenn ein Mensch bestätigen muss."""

    def __init__(self, ich, m, cwd, teil=""):
        self.ich = ich
        self.m = m
        self.home = str(kern.home())
        self.home_teile = self._teile(os.path.realpath(self.home))
        self.cwd = cwd if isinstance(cwd, str) and os.path.isabs(cwd) else self.home
        self.variablen = {"COASE_HOME": self.home, "HOME": os.path.expanduser("~"), "PWD": self.cwd}
        # S-731: Der Guard liest Befehle der Reihe nach, die Shell nicht (`&&`, `||`, Klammern, Schleifen, Funktionen). Darum gilt ein relativer Aufruf der
        # Firma nur, wenn in der ganzen Zeile nichts den Ordner wechselt (Prüfung am Ende in `werkzeug`).
        self.ordner_gewechselt = self.cwd != cwd or os.path.normpath(cwd) not in self._firmenordner()
        self.firma_relativ = False
        self.firma_nicht_allein = False  # S-894: gemerkt in `zeile`, gesperrt in `_bash`
        self.firma_aufrufe = 0  # S-894: Zähler der Aufrufe von `_firma` (`./firma`, `python3 -m cli`), für `firma_nicht_allein` in `zeile`
        self.kopf_aus_variable = False
        self.woerter_aus_variable = False
        self.rueckfrage = False
        self.story_vorgabe = None  # S-921: Story der Positivliste statt aus prozess.json (nur `storyfelder.darf_schreiben`)
        self.faehigkeit_probe = False  # S-1060: hypothetische Frage der Ausführbarkeit (`ausfuehrbarkeit.darf_ausfuehren`), kein Lauf
        self.befehlszeile = ""  # S-1060 (k3): die ganze Zeile des Aufrufs, nur `_bash` setzt sie (nicht die Unterzeilen aus `bash -c` oder `env -S`)
        self.tiefe = 0
        self.schritte = 0
        self.verdeckt = [v for v, ausnahme in ((ANKER, "K5"), (INJEKTIONSREGISTER, "INJ")) if ich.get("chain_link") != ausnahme]
        self.verdeckt.append(UMZUG)  # U15c: ohne Ausnahme, auch mit Leserecht auf das Detailprotokoll
        self.verdeckt.append(ANFRAGE)  # S-1497: ohne Ausnahme
        self.verdeckt.append(ANFRAGE_TEXTE)  # S-1498: ohne Ausnahme
        self.verdeckt.append(PROBELAUF)  # S-1676: ohne Ausnahme, auch nicht für die Prüfzelle
        self.verdeckt.append(SICHERUNG)  # S-1616: ohne Ausnahme; nach UMZUG, damit dessen Regel dort genannt wird
        self.detail_frei = detail.darf_lesen(ich, m, teil)
        self.detail_gelesen = set()  # Ziele im Detailprotokoll, die ein Agent mit Leserecht nennt: je Ziel ein Nachweis `detail.lesen` (S-616)
        if not self.detail_frei:
            self.verdeckt.append(DETAIL)
        name = kern.profil_von(ich, m)
        self.darf_starten = name in profile.PROFILE and profile.darf_starten(name)
        self.profilname = name
        self.eigenstaendig = name in profile.PROFILE and profile.hat_subagenten(name)
        self.teil = teil  # U17f: ein Subagent schickt keine Nachricht (`nachricht`)
        self.stab_sitzung_geprueft = False  # U17h (k2): `stab_sitzung_pruefen` einmal je Aufruf
        self.nachricht_nachweis = None  # U17h (k3): Daten von `guard.nachricht`, geschrieben erst nach dem Detailsatz (`_ausfuehren`)
        self.voll = False  # U17t (k4): volle Stab-Sitzung, gesetzt in `_ausfuehren` nach `sitzung_voll`; U17u: dann frei nur die reinen Werkzeug-Verbote
        self.skripte = set()  # U17u (k3): schon geprüfte Skriptdateien (aufgelöster Pfad), damit `_wrapper` eine Datei nicht ein zweites Mal liest
        self.vermutet = 0  # U17u (k3): > 0, solange `_wrapper` ein Wort nur vorsorglich als Befehl prüft (nicht das erste Wort nach den Optionen)
        self.geschrieben = []  # U17v (k3): Schreibziele dieser Zeile (aufgelöst, Kleinschreibung, Joker bleiben), gegen gestartete Skripte geprüft
        self.gestartet = set()  # U17v (k3): gestartete Skripte dieser Zeile (aufgelöst, Kleinschreibung), am Ende gegen `geschrieben` geprüft (`_bash`)
        self.ohne_merken = 0  # U17v (k3): > 0, solange `_wrapper` die Wörter nach Skript oder Interpreter liest (Argumente, keine Schreiber)

    # --- Pfade ---

    @staticmethod
    def _teile(pfad):
        return [t.casefold() for t in Path(pfad).parts]

    def _aufloesen(self, wort):
        """Absolute Pfadteile in Kleinschreibung, Symlinks aufgelöst. None: nicht bestimmbar."""
        if DYN in wort or not wort:
            return None
        if wort == "~" or wort.startswith("~/"):
            wort = self.variablen["HOME"] + wort[1:]
        if not os.path.isabs(wort):
            if self.cwd is None:
                return None
            wort = os.path.join(self.cwd, wort)
        teile = list(Path(os.path.normpath(wort)).parts)
        fest = next((i for i, teil in enumerate(teile) if _hat_joker(teil)), len(teile))
        kopf = os.path.realpath(os.path.join(*teile[:fest])) if fest else ""
        return self._teile(kopf) + [t.casefold() for t in teile[fest:]]

    def _echter_pfad(self, wort):
        """U17v: wie `_aufloesen`, aber als Pfad in der Schreibweise des Dateisystems: (aufgelöster fester Anfang bis zum ersten Joker, Teile ab dort).
        None: nicht bestimmbar."""
        if DYN in wort or not wort:
            return None
        if wort == "~" or wort.startswith("~/"):
            wort = self.variablen["HOME"] + wort[1:]
        if not os.path.isabs(wort):
            if self.cwd is None:
                return None
            wort = os.path.join(self.cwd, wort)
        teile = list(Path(os.path.normpath(wort)).parts)
        fest = next((i for i, teil in enumerate(teile) if _hat_joker(teil)), len(teile))
        return (os.path.realpath(os.path.join(*teile[:fest])) if fest else os.sep), teile[fest:]

    def _merke_geschrieben(self, wort):
        """U17v (k3): Schreibziel dieser Zeile merken, als aufgelöster Pfad in Kleinschreibung; Joker bleiben stehen (`_in_der_zeile_geschrieben`)."""
        echt = self._echter_pfad(wort)
        if echt is not None:
            self.geschrieben.append(os.path.join(echt[0], *echt[1]).casefold())

    def _in_der_zeile_geschrieben(self, pfad):
        """U17v (k3): Schreibt diese Zeile auf `pfad` (aufgelöst) oder auf einen Ordner darüber (`cp x ordner/`), auch über einen Joker?"""
        pfad = pfad.casefold()
        for ziel in self.geschrieben:
            if pfad == ziel or pfad.startswith(ziel.rstrip(os.sep) + os.sep):
                return True
            if _hat_joker(ziel) and (fnmatch.fnmatchcase(pfad, ziel) or fnmatch.fnmatchcase(pfad, ziel.rstrip(os.sep) + os.sep + "*")):
                return True
        return False

    def _relativ(self, teile):
        """Teile relativ zur Firma, None außerhalb."""
        if teile is None or teile[:len(self.home_teile)] != self.home_teile:
            return None
        return teile[len(self.home_teile):]

    @staticmethod
    def _teil_passt(teil, muster):
        if _hat_joker(teil):
            return fnmatch.fnmatchcase(muster.replace("*", "x"), teil)
        return fnmatch.fnmatchcase(teil, muster)

    def _liegt_in(self, relativ, bereich):
        """Liegt der Pfad in `bereich` oder könnte ein Joker hineinreichen?"""
        if relativ is None:
            return False
        for i, muster in enumerate(bereich):
            if i >= len(relativ):
                return False
            if relativ[i] == "**":
                return True
            if not self._teil_passt(relativ[i], muster):
                return False
        return True

    def _umfasst(self, relativ, bereich):
        """Ist der Pfad ein Ordner über `bereich`, sodass eine Suche hineinreicht?"""
        if relativ is None:
            return False
        for i, teil in enumerate(relativ):
            if teil == "**":
                return True
            if i >= len(bereich) or not self._teil_passt(teil, bereich[i]):
                return False
        return True

    @staticmethod
    def _kandidaten(wort):
        """Das Wort selbst und was hinter `=` oder `:` steht (`--file=.env`, `HEAD:.env`)."""
        return {wort, wort.rsplit("=", 1)[-1], wort.rsplit(":", 1)[-1]} - {""}

    def lesen(self, wort):
        """Gilt für jede Nennung in jedem Befehl: Geheimes und Verdecktes wird nicht einmal angefasst. U17u (k1): auch in der vollen Stab-Sitzung."""
        for kandidat in self._kandidaten(wort):
            for teil in kandidat.replace("\\", "/").split("/"):
                teil = teil.casefold()
                if DYN in teil:
                    continue
                if _hat_joker(teil):
                    if teil.strip("*") and any(fnmatch.fnmatchcase(b, teil) for b in GEHEIM_BEISPIELE):
                        raise Sperre("lesen_geheim")
                elif any(fnmatch.fnmatchcase(teil, m) for m in GEHEIM):
                    raise Sperre("lesen_geheim")
            teile = self._aufloesen(kandidat)
            if self._geheim_pfad(kandidat.replace("\\", "/").casefold().split("/")) or self._geheim_pfad(teile):
                raise Sperre("lesen_geheim")
            relativ = self._relativ(teile)
            if teile and teile[:2] in (["/", "dev"], ["\\", "dev"]) and teile[2:3] in (["tcp"], ["udp"]):
                raise Sperre("netz_ueber_dev")
            for bereich in self.verdeckt:
                # S-1616: Ein Wort nur aus `*` (`find -name '*'`) nennt `sicherung` nicht. Suchen darüber sperrt `suche`, Bash die Sandbox.
                if bereich == SICHERUNG and relativ is not None and len(relativ) == 1 and not relativ[0].strip("*"):
                    continue
                if self._liegt_in(relativ, bereich):
                    raise Sperre(VERDECKT[bereich])
            if self.detail_frei and self._liegt_in(relativ, DETAIL):
                self.detail_gelesen.add(self._detail_ziel(relativ))

    def _schreibziel_sicherung(self, wort):
        """S-1616: Wer nach `sicherung/` schreibt, hört die Regel des Schreibschutzes, nicht die der Lesesperre, die sonst zuerst griffe. Sperrt nur."""
        if (self._relativ(self._aufloesen(wort)) or [])[:1] == list(SICHERUNG):
            raise Sperre("schreiben_sicherung")

    @staticmethod
    def _geheim_pfad(teile):
        """U17u (k1): Nennt der Pfad (Teile in Kleinschreibung) einen Ordner aus GEHEIM_PFADE, etwa `~/.config/gh`? Ein Joker zählt, wenn er den Teil treffen
        kann (`~/.config/*/hosts.yml`, `~/.config/**`), aber nicht ein Fenster aus lauter `*`. `~/.config` selbst bleibt lesbar und durchsuchbar (U7ba:
        Nachbarn von `~/.claude` in HOME). Ein Teil, den erst die Shell bestimmt, zählt nicht; Bash liest dort die Sandbox (`denyRead`)."""
        teile = [t for t in teile or [] if t not in ("", ".")]

        def passt(teil, muster):
            if DYN in teil:
                return False
            return fnmatch.fnmatchcase(muster, teil) if _hat_joker(teil) else teil == muster

        for muster in GEHEIM_PFADE:
            for i in range(len(teile) - len(muster) + 1):
                fenster = teile[i:i + len(muster)]
                if all(passt(t, m) for t, m in zip(fenster, muster)) and any(t.strip("*") for t in fenster):
                    return True
        return False

    @staticmethod
    def _detail_ziel(relativ):
        """Was der Pfad im Detailprotokoll nennt: ein Tag, `aufrufe` oder `alle`. Nie der Pfad selbst: Er ist Text des Agenten und käme in die Kette."""
        rest = relativ[len(DETAIL):] if relativ[:len(DETAIL)] == list(DETAIL) else []
        if len(rest) == 1 and rest[0].endswith(".jsonl") and detail.TAG_FORM.fullmatch(rest[0][:-len(".jsonl")]):
            return rest[0][:-len(".jsonl")]
        return "aufrufe" if rest[:1] == ["aufrufe"] else "alle"

    @staticmethod
    def _in_git(teile):
        """Liegt ein Teil des Pfads in einem `.git`-Ordner? Hooks und Konfiguration dort führen Code aus, auch beim Push außerhalb der Sandbox.
        Ein Joker ohne führenden Punkt erreicht `.git` in der Shell nicht."""
        return any(t == ".git" or (_hat_joker(t) and t.startswith(".") and fnmatch.fnmatchcase(".git", t)) for t in teile or [])

    def _in_ablage(self, teile):
        """S-690: Liegt der Pfad (aufgelöst, auch über Symlinks) im Ablageort `ablage_go` oder könnte ein Joker hineinreichen? Ohne absoluten Pfad in der
        Konfiguration gibt es keinen Ablageort. Eine unlesbare Konfiguration wirft, dann sperrt der Guard."""
        wert = kern.konfiguration().get(ABLAGE_SCHLUESSEL)
        if not teile or not isinstance(wert, str):
            return False
        pfad = os.path.expanduser(wert.strip())
        return os.path.isabs(pfad) and self._liegt_in(teile, self._teile(os.path.realpath(pfad)))

    def schreiben(self, wort, merken=True):
        self.lesen(wort)
        teile = self._aufloesen(wort)
        if teile is None:
            raise Sperre("schreibziel_unklar")
        if merken:  # U17v (k3)
            self._merke_geschrieben(wort)
        if self.voll and ".claude" in teile:  # U17t: in der vollen Stab-Sitzung auch `~/.claude` und jeder andere Ordner `.claude` (Hooks, Agenten)
            raise Sperre("schreiben_claude")
        if self._in_git(teile):
            raise Sperre("schreiben_git")
        if self._in_ablage(teile):
            raise Sperre("schreiben_ablage_go")
        relativ = self._relativ(teile)
        for bereich in SCHREIBSCHUTZ:
            if self._liegt_in(relativ, bereich):
                raise Sperre("schreiben_" + bereich[0].lstrip("."))
        self._werkstatt_fremd(relativ)
        # S-909 (BF-466): Anweisungsdateien für jede Identität und jeden Lauf, in jedem Pfadteil. Nach dem SCHREIBSCHUTZ, damit dessen Regeln
        # (`schreiben_claude.md`, `schreiben_mcp.json`, `schreiben_claude`) bleiben; die Namenssperre fängt alles, was dort nicht steht (etwa werkstatt/).
        # FR-361 (B1, B3): auch Joker-Teile, die einen gesperrten Namen treffen können (`CLAUDE.m?`, `.claud*`, `*`, `**`), und die unaufgelösten Teile des
        # Worts (ein Symlink namens CLAUDE.md oder .claude auf eine normale Datei).
        if self._namenssperre(teile) or self._namenssperre(wort.replace("\\", "/").split("/")) or self._stern_trifft_namen(wort):
            raise Sperre("schreiben_namenssperre")

    @staticmethod
    def _namenssperre(teile):
        """S-909, FR-361: Trifft ein Pfadteil einen Namen aus NAMENSSPERRE? Ein Teil mit Joker zählt, wenn er einen der Namen treffen kann (`CLAUDE.m?`,
        `.claud*`, `AGENTS.m[d]`), `**` und jeder längere Stern-Teil immer (globstar reicht in jede Tiefe). Ein Teil nur aus einem `*` zählt hier nicht, ihn
        prüft `_stern_trifft_namen` am Ordner. Ein Teil, den erst die Shell bestimmt (DYN), zählt nicht; `schreiben` sperrt ihn über `_aufloesen`
        (schreibziel_unklar)."""
        for teil in teile or []:
            teil = teil.casefold()
            if DYN in teil or teil in ("", ".", "..", "*", "/", "\\"):  # leere Teile: führender `/`, `/` am Ende, `//`
                continue
            if teil in NAMENSSPERRE:
                return True
            if not teil.strip("*"):  # `**`, `***`
                return True
            if _hat_joker(teil) and any(fnmatch.fnmatchcase(n, teil) for n in NAMENSSPERRE):
                return True
        return False

    def _stern_trifft_namen(self, wort):
        """S-909, FR-361: Ein Teil nur aus `*` erweitert die Shell auf die vorhandenen Einträge des Ordners davor. Gesperrt, wenn dieser Ordner einen Namen aus
        NAMENSSPERRE enthält (auch mit Punkt: dotglob), wenn er nicht lesbar ist oder wenn vor dem `*` schon ein Joker steht (Ordner nicht bestimmbar),
        fail-closed. `werkstatt/*` bleibt frei, `werkstatt/<Story>/<Produkt>/*` neben einer CLAUDE.md nicht."""
        echt = self._echter_pfad(wort)
        if echt is None:
            return False
        ordner, rest = echt
        for i, teil in enumerate(rest):
            if teil != "*":
                continue
            if i > 0:
                return True
            try:
                namen = {n.casefold() for n in os.listdir(ordner)}
            except NotADirectoryError:
                return False
            except OSError:
                return True
            return bool(namen & set(NAMENSSPERRE))
        return False

    def schreib_positivliste(self, wort):
        """S-890 (P0-1): Positivliste für Write, Edit, MultiEdit und NotebookEdit, zusätzlich zu `schreiben`. Im Lauf (COASE_RUN) ist nur
        `werkstatt/<Story des Laufs>/` frei (Story aus `prozess.json`, fail-closed ohne sie), der Architekt nur `werkstatt/architekt/`. Joker, Ziele außerhalb der
        Firma und `..` sind nie frei. In der Stab-Sitzung (ohne Lauf) sperrt jeder Pfadteil CLAUDE.md, CLAUDE.local.md, AGENTS.md, .mcp.json und .claude."""
        teile = self._aufloesen(wort)
        if teile is None:
            raise Sperre("schreibziel_unklar")
        relativ = self._relativ(teile)
        lauf = os.environ.get("COASE_RUN")
        if kern.ist_architekt(self.ich["id"]):
            erlaubt = ("werkstatt", "architekt")
        elif lauf or self.story_vorgabe is not None:
            # S-921 (D-1831, fail-closed): Der Launcher schreibt prozess.json vor dem ersten Aufruf; ohne sie (oder unlesbar) gibt es keine Story des Laufs.
            # `story_vorgabe` setzt nur die Plattform selbst (`storyfelder.darf_schreiben`: hypothetische Frage zu einer Story, kein Lauf).
            story = self.story_vorgabe if self.story_vorgabe is not None else (kern.lauf_daten(lauf) or {}).get("story")
            if not isinstance(story, str) or not story or "/" in story or "\\" in story or story in (".", ".."):
                raise Sperre("schreiben_ohne_claim")
            erlaubt = ("werkstatt", story.casefold())
        else:
            erlaubt = None
        if erlaubt is not None and (relativ is None or len(relativ) <= len(erlaubt) or tuple(relativ[:len(erlaubt)]) != erlaubt
                                    or any(_hat_joker(t) or t in ("", ".", "..") for t in relativ)):
            raise Sperre("schreiben_ausserhalb_arbeitsbaum")
        if kern.ist_stab(self.ich["id"]) and not lauf and os.environ.get("COASE_SITZUNG"):
            if self._namenssperre(teile) or self._namenssperre(wort.replace("\\", "/").split("/")):  # FR-361: auch Joker und unaufgelöste Teile
                raise Sperre("schreiben_stab_sitzung")

    def _werkstatt_fremd(self, relativ):
        """Mandat des Architekten 0.4 (Eintrag 052): Autor ≠ Zustimmender. Der Architekt schreibt unter werkstatt/ nur in werkstatt/architekt/, nie in Arbeitsbäume
        anderer; ein Joker an erster Stelle, der `werkstatt` treffen kann (`w*`, `werk*`, `w?rkstatt`), oder an zweiter Stelle (nie `architekt`) sperrt. Gilt für
        Pfadargumente und für den Arbeitsordner eines Befehls."""
        if kern.ist_architekt(self.ich["id"]) and self._liegt_in(relativ, ("werkstatt",)) and not (relativ[0] == "werkstatt" and len(relativ) > 1 and relativ[1] == "architekt"):
            raise Sperre("schreiben_werkstatt_fremd")

    def suche(self, wort):
        """Eine rekursive Suche von hier aus erreicht verdeckte Ordner? Dann muss sie enger werden. U17u (k1): auch einen Ordner aus GEHEIM_PFADE."""
        teile = self._aufloesen(wort)
        if self._geheim_pfad(wort.replace("\\", "/").casefold().split("/")) or self._geheim_pfad(teile):
            raise Sperre("suche_umfasst_geheim")
        relativ = self._relativ(teile)
        for bereich in self.verdeckt:
            if self._umfasst(relativ, bereich) or (teile and self.home_teile[:len(teile)] == teile):
                raise Sperre("suche_umfasst_verdecktes_nenne_engeren_pfad")
        if self.detail_frei and (self._umfasst(relativ, DETAIL) or (teile and self.home_teile[:len(teile)] == teile)):
            self.detail_gelesen.add("alle")

    def _claude_ordner(self, wort, suche=False):
        """U7ba (Umzug WSL), Entscheidung Gruender 10.12.: Die lesenden Werkzeuge lesen `~/.claude` (Anmeldung und Verläufe von Claude Code) auf keiner Plattform;
        mit `suche` sperrt auch ein Ordner darüber, in den eine Suche hineinreicht. `.claude/` der Firma bleibt lesbar. Beide Ordner werden bei jedem Aufruf
        neu aufgelöst (Symlinks, Kleinschreibung), ohne Cache. Ist `COASE_HOME` gleich HOME, sind beide derselbe Ordner: Dann gilt die Ausnahme nicht, und
        auch `./.claude` ist für diese Werkzeuge gesperrt (fail-closed, dort liegen Anmeldung und Verläufe). Liegt die Firma unterhalb von `~/.claude`, gilt
        die Ausnahme nur für `<Firma>/.claude`, alles andere der Firma ist für diese Werkzeuge gesperrt. Ein HOME ohne absoluten Pfad sperrt
        (`claude_ordner_unklar`). Bash prüft diese Regel nicht, das regelt die Sandbox (`denyRead`, U7a)."""
        teile = self._aufloesen(wort)
        if teile is None:
            return
        heim = os.path.expanduser("~")
        if not os.path.isabs(heim):
            raise Sperre("claude_ordner_unklar")
        claude = self._teile(os.path.realpath(os.path.join(heim, ".claude")))
        firma = self._teile(os.path.realpath(os.path.join(self.home, ".claude")))
        if firma != claude and teile[:len(firma)] == firma:
            return
        if self._liegt_in(teile, claude):
            raise Sperre("lesen_claude_ordner")
        if suche and self._umfasst(teile, claude):
            raise Sperre("suche_umfasst_claude_ordner")

    def _geheim_im_heim(self):
        """U17v (k1): die Geheimpfade in HOME als Teile in Kleinschreibung: jedes Muster aus GEHEIM ohne Joker (`~/.ssh`, `~/.aws`, `~/.gnupg`, `~/.netrc`,
        `~/.git-credentials`, `~/.env`, …), jeder Pfad aus GEHEIM_PFADE (`~/.config/gh`) und `~/.claude`; HOME aufgelöst und wie geschrieben. Ein HOME ohne
        absoluten Pfad sperrt."""
        heim = os.path.expanduser("~")
        if not os.path.isabs(heim):
            raise Sperre("suche_umfasst_geheim")
        namen = [(m,) for m in GEHEIM if not _hat_joker(m)] + list(GEHEIM_PFADE) + [(".claude",)]
        wurzeln = {tuple(self._teile(os.path.realpath(heim))), tuple(self._teile(os.path.normpath(heim)))}
        geheim = [list(wurzel) + list(n) for wurzel in wurzeln for n in namen]
        return geheim + [self._teile(os.path.realpath(os.path.join(heim, *n))) for n in namen]  # auch ein Geheimpfad, der selbst ein Symlink ist

    def _geheim_ziel(self, teile, geheim):
        """U17v (k1): Ist der Pfad (Teile) ein Geheimpfad, liegt darin oder ist ein Ordner darüber (Joker zählen wie in `_umfasst`)?"""
        return (any(fnmatch.fnmatchcase(t, m) for t in teile for m in GEHEIM if not _hat_joker(t)) or self._geheim_pfad(teile)
                or any(self._umfasst(teile, g) or self._liegt_in(teile, g) for g in geheim))

    def _suchort(self, wort, tiefe=None):
        """U17v (k1): Grep, Glob und LS verweigern jeden Suchort, der einen Geheimpfad enthält oder selbst einer ist, mit `suche_umfasst_geheim`, mit und
        ohne Schalter. Erst ohne Dateisystem: Der Ort ist ein Geheimpfad in HOME (`_geheim_im_heim`) oder ein Ordner darüber (`~`, `~/.config`, `/home/<benutzer>`,
        `/`). Dann geht der Guard den Ort durch, so tief, wie das Werkzeug reicht (`tiefe`: None ganz, 1 die Einträge darin, 0 nicht), und sperrt bei einem
        Eintrag, dessen Name auf GEHEIM passt (`.env`, `*.key`, `.ssh`, …) oder der mit seinen Ordnern einen Pfad aus GEHEIM_PFADE bildet, und bei einem
        Symlink, dessen Ziel ein Geheimpfad ist, darin liegt oder darüber. Symlinks verfolgt er nicht weiter. Mehr als SUCHE_HOECHSTENS Einträge sperren
        (`suche_zu_gross_nenne_engeren_pfad`), ein nicht bestimmbarer Ort auch. Ein Ordner, den der Guard nicht lesen kann, kann das Werkzeug auch nicht lesen."""
        echt = self._echter_pfad(wort)
        if echt is None:
            raise Sperre("suche_umfasst_geheim")
        wurzel, rest = echt
        geheim = self._geheim_im_heim()
        if self._geheim_ziel(self._teile(wurzel) + [t.casefold() for t in rest], geheim):
            raise Sperre("suche_umfasst_geheim")
        if tiefe == 0 or not os.path.isdir(wurzel):
            return
        laenge = max(len(m) for m in GEHEIM_PFADE)
        offen, gezaehlt = [(wurzel, self._teile(wurzel)[-(laenge - 1):] if laenge > 1 else [], 1)], 0
        while offen:
            ordner, ueber, stufe = offen.pop()
            try:
                with os.scandir(ordner) as eintraege:
                    eintraege = list(eintraege)
            except OSError:
                continue
            for eintrag in eintraege:
                gezaehlt += 1
                if gezaehlt > SUCHE_HOECHSTENS:
                    raise Sperre("suche_zu_gross_nenne_engeren_pfad")
                name = eintrag.name.casefold()
                kette = (ueber + [name])[-laenge:]
                if any(fnmatch.fnmatchcase(name, m) for m in GEHEIM) or self._geheim_pfad(kette):
                    raise Sperre("suche_umfasst_geheim")
                try:
                    verweis = eintrag.is_symlink()
                    ordner_da = not verweis and eintrag.is_dir(follow_symlinks=False)
                except OSError:
                    continue
                if verweis:
                    if self._geheim_ziel(self._teile(os.path.realpath(eintrag.path)), geheim):
                        raise Sperre("suche_umfasst_geheim")
                elif ordner_da and (tiefe is None or stufe < tiefe):
                    offen.append((eintrag.path, kette, stufe + 1))

    def _suchort_muster(self, ganz):
        """U17v (k1): Suchort eines Musters (Glob, `glob` von Grep): der feste Anfang bis zum ersten Joker, so tief, wie die übrigen Teile reichen
        (`**` ganz)."""
        echt = self._echter_pfad(ganz)
        rest = echt[1] if echt is not None else []
        self._suchort(ganz, None if any("**" in t for t in rest) else len(rest))

    # --- Bash ---

    def zeile(self, text):
        self.tiefe += 1
        if self.tiefe > MAX_TIEFE:
            raise Unlesbar("zu_tief")
        try:
            zerleger = Zerleger(text)
            befehle = zerleger.zerlegen()
            vorher = self.firma_aufrufe
            for woerter, umleitungen in befehle:
                self.befehl(woerter, umleitungen)
            # S-894 (P0-4): `./firma` steht allein in der Zeile. Neben einem Aufruf der Firma (auch hinter `bash -c`, `env`, `python3 -m cli`) sperrt jeder
            # zweite Befehl, jeder Trenner und jede Umleitung, unabhängig davon, wie Claude Code die Zeile zerlegt.
            if self.firma_aufrufe > vorher and (len(befehle) > 1 or zerleger.trenner or zerleger.umleitung_gesehen or any(u for _, u in befehle)):
                # Erst in `_bash` gesperrt, nach den Prüfungen der Zeile (etwa `firma_ordner_gewechselt`), damit deren Regel weiter vorgeht.
                self.firma_nicht_allein = True
        finally:
            self.tiefe -= 1

    def _einsetzen(self, wort):
        def ersetzen(treffer):
            return self.variablen.get(treffer.group(1), DYN)

        return re.sub(f"{VAR_AUF}(.*?){VAR_ZU}", ersetzen, wort)

    def _herkunft_merken(self, roh):
        """S-731: Steht im Befehl oder an der Stelle des Programms eine Variable außer COASE_HOME (die niemand setzen darf)? Deren Wert kennt der Guard nur
        in Lesereihenfolge, `(X=…)` oder `false && X=…` ändern ihn in der Shell nicht. Eine Tilde hängt an HOME."""
        def fremd(wort):
            return wort.startswith("~") or any(n != "COASE_HOME" for n in re.findall(f"{VAR_AUF}(.*?){VAR_ZU}", wort))

        kopf = next((w for w in roh if w not in SCHLUESSELWORTE and not ZUWEISUNG.fullmatch(w)), "")
        # In `eval` und `-c` (tiefe > 1) ist der Wert schon eingesetzt: Das Merkmal des äußeren Befehls bleibt.
        geerbt = self.tiefe > 1 and self.woerter_aus_variable
        self.kopf_aus_variable = geerbt or fremd(kopf)
        self.woerter_aus_variable = geerbt or any(fremd(w) for w in roh)

    def befehl(self, woerter, umleitungen=()):
        self._herkunft_merken(woerter)
        woerter = [w for roh in woerter for w in _klammern(self._einsetzen(roh))]
        if len(woerter) > MAX_WOERTER:
            raise Unlesbar("zu_viele_woerter")
        for art, ziel in umleitungen:
            for wort in _klammern(self._einsetzen(ziel)):
                if art == ">":
                    if wort != "/dev/null":
                        self.schreiben(wort)
                elif DYN in wort:
                    raise Sperre("leseziel_unklar")
                else:
                    self.lesen(wort)
        while woerter and woerter[0] in SCHLUESSELWORTE:
            woerter = woerter[1:]
        while woerter and (treffer := ZUWEISUNG.fullmatch(woerter[0])):
            self._zuweisung(treffer)
            woerter = woerter[1:]
        if woerter:
            self.einfacher_befehl(woerter)

    def _zuweisung(self, treffer):
        name, wert = treffer.groups()
        if name.startswith("COASE_"):
            raise Sperre("coase_zuweisung")
        if name in AGENT_VARIABLEN:
            raise Sperre("agent_umgebung")
        if name.upper().startswith("GIT_"):
            raise Sperre("git_umgebung")  # GIT_DIR, GIT_CONFIG_*, GIT_EXEC_PATH lenken Git um, auch einen Push außerhalb der Sandbox.
        if name.upper() in ("BASHOPTS", "SHELLOPTS"):
            raise Sperre("glob_option")  # S-909, FR-370 (B1): schaltet Shell-Optionen (extglob) beim Start der Kind-Shell ein.
        self.lesen(wert)
        self.variablen[name] = wert

    def einfacher_befehl(self, woerter):
        self.schritte += 1
        if self.schritte > MAX_SCHRITTE:
            raise Unlesbar("zu_viele_schritte")
        kopf = woerter[0]
        if DYN in kopf or _hat_joker(kopf):
            raise Sperre("befehl_unklar")
        name = _name(kopf)
        argumente = woerter[1:]
        if name == "cp" and argumente:
            self._schreibziel_sicherung(argumente[-1])
        for wort in argumente:
            if FORCE.fullmatch(wort):
                raise Sperre("force")
            self.lesen(wort)
        if self.voll:  # U17u (k3): in der vollen Stab-Sitzung frei nur die Netzprogramme aus VERBOTEN (die Sandbox regelt ihr Netz)
            if name in VOLL_PUSH:
                raise Sperre("git_push")
            if name in VOLL_VERBOTEN or (name in VERBOTEN_LINUX and _linux()):
                raise Sperre(f"verboten_{name}")
        elif name in VERBOTEN or (name in VERBOTEN_LINUX and _linux()):
            raise Sperre(f"verboten_{name}")
        if name in UNBESTIMMBAR:
            raise Sperre(f"nicht_pruefbar_{name}")
        # S-909, FR-366 (B1): Glob-Optionen der Shell (extglob, zsh-Optionen) lassen ein Wort wie `CLAUDE.m@(d)` auf eine gesperrte Datei erweitern; der Zerleger
        # trennt aber an `(` und sähe nur `CLAUDE.m@`. Fail-closed: `shopt` nur mit -p/-q/-u, `setopt` nie, `set` nie mit einer Option, die "glob" nennt.
        if name == "shopt" and any(not re.fullmatch(r"-[pqu]+", w) for w in argumente if w.startswith("-")):
            raise Sperre("glob_option")
        if name in ("setopt", "unsetopt", "emulate") or (name == "set" and any("glob" in w.casefold() for w in argumente)):
            raise Sperre("glob_option")
        # U8 (Umzug WSL): jede Endung .exe am rohen Kopf (`_name` schneidet sie ab); erst die Endung, dann die Weiche. Nach VERBOTEN und UNBESTIMMBAR, damit
        # `curl.exe`, `powershell.exe` und `cmd.exe` ihre Regel behalten. U8F: vor dem Firma-Zweig, sonst endete `cli.py.exe` dort ohne Sperre; unter linux/wsl
        # sperren `firma.exe`, `firma.cmd.exe` und `cli.py.exe` als `windows_programm`, unter macos bleibt der Firma-Zweig unverändert.
        if kopf.replace("\\", "/").rsplit("/", 1)[-1].casefold().lstrip("=").endswith(".exe") and _linux():
            raise Sperre("windows_programm")
        if name in FIRMA_NAMEN:
            self._firma(argumente)  # zuerst: Seine Sperren behalten ihre Regel.
            if name in FIRMA_DATEIEN:
                self._firma_datei(kopf)
            return None
        if name in ORDNER_WECHSLER:
            self.ordner_gewechselt = True  # nur ein Merker: Die Prüfungen unten gelten wie bisher.
        if name in WRAPPER or (name in WRAPPER_LINUX and _linux()):
            return self._wrapper(name, argumente)
        if name in SHELLS or name == "eval":
            return self._shell(name, argumente)
        if INTERPRETER.fullmatch(name):
            return self._interpreter(kopf, argumente)
        if name == "git":
            return self._git(argumente)
        if name in ("cd", "pushd"):
            return self._cd(argumente)
        if name in EXPORT_ARTIG:
            self._export(argumente)
        if name in ("npm", "yarn", "pnpm") and "publish" in argumente:
            raise Sperre("npm_publish")
        if name in ("docker", "podman") and "push" in argumente:
            raise Sperre("docker_push")
        if re.fullmatch(r"pip[\d.]*", name) or name in ("uv", "pipx"):
            self._pip(kopf, argumente)
        if name == "find":
            self._find(argumente)
        if name in ("awk", "gawk", "mawk", "nawk") and any(re.search(r"system|getline|\||>", w) for w in argumente if not w.startswith("-")):
            raise Sperre("inline_code")
        if name == "rm":
            self._rm(argumente)
        if name in ("rm", "cp"):
            self._im_arbeitsbaum(name, argumente)
        if name in LESEN_MUSS_KLAR_SEIN and any(DYN in w for w in argumente):
            raise Sperre("leseziel_unklar")
        if name == "rsync" and any(RSYNC_FERN.match(w) for w in argumente if not w.startswith("-")):
            raise Sperre("rsync_netz")
        if self.voll and "/" in kopf.replace("\\", "/"):  # U17u (k3): eine gestartete Datei (`x.sh`, `werkstatt/w/x.py`) liest der Guard mit
            self._skript(kopf, "start")
        self._suche_pruefen(name, argumente)
        self._schreiben_pruefen(name, argumente)

    def _schreiben_pruefen(self, name, argumente):
        """Wer nicht als Leser bekannt ist, gilt für seine Pfadargumente als Schreiber."""
        if name in LESER:
            return
        if self.cwd is None and kern.ist_architekt(self.ich["id"]):
            raise Sperre("schreibziel_unklar")  # Prüfung zu Eintrag 052: `cd w*/S-1/x && git commit -am x` schriebe in einen Ordner, den der Guard nicht kennt.
        relativ = self._relativ(self._aufloesen(self.cwd)) if self.cwd else None
        if any(self._liegt_in(relativ, bereich) for bereich in SCHREIBSCHUTZ):
            raise Sperre("schreiben_" + (relativ[0] if relativ else "").lstrip("."))
        self._werkstatt_fremd(relativ)
        if self.cwd and self._in_git(self._aufloesen(self.cwd)):
            raise Sperre("schreiben_git")
        if self.cwd and self._in_ablage(self._aufloesen(self.cwd)):
            raise Sperre("schreiben_ablage_go")
        ziele = [w for w in argumente if not w.startswith("-") or "=" in w]
        if name in NUR_ZIEL_SCHREIBT and ziele:
            ziele = ziele[-1:] + [argumente[i + 1] for i, w in enumerate(argumente[:-1]) if w in ("-t", "--target-directory")]
        # U17v (k3): Ziele merken, außer bei Befehlen, die den Inhalt nicht ändern; ein nur vorsorglich gelesener Befehl zählt nur als bekannter Schreiber.
        merken = name not in SKRIPT_INHALT_BLEIBT and not self.ohne_merken and (not self.vermutet or name in SKRIPT_SCHREIBER)
        for wort in ziele:
            for kandidat in self._kandidaten(wort):
                self.schreiben(kandidat, merken)

    def _suche_pruefen(self, name, argumente):
        option = REKURSIV_OPTION.get(name)
        rekursiv = name in REKURSIV_IMMER or (option and any(re.fullmatch(f"-[a-zA-Z]*[{option}][a-zA-Z]*|--recursive", w) for w in argumente))
        if not rekursiv:
            return
        if name == "find":  # Hinter der ersten Option stehen Ausdrücke, keine Pfade.
            argumente = argumente[:next((i for i, w in enumerate(argumente) if w.startswith("-")), len(argumente))]
        pfade = [w for w in argumente if not w.startswith("-") and DYN not in w]
        for wort in pfade:
            self.suche(wort)
        if self.cwd and not any(os.path.exists(os.path.join(self.cwd, w)) for w in pfade):
            self.suche(self.cwd)

    def _wrapper(self, name, argumente):
        """Der eigentliche Befehl kann hinter beliebigen Optionen stehen. Also wird jede Fortsetzung geprüft wie ein eigener Befehl."""
        if name in UMGEBUNG_LEEREN:
            self._umgebung(name, argumente)
        for wort in argumente:
            treffer = ZUWEISUNG.fullmatch(wort)
            if treffer and treffer.group(1).startswith("COASE_"):
                raise Sperre("coase_zuweisung")
            if treffer and treffer.group(1) in AGENT_VARIABLEN:
                raise Sperre("agent_umgebung")
            if treffer and treffer.group(1).upper().startswith("GIT_"):
                raise Sperre("git_umgebung")
            if treffer and treffer.group(1).upper() in ("BASHOPTS", "SHELLOPTS"):
                raise Sperre("glob_option")  # S-909, FR-370 (B1)
            if wort.startswith("COASE_"):
                raise Sperre("coase_zuweisung")
        if name in WRAPPER_LINUX:
            self._linux_wrapper(argumente)
        erstes = next((w for w in argumente if not w.startswith("-") and not ZUWEISUNG.fullmatch(w) and not re.fullmatch(r"[\d.]+[smhd]?", w)), None)
        if erstes is not None and (DYN in erstes or _hat_joker(erstes)) and name != "xargs":
            raise Sperre("befehl_unklar")
        if name in ("xargs", "parallel") and any(_name(w) in SHELLS or _name(w) == "eval" for w in argumente):
            raise Sperre("code_aus_stdin")
        erste_stelle = argumente.index(erstes) if erstes is not None else -1
        for i, wort in enumerate(argumente):
            if wort.startswith("-") or ZUWEISUNG.fullmatch(wort) or DYN in wort or _hat_joker(wort):
                continue
            if " " in wort:
                self.zeile(wort)  # `env -S "curl x"`, `watch "curl x"`
            elif name in ("xargs", "parallel") and _name(wort) == "git":
                # sicherheit-b-1: xargs hängt Wörter erst zur Laufzeit an (`printf -- -O… | xargs git grep x`); sie gelten als von der Shell bestimmt.
                self._tiefer(lambda rest=argumente[i:]: self.einfacher_befehl([*rest, DYN]))
            else:
                self._tiefer(lambda rest=argumente[i:], vermutung=int(i != erste_stelle): self._vermutet(vermutung, rest))
        if name == "systemd-run":
            # U8 (Umzug WSL), Annahme: ohne `--scope` startet der Dienstmanager den Befehl, außerhalb der Elternkette und ohne die Umgebung des Agenten;
            # `kern.mensch_pruefen` sähe keinen Agenten mehr (wie `env -i`, 048). Keine Ausnahme für `--scope`: Kein Ablauf eines Agenten braucht ihn.
            raise Sperre("agent_umgebung")

    def _linux_wrapper(self, argumente):
        """U8 (Umzug WSL), nur unter linux/wsl: Linux-Wrapper setzen Umgebung und Arbeitsordner auch in Optionen (`--setenv=…`, `-E…`, `--chdir`, Annahme).
        Darum gilt jedes Wort als Teilwort, und der Ordner gilt als gewechselt. Was so mehr gesperrt wird als nötig, ist hingenommen."""
        self.ordner_gewechselt = True
        for wort in argumente:
            if "COASE_" in wort:
                raise Sperre("coase_zuweisung")
            if any(v in wort for v in AGENT_VARIABLEN):
                raise Sperre("agent_umgebung")
            if "GIT_" in wort.upper():
                raise Sperre("git_umgebung")
            schluessel = wort.partition("=")[0].casefold()
            if any(schluessel.startswith(anfang) and option.startswith(schluessel) for option, anfang in UMGEBUNG_LEEREN_LINUX.items()):
                raise Sperre("agent_umgebung")

    def _tiefer(self, aufruf):
        self.tiefe += 1
        if self.tiefe > MAX_TIEFE:
            raise Unlesbar("zu_tief")
        try:
            aufruf()
        finally:
            self.tiefe -= 1

    def _vermutet(self, vermutung, woerter):
        """U17u (k3): `einfacher_befehl` für ein Wort hinter einem Wrapper; mit `vermutung` ist es nicht das erste Wort nach den Optionen, also nur vorsorglich
        als Befehl gelesen (`vermutet`, `_skript`). Alle anderen Prüfungen gelten wie bisher."""
        self.vermutet += vermutung
        try:
            self.einfacher_befehl(woerter)
        finally:
            self.vermutet -= vermutung

    def _skript(self, wort, art):
        """U17u (k3): nur in der vollen Stab-Sitzung. Liest eine Datei, die Bash startet, und prüft ihren Inhalt: `art` shell (`bash x.sh`) wie eine
        Befehlszeile (`zeile`, in einem eigenen Ordner und eigenen Variablen wie in der Shell), `art` code (`python3 x.py`, jeder Interpreter) auf
        SKRIPT_MARKEN (Regel `skript_git_push`, `skript_verboten_<name>`), `art` start (`x.sh` mit Pfad) nach der ersten Zeile `#!`: ein Shell-Programm oder keine
        Zeile wie shell, sonst wie code; eine Datei mit Nullbyte am Anfang ist ein Programm und bleibt ungelesen. Nicht bestimmbar, fehlend, unlesbar oder
        länger als MAX_LAENGE heißt `skript_unklar` (fail-closed); bei einem nur vorsorglich gelesenen Wort (`vermutet`) zählt nur eine ausführbare Datei.
        Jede Datei einmal je Aufruf (`skripte`). Die Startdateien der Firma (`FIRMA_NAMEN`) prüft `_firma` als Tor.
        U17v: Ein Skript mit `#!` oder Endung aus SKRIPT_ENDUNGEN bleibt mit Nullbyte ein Skript und startet nicht (`skript_nullbyte`, k2); ein Skript, auf
        das dieselbe Zeile schreibt, startet nicht (`skript_in_der_zeile_geschrieben`, k3; am Ende der Zeile noch einmal in `_bash`). Die Prüfung bleibt
        eine Hürde nach bestem Bemühen; die tragende Schranke gegen Push, gh und ssh ist die Sandbox ohne Anmeldedaten (OFFEN U17u-2)."""
        if _name(wort) in FIRMA_NAMEN:
            return
        if DYN in wort or _hat_joker(wort) or not wort:
            raise Sperre("skript_unklar")
        self.lesen(wort)  # Geheimes und Verdecktes liest der Guard auch für die Prüfung nicht
        pfad = self.variablen["HOME"] + wort[1:] if wort == "~" or wort.startswith("~/") else wort
        if not os.path.isabs(pfad):
            if self.cwd is None:
                raise Sperre("skript_unklar")
            pfad = os.path.join(self.cwd, pfad)
        echt = os.path.realpath(pfad)
        if self.vermutet and not (os.path.isfile(echt) and (art != "start" or os.access(echt, os.X_OK))):
            return  # ein Argument, keine gestartete Datei
        # U17v (k3): Schreibt dieselbe Zeile auf das Skript (Umleitung, cp, mv, tee, sed -i, …), liest der Guard einen Inhalt, der beim Start nicht mehr gilt.
        if self._in_der_zeile_geschrieben(echt):
            raise Sperre("skript_in_der_zeile_geschrieben")
        self.gestartet.add(echt.casefold())
        if echt in self.skripte:
            return
        self.skripte.add(echt)
        try:
            with open(echt, "rb") as datei:
                roh = datei.read(MAX_LAENGE + 1)
        except OSError:
            raise Sperre("skript_unklar") from None
        # U17v (k2): Ein Skript (Zeile `#!`, Endung aus SKRIPT_ENDUNGEN oder mit einer Shell gestartet) bleibt ein Skript, auch mit Nullbyte; mit Nullbyte
        # startet der Guard es nicht (fail-closed). Nur eine Datei ohne beides mit Nullbyte am Anfang ist ein Programm und bleibt ungelesen.
        skript = art == "shell" or roh.startswith(b"#!") or any(n.casefold().endswith(SKRIPT_ENDUNGEN) for n in (wort, echt))
        if skript and b"\0" in roh:
            raise Sperre("skript_nullbyte")
        if art == "start" and b"\0" in roh[:SKRIPT_BINAER]:
            return
        if len(roh) > MAX_LAENGE:
            raise Sperre("skript_unklar")
        text = roh.decode("utf-8", errors="replace")
        if art == "start":
            zeile = text.split("\n", 1)[0]
            art = "shell"
            if zeile.startswith("#!"):
                woerter = zeile[2:].split()
                programm = _name(woerter[0]) if woerter else ""
                if programm == "env":
                    programm = next((_name(w) for w in woerter[1:] if not w.startswith("-") and not ZUWEISUNG.fullmatch(w)), "")
                art = "shell" if programm in SHELLS else "code"
        if art == "shell":
            ordner, variablen = self.cwd, dict(self.variablen)
            try:
                self.zeile(text)
            finally:
                self.cwd, self.variablen = ordner, variablen
            return
        for muster, regel in SKRIPT_MARKEN:
            treffer = muster.search(text)
            if treffer:
                raise Sperre("skript_" + (regel or f"verboten_{treffer.group(1).casefold()}"))

    def _shell(self, name, argumente):
        if name == "eval":
            if any(DYN in w for w in argumente):
                raise Sperre("inline_code_unklar")
            return self.zeile(" ".join(argumente))
        for i, wort in enumerate(argumente):
            # S-909, FR-370 (B1): -O/+O/-o (auch gebündelt wie -eO) schalten Shell-Optionen ein; vor dem Skript oder -c an einer Shell gesperrt.
            if name in SHELLS and (wort in ("-O", "+O", "-o", "+o") or re.fullmatch(r"[-+][a-zA-Z]*[Oo]", wort)):
                raise Sperre("glob_option")
            if re.fullmatch(r"-[a-zA-Z]*c[a-zA-Z]*", wort):
                code =argumente[i + 1] if i + 1 < len(argumente) else ""
                if DYN in code or not code:
                    raise Sperre("inline_code_unklar")
                return self.zeile(code)
        if not [w for w in argumente if not w.startswith("-")]:
            raise Sperre("code_aus_stdin")
        if self.voll:  # U17u (k3): das Skript liest der Guard mit
            self._skript(next(w for w in argumente if not w.startswith("-")), "shell")
        return self._wrapper_argumente(name, argumente)

    def _wrapper_argumente(self, name, argumente):
        """U17v (k3): `_wrapper` für die Wörter nach einer Shell oder einem Interpreter; das sind Skript und Argumente, ihre Pfade zählen nicht als
        Schreibziele dieser Zeile (`ohne_merken`). Alle anderen Prüfungen gelten wie bisher."""
        self.ohne_merken += 1
        try:
            return self._wrapper(name, argumente)
        finally:
            self.ohne_merken -= 1

    def _interpreter(self, kopf, argumente):
        python = re.fullmatch(r"(python|pypy)[\d.]*", _name(kopf))  # Prüfung zu 048: `-mcli`, `-W ignore -m cli` nur bei Python; `perl -mstrict` bleibt, wie es war
        i = 0
        while i < len(argumente):
            wort = argumente[i]
            if wort == "-" or INLINE_OPTION.fullmatch(wort):
                raise Sperre("inline_code")
            treffer = MODUL_OPTION.fullmatch(wort) if wort == "-m" or python else None
            if treffer:
                modul, rest = (treffer.group(1), argumente[i + 1:]) if treffer.group(1) else (argumente[i + 1] if i + 1 < len(argumente) else "", argumente[i + 2:])
                return self._modul(kopf, modul, rest)
            if not wort.startswith("-"):
                if self.voll:  # U17u (k3): das Skript liest der Guard mit; `cli.py` bleibt das Tor `./firma` (`_wrapper` → `_firma`)
                    self._interpreter_skript(python, argumente, i)
                return self._wrapper_argumente(_name(kopf), argumente)
            if self.voll and not python and wort.split("=", 1)[0] in CODE_OPTIONEN:
                # U17v (k4): `node --require x.js y.js`: Der Wert lädt Code und ist nicht das Skript; er wird gelesen, wenn er eine Datei ist.
                wert = wort.split("=", 1)[1] if "=" in wort else (argumente[i + 1] if i + 1 < len(argumente) else "")
                self._vermutet_code(wert)
                i += 1 if "=" in wort else 2
                continue
            i += 2 if python and (PYTHON_OPTION_MIT_WERT.fullmatch(wort) or wort == "--check-hash-based-pycs") else 1
        raise Sperre("code_aus_stdin")

    def _vermutet_code(self, wort):
        """U17v (k4): liest `wort` wie ein Skript (`code`), aber nur, wenn es eine Datei ist (`vermutet`)."""
        if not wort:
            raise Sperre("skript_unklar")
        self.vermutet += 1
        try:
            self._skript(wort, "code")
        finally:
            self.vermutet -= 1

    def _interpreter_skript(self, python, argumente, i):
        """U17v (k4): das Skript eines Interpreters in der vollen Stab-Sitzung. Bei Python kennt der Guard jede Option mit Wert (`-W`, `-X`,
        `--check-hash-based-pycs`), sonst nicht: Steht vor dem ersten Wort ohne `-` eine Option ohne `=`, kann es ihr Wert sein (`node --title x y.js`). Dann
        liest der Guard es, wenn es eine Datei ist, und dazu das nächste Wort ohne `-` (als Datei; ist das erste keine Datei, muss das nächste lesbar sein),
        und Code im Befehl (`-e`, `-`) zwischen beiden sperrt wie vor dem Skript."""
        kandidat = argumente[i]
        vorher = argumente[i - 1] if i else ""
        if python or not vorher.startswith("-") or "=" in vorher:
            return self._skript(kandidat, "code")
        j = next((k for k in range(i + 1, len(argumente)) if not argumente[k].startswith("-")), None)
        if any(w == "-" or INLINE_OPTION.fullmatch(w) for w in argumente[i + 1:j]):
            raise Sperre("inline_code")
        pfad = self._skript_pfad(kandidat)
        if pfad is not None and os.path.isfile(pfad):
            self._skript(kandidat, "code")
            if j is not None:
                self._vermutet_code(argumente[j])
        elif j is not None:
            self._skript(argumente[j], "code")
        else:
            self._skript(kandidat, "code")

    def _skript_pfad(self, wort):
        """U17v (k4): absoluter, aufgelöster Pfad eines Skriptworts wie in `_skript`; None, wenn nicht bestimmbar."""
        if DYN in wort or _hat_joker(wort) or not wort:
            return None
        pfad = self.variablen["HOME"] + wort[1:] if wort == "~" or wort.startswith("~/") else wort
        if not os.path.isabs(pfad):
            if self.cwd is None:
                return None
            pfad = os.path.join(self.cwd, pfad)
        return os.path.realpath(pfad)

    def _modul(self, kopf, modul, rest):
        """`python3 -m <modul>`. Prüfung zu 048: Das Modul `cli` ist `./firma`, auch als `geruest.plattformen.cli` oder hinter `-m runpy`; sonst bliebe
        `PYTHONPATH=geruest/plattformen python3 -m cli verwerfen …` am Guard vorbei."""
        if DYN in modul or not modul:
            raise Sperre("befehl_unklar")
        if modul.startswith("pip"):
            self._pip(kopf, [modul, *rest])
        letzter = modul.rsplit(".", 1)[-1].casefold()
        if letzter == "runpy" and rest:
            return self._modul(kopf, rest[0], rest[1:])
        if letzter in FIRMA_NAMEN or f"{letzter}.py" in FIRMA_NAMEN:
            return self._firma(rest)
        return None

    def _umgebung(self, name, argumente):
        """Prüfung zu 048: `env -i`, `env -` und `exec -c` leeren die Umgebung, `env -u` nimmt eine Variable heraus. Danach sähe `kern.mensch_pruefen` keinen Agenten mehr.
        Gelesen wird nur bis zum Befehl, `env grep -i x` bleibt frei."""
        leeren, mit_wert = UMGEBUNG_LEEREN[name]
        i = 0
        while i < len(argumente):
            wort = argumente[i]
            i += 1
            if ZUWEISUNG.fullmatch(wort):
                continue
            if not wort.startswith("-"):
                return  # der Befehl
            if name == "env" and wort == "-":
                raise Sperre("agent_umgebung")
            if wort.startswith("--"):
                schluessel, gleich, wert = wort.partition("=")
                if name == "env" and schluessel.startswith("--ignore-e") and "--ignore-environment".startswith(schluessel):
                    raise Sperre("agent_umgebung")
                lang = next((o for o in ("--unset", "--chdir", "--split-string") if len(schluessel) > 2 and o.startswith(schluessel)), None) if name == "env" else None
                if lang == "--chdir":
                    self.ordner_gewechselt = True
                if lang:
                    wert = wert if gleich else (argumente[i] if i < len(argumente) else "")
                    i += 0 if gleich else 1
                    if lang == "--unset":
                        self._variable(wert)
                    elif lang == "--split-string":
                        return self._umgebung(name, wert.split() + argumente[i:])  # wie `-S`
                continue
            for j, zeichen in enumerate(wort[1:], start=2):  # gebündelt: -vi, -iuFOO, -u FOO
                if zeichen in leeren:
                    raise Sperre("agent_umgebung")
                if zeichen in mit_wert:
                    wert = wort[j:] or (argumente[i] if i < len(argumente) else "")
                    i += 0 if wort[j:] else 1
                    if name == "env" and zeichen == "C":
                        self.ordner_gewechselt = True
                    if zeichen == "u":
                        self._variable(wert)
                    elif zeichen == "S":
                        return self._umgebung(name, wert.split() + argumente[i:])  # `env -S '-i ls'`
                    break

    @staticmethod
    def _variable(name):
        if name.startswith("COASE_"):
            raise Sperre("coase_zuweisung")
        if name in AGENT_VARIABLEN:
            raise Sperre("agent_umgebung")

    def _pip(self, kopf, argumente):
        if "install" in argumente and not {".venv", "venv"} & set(self._teile(kopf.replace("\\", "/"))):
            raise Sperre("pip_install_ohne_venv")

    def _push_ziel_pruefen(self, optionen, push_argumente=()):
        """Vor dem Push des Architekten: Der Klon darf keinen Hook und keine Konfiguration tragen, die Code ausführt oder das Ziel umlenkt.
        Der Push läuft außerhalb der Sandbox (excludedCommands), ein Hook darin liefe mit den Rechten des Menschen."""
        if any(str(name).upper().startswith("GIT_") for name in self.variablen):
            raise Sperre("git_push_umgelenkt")
        ordner = self.cwd
        for j, option in enumerate(optionen):
            if option in ("--git-dir", "--work-tree", "--exec-path") or option.startswith(("--git-dir=", "--work-tree=", "--exec-path=")):
                raise Sperre("git_push_umgelenkt")
            if option == "-C" and j + 1 < len(optionen):
                ziel = optionen[j + 1]
                if DYN in ziel or _hat_joker(ziel):
                    raise Sperre("befehl_unklar")
                ordner = os.path.join(ordner, ziel)
        gitdir = None
        for kandidat in [Path(ordner).resolve(), *Path(ordner).resolve().parents]:
            if (kandidat / ".git").exists():
                gitdir = kandidat / ".git"
                break
        if gitdir is None:
            return  # Kein Klon: Git scheitert selbst.
        if any(o.startswith("--recurse-submodules") for o in push_argumente):
            raise Sperre("git_push_mit_submodulen")
        if any(o.startswith(("--receive-pack", "--exec", "--repo")) for o in push_argumente):
            raise Sperre("git_push_umgelenkt")
        ziele = []
        j = 0
        while j < len(push_argumente):
            wort = push_argumente[j]
            if wort in ("-o", "--push-option"):
                j += 2
                continue
            if not wort.startswith("-"):
                ziele.append(wort)
            j += 1
        try:
            if gitdir.is_file():
                verweis = gitdir.read_text(encoding="utf-8").strip()
                if not verweis.startswith("gitdir:"):
                    raise Sperre("git_push_klon_unklar")
                gitdir = (gitdir.parent / verweis[len("gitdir:"):].strip()).resolve()
                if not gitdir.is_dir():
                    raise Sperre("git_push_klon_unklar")  # S-921: Der Verweis führt ins Leere, es gibt nichts zu prüfen
            gemeinsam = (gitdir / (gitdir / "commondir").read_text(encoding="utf-8").strip()).resolve() if (gitdir / "commondir").is_file() else gitdir
            if (gemeinsam / "modules").exists():
                raise Sperre("git_push_mit_submodulen")  # Untermodule haben eigene Hooks, ein Push kann sie mitnehmen.
            for hooks in {gitdir / "hooks", gemeinsam / "hooks"}:
                if hooks.is_dir():
                    for eintrag in hooks.iterdir():
                        if eintrag.name.casefold() in GIT_HOOKS:
                            raise Sperre(f"git_hook_im_klon:{eintrag.name[:40]}")
            remotes = {}
            for datei in {gemeinsam / "config", gitdir / "config", gitdir / "config.worktree"}:
                if datei.is_file():
                    befund = git_konfig_gefaehrlich(datei.read_text(encoding="utf-8", errors="replace"), remotes)
                    if befund:
                        raise Sperre(f"git_konfiguration_im_klon:{befund[:60]}")
        except (OSError, ValueError):  # S-921: auch eine Datei, die kein UTF-8 ist (UnicodeDecodeError)
            raise Sperre("git_push_klon_unklar")
        if ziele:
            ziel = ziele[0]
            if DYN in ziel or _hat_joker(ziel):
                raise Sperre("befehl_unklar")
            if ziel in remotes:
                self.push_ziel = remotes[ziel]
            elif GIT_NETZ_ZIEL.fullmatch(ziel):
                self.push_ziel = ziel
            else:
                raise Sperre("git_push_ziel_kein_netz")  # Pfad oder unbekannter Name: Die Hooks des Ziels liefen lokal.
        else:
            self.push_ziel = ", ".join(sorted(set(remotes.values()))) or "unbekannt"

    def _git(self, argumente):
        i = 0
        ordner_c = []
        while i < len(argumente) and argumente[i].startswith("-"):
            option = argumente[i]
            if option == "-C" and i + 1 < len(argumente):
                ordner_c.append(argumente[i + 1])
            # sicherheit-b-5 (Nebenbefund): Ein Wert, den erst die Shell bestimmt (`-c $X`, `-c "$(cat f)"`), ist ungeprüft wie `--config-env` (fail-closed).
            if option == "-c" and i + 1 < len(argumente) and (DYN in argumente[i + 1] or argumente[i + 1].casefold().startswith(GIT_C_VERBOTEN)):
                raise Sperre("git_konfiguration")
            if (option.startswith("-c") and len(option) > 2 and (DYN in option or option[2:].casefold().startswith(GIT_C_VERBOTEN))) or option.startswith("--config-env"):
                raise Sperre("git_konfiguration")  # `-ccore.hooksPath=x`; `--config-env` holt den Wert aus der Umgebung, ungeprüft.
            # sicherheit-b-1: auch `--attr-source <baum>`, sonst hielte der Guard den Baum für den Unterbefehl (`git --attr-source HEAD grep -O…`).
            i += 2 if option in ("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--super-prefix", "--config-env", "--attr-source") else 1
        unter = argumente[i] if i < len(argumente) else ""
        if DYN in unter or _hat_joker(unter):
            raise Sperre("befehl_unklar")
        unter = unter.casefold()
        if unter == "push":
            # S-690 (Z-38 A-k5, „Der Guard verweigert dem Architekten und jedem Agenten zusätzlich: push“): kein Push mehr, auch nicht der interaktive des
            # Architekten nach Rückfrage. Dort nennt die Weigerung weiter zuerst einen Befund am Klon (`_push_ziel_pruefen`), sonst `git_push`.
            if kern.ist_architekt(self.ich["id"]) and not os.environ.get("COASE_RUN"):
                self._push_ziel_pruefen(argumente[:i], argumente[i + 1:])
            raise Sperre("git_push")
        if unter in GIT_PUSH_UEBER_ZUSATZ and any(w.casefold() in GIT_PUSH_UEBER_ZUSATZ[unter] for w in argumente[i + 1:]):
            raise Sperre("git_push")
        if unter in ("send-email", "request-pull"):
            raise Sperre("git_push")
        if unter in GIT_NETZ:
            if kern.ist_architekt(self.ich["id"]) and not os.environ.get("COASE_RUN"):
                self.rueckfrage = True
                return
            raise Sperre("git_netz")
        if unter == "config":
            rest = argumente[i + 1:]
            if not self._git_config_liest(rest) and any(w.casefold().startswith(GIT_C_VERBOTEN) for w in rest):
                raise Sperre("git_konfiguration")
        if self._git_startet_programm(unter, argumente[i + 1:]):
            raise Sperre("git_startet_programm")  # sicherheit-b-1 und b-5: vor dem frühen Rücksprung für `GIT_LESEN`, für jede Rolle und an jedem Ort
        if any(w.startswith(("--git-dir", "--work-tree")) for w in argumente[:i]):
            raise Sperre("git_pfad_option")  # Prüfung zu 042: Pfade relativ zu `-C` sähe der Guard falsch; ein Agent braucht beides nicht.
        if unter in GIT_REFS_GESPERRT and not (unter in ("symbolic-ref", "reflog") and self._git_ref_lesen(unter, argumente[i + 1:])):
            raise Sperre("git_ref")
        if unter == "branch" and any(w in GIT_BRANCH_SCHREIBEN or w.startswith(("--set-upstream-to=", "--force=")) for w in argumente[i + 1:]):
            raise Sperre("git_ref")
        if unter == "worktree" and any(w in ("-B", "-f", "--force", "--ignore-other-worktrees") or w.startswith("--force=") for w in argumente[i + 1:]):
            raise Sperre("git_ref")  # `worktree add -B main` setzte den Hauptzweig um; ein neuer Zweig mit `-b` bleibt erlaubt.
        if unter in ("checkout", "switch") and any(w in GIT_CHECKOUT_GESPERRT or (w.startswith("-") and not w.startswith("--") and len(w) > 2 and set(w[1:]) & {"B", "C"}) for w in argumente[i + 1:]):
            raise Sperre("git_ref")
        if unter in GIT_LESEN and not any(w == "--output" or w.startswith("--output=") for w in argumente[i + 1:]):
            return  # `diff`, `log` und `show` schreiben mit `--output` in eine Datei (Prüfung zu Eintrag 052).
        # `archive -o<datei>`, `format-patch -o<ordner>`: ein angehängter Wert ist ein Schreibziel wie der getrennte.
        argumente = argumente[:i + 1] + [x for w in argumente[i + 1:] for x in (["-o", w[2:]] if re.fullmatch(r"-o.+", w) else [w])]
        rest = argumente[:i] + argumente[i + 1:]
        unter_rest = argumente[i + 1:]
        if unter == "commit":  # Die Nachricht ist Text, kein Pfad.
            rest = [w for j, w in enumerate(rest) if not w.startswith("--message=") and not (j and re.fullmatch(r"-[a-zA-Z]*m|--message", rest[j - 1]))]
            unter_rest = [w for j, w in enumerate(unter_rest) if not w.startswith("--message=") and not (j and re.fullmatch(r"-[a-zA-Z]*m|--message", unter_rest[j - 1]))]
        self._schreiben_pruefen("git", rest)
        if ordner_c:
            self._im_git_ordner(ordner_c, unter_rest)
        if self._git_in_werkstatt(ordner_c) and not self._git_liest(unter, argumente[i + 1:]):
            raise Sperre("git_schreiben_ueber_werkzeug")

    def _git_in_werkstatt(self, werte):
        """B4: Liegt der Ordner, in dem git arbeitet (Arbeitsordner, dann jedes `-C` relativ zum vorigen, wie in `_im_git_ordner`), in `werkstatt/`? Ist er
        nicht bestimmbar (Variable), gilt er als dort (fail-closed). Der Architekt in `werkstatt/architekt/` zählt nicht."""
        ordner = self.cwd
        for wert in werte:
            if wert == "~" or wert.startswith("~/"):
                wert = self.variablen["HOME"] + wert[1:]
            ordner = None if DYN in wert or (ordner is None and not os.path.isabs(wert)) else os.path.normpath(os.path.join(ordner or "", wert))
        if ordner is None:
            return True
        relativ = self._relativ(self._aufloesen(ordner))
        if not self._liegt_in(relativ, ("werkstatt",)):
            return False
        return not (kern.ist_architekt(self.ich["id"]) and len(relativ) > 1 and relativ[1] == "architekt")

    @staticmethod
    def _git_liest(unter, rest):
        """B4: nur lesende Formen. `GIT_LESEN` ohne `--output` ist schon vorher erlaubt; hier die übrigen: ohne Unterbefehl (`git --version`), `config` lesend
        (wie oben), `branch` und `tag` ohne Namen oder mit `--list`, `symbolic-ref` und `reflog` (schreibende Formen sperrt vorher `git_ref`), `worktree list`,
        `stash list|show`, `notes list|show` und `GIT_LESEN_ZUSATZ`. Alles andere schreibt: add, commit, merge, reset, rebase, checkout, switch, restore, rm,
        mv, stash, tag, notes, gc, prune, repack, init, apply, am, cherry-pick, revert, update-index, read-tree, write-tree, commit-tree, hash-object -w, …"""
        werte = [w for w in rest if not w.startswith("-")]
        if not unter or unter in GIT_LESEN_ZUSATZ or unter in ("symbolic-ref", "reflog"):
            return True
        if unter == "config":
            return Pruefung._git_config_liest(rest)
        if unter in ("branch", "tag"):  # schreibende Schalter von branch sperrt vorher `git_ref`
            return not werte or bool({"--list", "-l"} & set(rest))
        return bool(werte) and werte[0] in GIT_LESEN_MIT_UNTERBEFEHL.get(unter, set())

    @staticmethod
    def _git_config_liest(rest):
        """`git config` nur lesend? Für die Sperre schreibender Schlüssel (`git_konfiguration`) und für `_git_liest` (B4), an einer Stelle. Schreibend:
        eine Option aus `GIT_CONFIG_SCHREIBEN` oder eine Abkürzung davon (git nimmt eindeutige Präfixe, `--ed`), eine gebündelte Kurzoption mit `e`
        (`-ze`), ein Unterbefehl der neuen Syntax aus `GIT_CONFIG_UNTERBEFEHLE_SCHREIBEN` als erster Wert (sicherheit-b-5, gleich wie viele Werte folgen),
        ein Wort, das erst die Shell bestimmt (fail-closed), oder mehr als ein Wert ohne lesende Option."""
        for wort in rest:
            if DYN in wort:
                return False
            if wort.startswith("--") and len(wort) > 2:
                name = wort.split("=", 1)[0]
                if any(o.startswith(name) for o in GIT_CONFIG_SCHREIBEN if o.startswith("--")):
                    return False
            elif wort.startswith("-") and "e" in wort[1:]:
                return False
        werte = [w for w in rest if not w.startswith("-")]
        if werte[:1] and werte[0] in GIT_CONFIG_UNTERBEFEHLE_SCHREIBEN:
            return False
        return bool(set(rest) & GIT_CONFIG_LESEN or werte[:1] in (["get"], ["list"]) or len(werte) <= 1)

    @staticmethod
    def _git_startet_programm(unter, rest):
        """sicherheit-b-1: `git grep -O`/`--open-files-in-pager` in jeder Form (`GIT_GREP_PROGRAMM`); sicherheit-b-5: `git cat-file --textconv`/`--filters`
        (`GIT_CAT_FILE_PROGRAMM`). Fail-closed: Ein Wort, das erst die Shell bestimmt, kann zur Option werden (auch durch Worttrennung) und sperrt; ein Wort
        mit Leerraum zählt Teil für Teil (eine ungequotete Variable trennt die Shell). Nach einem eigenständigen `--` stehen nur Pfade."""
        if unter not in ("grep", "cat-file"):
            return False
        wert_folgt = False
        for wort in rest:
            if DYN in wort:
                return True
            if wort == "--" and not wert_folgt:
                return False
            for teil in wort.split() or [wort]:
                if wert_folgt:
                    wert_folgt = False
                    continue
                if teil.startswith("--") and len(teil) > 2:
                    name = teil[2:].split("=", 1)[0]
                    if unter == "grep" and GIT_GREP_PROGRAMM.startswith(name):
                        return True
                    if unter == "cat-file" and (GIT_CAT_FILE_PROGRAMM[0].startswith(name) or (GIT_CAT_FILE_PROGRAMM[1].startswith(name) and name != "filter")):
                        return True
                elif teil.startswith("-") and unter == "grep":
                    for stelle, zeichen in enumerate(teil[1:], 1):
                        if zeichen == "O":
                            return True
                        if zeichen in GIT_GREP_MIT_WERT:
                            wert_folgt = stelle == len(teil) - 1  # `-e` allein: das nächste Wort ist der Wert, `-eO`: der Rest
                            break
        return False

    def _im_git_ordner(self, werte, argumente):
        """Prüfung zu Eintrag 052: Git löst die Pfadwerte eines Unterbefehls (`checkout-index --prefix=`, `archive -o`, `diff --output=`, `worktree add <pfad>`)
        relativ zum Ordner nach allen `-C` auf, und jedes `-C` relativ zum vorigen. Also wird derselbe Befehl noch einmal mit diesem Ordner als Arbeitsordner
        geprüft: der Ordner selbst wie ein Arbeitsordner, jedes Pfadwort als Schreibziel. Ist der Ordner nicht bestimmbar (Variable), sperrt jedes relative
        Pfadwort mit `schreibziel_unklar`. Ein Joker im Ordner bleibt stehen, `_liegt_in` prüft ihn wie jeden Joker."""
        ordner = self.cwd
        for wert in werte:
            if wert == "~" or wert.startswith("~/"):
                wert = self.variablen["HOME"] + wert[1:]
            ordner = None if DYN in wert or (ordner is None and not os.path.isabs(wert)) else os.path.normpath(os.path.join(ordner or "", wert))
        alt = self.cwd
        self.cwd = ordner
        try:
            self._schreiben_pruefen("git", argumente)
        finally:
            self.cwd = alt

    @staticmethod
    def _git_ref_lesen(unter, rest):
        """`symbolic-ref HEAD` (ein Name, nur lesen) und `reflog`/`reflog show` lesen; alles andere schreibt einen Ref."""
        werte = [w for w in rest if not w.startswith("-")]
        if unter == "symbolic-ref":
            return len(werte) <= 1 and not {"-d", "--delete", "-m"} & set(rest)
        return not werte or werte[0] in ("show", "exists")

    def _firma_datei(self, kopf):
        """S-731 (D-426, FR-267 Rest 1): `./firma` verlässt die Sandbox (`profile.SANDBOX_AUSNAHMEN`), der Name allein sagt aber nicht, welche Datei läuft.
        Frei ist nur die Datei `<home>/firma` selbst (unter Windows `<home>/firma.cmd`), mit Pfad genannt: absolut oder relativ zum Ordner der Firma. Gesperrt
        mit `firma_pfad`: ohne Pfad (Suche im PATH), ein anderer Ordner, `..`, eine andere Schreibweise, ein Programmwort aus einer Variablen außer COASE_HOME
        und jeder Symlink, auch einer auf die richtige Datei: Der Starter nimmt seine Wurzel aus `dirname "$0"`. Checked by: tests/test_firma_pfad.py."""
        ordner, datei = os.path.split(kopf)
        relativ = not os.path.isabs(kopf)
        if self.kopf_aus_variable or DYN in kopf or not ordner or datei not in FIRMA_DATEIEN or ".." in Path(kopf).parts or (relativ and self.cwd is None):
            raise Sperre("firma_pfad")
        ordner = os.path.join(self.cwd, ordner) if relativ else ordner
        pfad = os.path.join(ordner, datei)
        if (os.path.normpath(ordner) not in self._firmenordner() or os.path.islink(pfad)
                or os.path.realpath(pfad) != os.path.join(os.path.realpath(self.home), datei)):
            raise Sperre("firma_pfad")
        self.firma_relativ = self.firma_relativ or relativ

    def _firmenordner(self):
        return {os.path.normpath(self.home), os.path.realpath(self.home)}

    def _cd(self, argumente):
        # S-731: Der Ordner steht nur nach `cd .` oder `cd <home>` sicher fest, ohne Option und ohne Wert aus einer Variablen.
        if self.woerter_aus_variable or len(argumente) != 1 or argumente[0] not in {".", *self._firmenordner()}:
            self.ordner_gewechselt = True
        ziele = [w for w in argumente if not w.startswith("-")]
        ziel = ziele[0] if ziele else "~"
        if ziel == "~" or ziel.startswith("~/"):
            ziel = self.variablen["HOME"] + ziel[1:]
        if DYN in ziel or _hat_joker(ziel) or ziel == "-" or (self.cwd is None and not os.path.isabs(ziel)):
            self.cwd = None
            self.variablen["PWD"] = DYN
        else:
            self.cwd = os.path.normpath(os.path.join(self.cwd or "", ziel))
            self.variablen["PWD"] = self.cwd

    def _export(self, argumente):
        for wort in argumente:
            if wort.startswith("COASE_"):
                raise Sperre("coase_zuweisung")
            if re.split(r"\+?=", wort, maxsplit=1)[0] in AGENT_VARIABLEN:  # Prüfung zu 048: `unset CLAUDECODE`, `export CLAUDECODE=`
                raise Sperre("agent_umgebung")
            if wort.upper().startswith("GIT_"):
                raise Sperre("git_umgebung")

    def _find(self, argumente):
        if "-delete" in argumente:
            pfade = [w for w in argumente[:argumente.index("-delete")] if not w.startswith("-")]
            for wort in pfade or ["."]:
                self.schreiben(wort)
        if {"-execdir", "-okdir"} & set(argumente):
            self.ordner_gewechselt = True  # S-731: läuft im Ordner des Fundes
        for i, wort in enumerate(argumente):
            if wort in ("-exec", "-execdir", "-ok", "-okdir") and i + 1 < len(argumente):
                rest = argumente[i + 1:]
                ende = next((j for j, w in enumerate(rest) if w in (";", "+")), len(rest))
                if ende and DYN not in rest[0]:
                    self.einfacher_befehl([w for w in rest[:ende] if w != "{}"])
                elif ende:
                    raise Sperre("befehl_unklar")

    def _rm(self, argumente):
        rekursiv = any(re.fullmatch(r"-[a-zA-Z]*[rR][a-zA-Z]*|--recursive", w) for w in argumente)
        if not rekursiv:
            return
        for wort in (w for w in argumente if not w.startswith("-")):
            relativ = self._relativ(self._aufloesen(wort))
            if relativ is None or len(relativ) < 2 or relativ[0] != "werkstatt":
                raise Sperre("rm_rf_ausserhalb_werkstatt")

    def _im_arbeitsbaum(self, name, argumente):
        """S-1060 (OPL-37, OPL-47 Weg 1): Im Lauf eines T-UT mit Code (Profil `umsetzung_code`) löschen `rm` und kopieren `cp` nur nach
        `werkstatt/<Story des Laufs>/` (`schreib_positivliste`, wie Write und Edit). Geschlossene Liste der Optionen: Alles andere (`-t`, `-l`, `-s`, `-r` bei cp)
        lenkt das Ziel um, legt Links an oder holt ganze Bäume. `cp` kopiert einzelne Dateien ohne Joker, nie eine Anweisungsdatei.
        FR-453 (FS-264): Kein Operand beginnt mit `-` (hinter `--` sähe ihn `_schreiben_pruefen` als Option) oder enthält `..` (`_aufloesen` kürzt `..` vor
        den Symlinks, die Shell nicht). S-1342 (ADR 152): Kein Wort beginnt mit `=`, auch nicht in Anführungszeichen. Jeder Operand von `rm` und jedes Ziel von `cp`, in einem Ordner je Quelle, muss zusätzlich `schreiben` bestehen
        (`.git`, Anweisungsdateien). `rm -r` löscht keinen Ordner, in dem solche Namen liegen (`_baum_pruefen`).
        Die ganze Zeile ist genau dieser eine Befehl (`ARBEITSBAUM_ZEILE`): Der Guard liest Wörter, Ordner und Variablen in Lesereihenfolge, die Shell nicht
        (Pipe, Unterschale, `&&`), und vorgeschaltete Befehle (`xargs`) hängen erst zur Laufzeit Operanden an.
        Checked by: tests/test_rechtepunkte_4_6.py."""
        if self.faehigkeit_probe or not (os.environ.get("COASE_RUN") or self.story_vorgabe is not None):
            return
        if kern.profil_von(self.ich, self.m) != "umsetzung_code":
            return
        if not ARBEITSBAUM_ZEILE.fullmatch(self.befehlszeile):
            raise Sperre("arbeitsbaum_zeile")
        if any(w.startswith("=") for w in argumente):  # S-1342 (ADR 152): `=name` ersetzt zsh durch einen Programmpfad außerhalb des Arbeitsbaums
            raise Sperre("arbeitsbaum_option")
        ende =argumente.index("--") if "--" in argumente else len(argumente)
        optionen = [w for w in argumente[:ende] if w.startswith("-")]
        operanden = [w for w in argumente[:ende] if not w.startswith("-")] + argumente[ende + 1:]
        erlaubt = r"-[fvrRd]+" if name == "rm" else r"-[pnv]+"
        if any(not re.fullmatch(erlaubt, w) for w in optionen):
            raise Sperre("arbeitsbaum_option")
        if any(w.startswith("-") for w in operanden):
            raise Sperre("arbeitsbaum_option")
        if any(".." in w.replace("\\", "/").split("/") for w in operanden):
            raise Sperre("schreibziel_unklar")
        if name == "rm":
            rekursiv = any("r" in w or "R" in w for w in optionen)
            for wort in operanden:
                self.schreib_positivliste(wort)
                self.schreiben(wort, False)
                pfad = os.path.join(self.cwd or "", wort)  # ohne cwd ist `wort` hier absolut, sonst sperrte schreib_positivliste
                if rekursiv and os.path.isdir(pfad) and not os.path.islink(pfad):  # `link/` ist kein Link: rm folgt ihm
                    self._baum_pruefen(pfad)
            return
        if len(operanden) < 2 or any(DYN in w or _hat_joker(w) for w in operanden):
            raise Sperre("schreibziel_unklar")
        if any(self._namenssperre(w.replace("\\", "/").split("/")) for w in operanden[:-1]):
            raise Sperre("schreiben_namenssperre")
        ziel = operanden[-1]
        ziele = [ziel]
        if os.path.isdir(os.path.join(self.cwd, ziel)):  # In einen Ordner: cp folgt einem Symlink, der dort schon unter dem Namen der Quelle liegt.
            ziele += [os.path.join(ziel, os.path.basename(quelle)) for quelle in operanden[:-1]]
        for wort in ziele:
            self.schreib_positivliste(wort)
            self.schreiben(wort, False)

    def _baum_pruefen(self, ordner):
        """S-1060 (FR-453 B3): `rm -r` nähme gesperrte Namen in jeder Tiefe mit. Symlinks folgt die Prüfung nicht (rm löscht nur den Link); ein Ordner,
        den sie nicht lesen kann, sperrt. Checked by: tests/test_rechtepunkte_4_6.py."""
        def unlesbar(_fehler):
            raise Sperre("schreibziel_unklar")

        for _, unterordner, dateien in os.walk(ordner, onerror=unlesbar, followlinks=False):
            namen = {n.casefold() for n in unterordner + dateien}
            if ".git" in namen:
                raise Sperre("schreiben_git")
            if namen & set(NAMENSSPERRE):
                raise Sperre("schreiben_namenssperre")

    def _stab_sitzung(self, unter, argumente):
        """VZ-1b (S-383): Aus der Stab-Sitzung des Gründers darf der Befehl durch, den sonst nur der Mensch im Terminal ausführt: dieselbe Prüfung wie im Kern
        (`kern.stab_sitzung_beleg`), dazu `--mensch gruender` und `--klausel` (1 bis `kern.KLAUSEL_MAX` Zeichen) am Befehl, ohne Wort, das erst die Shell bestimmt.
        Was bei Gruender im Terminal bleibt, steht nicht hier: Der Guard liest die Tabelle E-16 (`handlung_weg.zeile_fuer`, Spalte `stab_sitzung`; die Positivliste ist
        `handlung_weg.STAB_SITZUNG_JA`). Eine Zeile mit „nein“ (seit S-640 keine) sperrt, auch mit Befehl und Aktion (`unter.aktion`). Welche Handlung
        die Sitzung sonst ausführen darf, entscheidet danach `kern.mensch_pruefen` mit `handlung_weg.AUFRUFSTELLEN`. Checked by: tests/test_stab_sitzung.py (Guard)."""
        woerter = [w.casefold() for w in argumente if not w.startswith("-")]
        handlungen = {unter, *([f"{unter}.{woerter[1]}"] if len(woerter) > 1 and woerter[0] == unter else [])}
        for handlung in handlungen:
            zeile = handlung_weg.zeile_fuer(handlung)
            if zeile is not None and zeile["id"] not in handlung_weg.STAB_SITZUNG_JA:
                return False
        if any(DYN in w for w in argumente) or kern.stab_sitzung_beleg():
            return False
        werte = {}
        for i, wort in enumerate(argumente):
            name, gleich, wert = wort.partition("=")
            if name in ("--mensch", "--klausel"):
                werte[name] = wert if gleich else (argumente[i + 1] if i + 1 < len(argumente) else "")
        return werte.get("--mensch") == "gruender" and 0 < len(werte.get("--klausel", "").strip()) and len(werte["--klausel"]) <= kern.KLAUSEL_MAX

    STAB_VERBEN = ("rueckgabe", "epic-anlegen", "zweites-auge")  # S-725: die Aktionen von `./firma stab`, die ein Verb des Stabs sind

    @classmethod
    def _stab_verb(cls, argumente, befehl):
        """S-725: Ist das Wort direkt nach dem Befehl `stab` eines der Verben des Stabs (so liest argparse die Aktion)?"""
        stelle = argumente.index(befehl) + 1
        return stelle < len(argumente) and argumente[stelle] in cls.STAB_VERBEN

    def _firma(self, argumente):
        self.firma_aufrufe += 1
        sachen =[w for w in argumente if not w.startswith("-")]
        if any(w.startswith("-") for w in argumente[:1]):
            raise Sperre("firma_nur_mensch")
        # 0.14.0, Baustein 2, Teil K2: Der Weg `--als architekt` gehört der Session des Architekten außerhalb der Firma. Kein Agent der Firma hängt ihn an einen
        # erlaubten Befehl (`./firma lauf … --als architekt`), auch nicht abgekürzt (argparse nimmt eindeutige Anfänge). Die CLI verweigert es ebenfalls
        # (`dauerauftrag.als_architekt`: architekt_nur_ausserhalb_der_firma). Checked by: tests/test_architektweg.py (Guard).
        # Nachprüfung 0.14.0, R1-4: jeder Anfang von `--dauerauftrag` und von `--chat-…` ab dem ersten Buchstaben (`--d`, `--da`, `--dauer`, `--c`, `--ch`), an
        # jedem Befehl. Einzige Ausnahme ist das ganze Wort `--dauer` am Takt: Das ist der Dauerlauf, argparse nimmt die genaue Option vor dem Anfang.
        # Checked by: tests/test_kern_identitaet.py (GuardAbkuerzungen).
        erster = next((w.casefold() for w in argumente if not w.startswith("-")), "")
        for wort in argumente:
            name = wort.split("=", 1)[0].casefold()
            if not name.startswith("--") or len(name) < 3:
                continue
            if name == "--dauer" and erster == "takt" and "=" not in wort:
                continue
            if name in ("--a", "--al", "--als") or "--dauerauftrag".startswith(name) or name.startswith("--dauera") or name.startswith("--c") and "--chat-".startswith(name[:7]) or DYN in name:
                raise Sperre("firma_als_architekt")
        if not sachen:
            return
        unter = sachen[0].casefold()
        if DYN in unter:
            raise Sperre("befehl_unklar")
        if unter == "freigabe":
            # Nachprüfung 0.14.0, R1-6: Geprüft wird die Aktion, wie argparse sie liest, nicht das zweite Wort. Jede Option von `freigabe` nimmt einen Wert:
            # Ohne `=` gehört das nächste Wort ihr (`--status liste erteilen A-1` hat die Aktion `erteilen`). Frei ist nur die Aktion `liste`; ohne Aktion
            # wäre es der Dialog. Dazu sperrt jedes Wort `erteilen` oder `ablehnen` und jedes Wort, das erst die Shell bestimmt.
            # Checked by: tests/test_kern_identitaet.py (GuardFreigabe).
            rest = argumente[argumente.index(sachen[0]) + 1:]
            stellen, wert_folgt = [], False
            for wort in rest:
                if wert_folgt:
                    wert_folgt = False
                elif wort.startswith("-"):
                    wert_folgt = "=" not in wort
                else:
                    stellen.append(wort.casefold())
            if (not stellen or stellen[0] != "liste" or any(DYN in w or w.casefold() in ("erteilen", "ablehnen") for w in rest)) and not self._stab_sitzung(unter, argumente):
                raise Sperre("freigabe_nur_mensch")
        elif unter in FIRMA_STARTEN:
            if not self.darf_starten:
                raise Sperre(f"firma_{unter}_nicht_erlaubt")
            # Eintrag 052 (Mandat des Architekten 0.4): Im Lauf startet der Architekt nichts; den Architekten startet nur der Stab (mit Gruenders Auftrag) oder Gruender.
            if unter in ("lauf", "takt", "sitzung") and kern.ist_architekt(self.ich["id"]) and os.environ.get("COASE_RUN"):
                raise Sperre("firma_start_architekt_im_lauf")
            if unter == "lauf" and any(w.casefold() in ("architekt", "unternehmensarchitekt") for w in sachen[1:]) and not kern.ist_stab(self.ich["id"]):
                raise Sperre("firma_lauf_architekt_nur_stab")
        elif unter == "pruefvermerk":
            # S-666 (E7-f2): nur der Stab, im Lauf und in der Stab-Sitzung. Ob der Aufruf wirklich daher kommt, prüft `nachweis.pruefvermerk_buchen`.
            # Checked by: tests/test_pruefvermerk.py (Guard).
            if not kern.ist_stab(self.ich["id"]):
                raise Sperre("firma_pruefvermerk_nur_stab")
        elif unter == "stab" and self._stab_verb(argumente, sachen[0]):
            # S-725 (k5-Stab): die Verben des Stabs nur für den Stab, im Lauf und in der Stab-Sitzung. Die Aktion steht direkt nach `stab`; ob der Aufruf
            # wirklich vom Stab kommt und ob das Verb eingeschaltet ist, prüft `stab_verben`. `./firma stab` ohne Verb und `stab schalten` bleiben beim
            # Menschen (Zweig unten). Checked by: tests/test_s725_stab_verben.py (Guard).
            if not kern.ist_stab(self.ich["id"]):
                raise Sperre("firma_stab_verb_nur_stab")
        elif unter == "austausch":
            if not kern.ist_stab(self.ich["id"]):
                raise Sperre("firma_austausch_nicht_erlaubt")
        elif unter not in FIRMA_LESEN:
            if not self._stab_sitzung(unter, argumente):
                raise Sperre("firma_nur_mensch")
        elif "--modelle" in argumente and not self.darf_starten:  # Die Modellprobe kostet Budget.
            raise Sperre("firma_modellprobe_nicht_erlaubt")

    # --- Werkzeuge ---

    def subagent(self, name, eingabe):
        """Subagenten nur mit eingebauten Typen, im Lauf, nie teurer als der Lauf, und nur wenn ihre Regeln feststehen. Unbekannte Felder sperren: Dort kämen Fernstart oder andere Rechte."""
        if not self.eigenstaendig:
            raise Sperre(f"werkzeug_gesperrt_{name}")
        if set(eingabe) - profile.SUBAGENT_FELDER:
            raise Sperre("subagent_feld_nicht_erlaubt")
        typ = eingabe.get("subagent_type", "general-purpose")
        if not isinstance(typ, str) or typ not in profile.SUBAGENT_TYPEN:
            raise Sperre("subagent_typ_nicht_erlaubt")
        # S-420 (R-30): Ein Subagent folgt aus Daten. Die Liste im Code bleibt die Obergrenze, die Zeile in `platforms.subagenten` ist die Bedingung.
        zeilen = self.m.get("platforms", {}).get("subagenten")
        if not isinstance(zeilen, list) or not any(isinstance(z, dict) and z.get("typ") == typ for z in zeilen):
            raise Sperre("subagent_ohne_datenzeile")
        if typ.casefold() in {str(k).casefold() for k in self.m.get("agents", {})}:
            raise Sperre("subagent_typ_ist_agent_der_firma")  # Eine Agentendatei gleichen Namens überdeckte den eingebauten Typ samt Modell.
        if "model" in eingabe:
            gewuenscht, lauf = profile.modell_rang(eingabe["model"]), profile.modell_rang(os.environ.get("COASE_MODELL"))
            if gewuenscht is None or lauf is None or gewuenscht > lauf:
                raise Sperre("subagent_modell_teurer")
        if not profile.subagent_regeln(self.ich, kern.blueprint_von(self.ich, self.m), self.m):
            raise Sperre("subagent_ohne_regeln")

    def subagent_gebucht(self, kennung):
        """S-420 (R-30): In einem Lauf der Firma ruft ein Subagent nur Werkzeuge, wenn er als Lauf unter ihm steht (`subagent_start.py`). Ohne Lauf
        (interaktive Sitzung, kein COASE_RUN) gibt es keinen Elternlauf und keine Zeile."""
        import buchung

        lauf = os.environ.get("COASE_RUN") or ""
        if buchung.firmenlauf(lauf) and not buchung.subagent_bekannt(lauf, str(kennung)[:64], self.ich["id"]):
            raise Sperre("subagent_ohne_lauf")

    @staticmethod
    def _stab_nachrichten_an():
        """U17f, U17h (k1): k9-Schalter `stab_nachrichten` des Gründers (`backlog.STAB_NACHRICHTEN_SCHALTER`, Tabelle `k9_schalter`, jüngste Zeile), gelesen
        über `backlog.schalter_an` wie jeder k9-Schalter; laufzeit/konfiguration.json zählt nicht. Unlesbar heißt aus."""
        try:
            import backlog  # spät: nur für SendMessage und ListAgents, der Guard lädt es sonst nie
            return backlog.schalter_an(backlog.STAB_NACHRICHTEN_SCHALTER)
        except Exception:  # fail-closed: jeder Fehler beim Lesen ist aus
            return False

    def stab_sitzung_pruefen(self):
        """U17h (k2): SendMessage und ListAgents nur in der Stab-Sitzung des Gründers mit gültigem Beleg, als erste Prüfung des Aufrufs und unabhängig vom
        Schalter: im Lauf (`nachricht_im_lauf`), für einen Subagenten (`nachricht_subagent`), für jeden Agenten außer dem Stab, auch in der Sitzung des
        Architekten (`nachricht_nur_stab`), und ohne gültigen Beleg der Sitzung, etwa in einer claude-Sitzung im Ordner der Firma ohne `COASE_SITZUNG` oder
        ohne Marke (`nachricht_ohne_stab_sitzung`). Einmal je Aufruf geprüft."""
        if self.stab_sitzung_geprueft:
            return
        if os.environ.get("COASE_RUN"):
            raise Sperre("nachricht_im_lauf")
        if self.teil:
            raise Sperre("nachricht_subagent")
        if not kern.ist_stab(self.ich["id"]):
            raise Sperre("nachricht_nur_stab")
        if not os.environ.get("COASE_SITZUNG") or kern.stab_sitzung_beleg():
            raise Sperre("nachricht_ohne_stab_sitzung")
        self.stab_sitzung_geprueft = True

    def nachricht(self, name, eingabe):
        """U17f (k1, k2): SendMessage und ListAgents nur in der Stab-Sitzung des Gründers (`stab_sitzung_pruefen`) und nur bei eingeschaltetem Schalter
        `stab_nachrichten`; sonst immer gesperrt. Jede durchgelassene SendMessage bekommt den Nachweis `guard.nachricht` (Sitzung, Empfänger `to`, die ersten
        200 Zeichen der Nachricht nach `sicherung.bereinigen`, Zeit); scheitert er, sperrt der Aufruf. ListAgents braucht keinen Nachweis.
        U17h (k3): Hier wird der Nachweis nur vorbereitet (`nachricht_nachweis`); geschrieben wird er in `_ausfuehren` erst, wenn der Detailsatz des
        erlaubten Aufrufs gesichert ist. Scheitert der Detailsatz, sperrt der Aufruf ohne Nachweiszeile."""
        self.stab_sitzung_pruefen()
        if not self._stab_nachrichten_an():
            raise Sperre("nachricht_schalter_aus")
        if name != "SendMessage":
            return
        self._nachricht_vermerken(eingabe)

    def _nachricht_vermerken(self, eingabe):
        """U17f (k2), U17h (k3): bereitet den Nachweis `guard.nachricht` einer SendMessage vor (Sitzung, Empfänger, Auszug, Zeit); geschrieben wird er in
        `_ausfuehren` nach dem Detailsatz. U17t: auch in der vollen Stab-Sitzung (`voll_werkzeug`)."""
        an = eingabe.get("to")
        if not isinstance(an, str) or not an.strip():
            raise Unlesbar("empfaenger_fehlt")
        text = next((eingabe[feld] for feld in ("message", "content", "text") if feld in eingabe), "")
        text = text if isinstance(text, str) else json.dumps(text, ensure_ascii=False, sort_keys=True, default=str)
        import sicherung  # spät: nur für den Auszug
        self.nachricht_nachweis = {"sitzung": os.environ.get("COASE_SITZUNG", "")[:64], "an": an[:64],
                                   "auszug": sicherung.bereinigen(text)[:profile.STAB_NACHRICHT_AUSZUG], "zeit": kern.jetzt_iso()}

    # --- U17t: volle Stab-Sitzung ---

    @staticmethod
    def _stab_voll_an():
        """U17t (k1): k9-Schalter `stab_sitzung_voll` des Gründers über `backlog.schalter_an`; unlesbar heißt aus."""
        try:
            import backlog  # spät, wie `_stab_nachrichten_an`
            return backlog.schalter_an(backlog.STAB_SITZUNG_VOLL_SCHALTER) is True
        except Exception:  # fail-closed: jeder Fehler beim Lesen ist aus
            return False

    def sitzung_voll(self):
        """U17t (k4): Gilt für diesen Aufruf die volle Stab-Sitzung? Nur ohne Lauf (`COASE_RUN`), nur für den Stab, nur mit `COASE_SITZUNG` und gültigem Beleg
        der Stab-Sitzung (`kern.stab_sitzung_beleg`) und nur mit eingeschaltetem Schalter. Ein Subagent in dieser Sitzung handelt unter ihrer Identität und
        bekommt dieselben Grenzen, nie mehr. Jeder Fehler heißt nein (fail-closed: dann prüft der Guard wie bisher)."""
        try:
            if os.environ.get("COASE_RUN") or not kern.ist_stab(self.ich["id"]):
                return False
            if not os.environ.get("COASE_SITZUNG") or kern.stab_sitzung_beleg():
                return False
            return self._stab_voll_an()
        except Exception:
            return False

    def voll_werkzeug(self, name, eingabe):
        """U17t (k4), U17u: In der vollen Stab-Sitzung gibt der Guard die Werkzeuge frei, nicht die Schutzregeln. Frei sind nur reine Werkzeug-Verbote:
        SendMessage und ListAgents ohne den Schalter `stab_nachrichten` (jede SendMessage mit Nachweis `guard.nachricht`, auch die eines Subagenten der
        Sitzung), WebFetch und WebSearch, Agent und Task, jedes MCP-Werkzeug, jedes Werkzeug außerhalb des Profils (CronCreate, ScheduleWakeup, Monitor,
        Workflow, NotebookEdit, …). PowerShell bleibt gesperrt (`VOLL_WERKZEUG_GESPERRT`). Den Inhalt jedes Aufrufs prüft `_inhalt` wie ohne Schalter:
        Lesen (GEHEIM, GEHEIM_PFADE, Verdecktes, `~/.claude`), Schreiben (der ganze SCHREIBSCHUTZ, `.git`, die Ablage, dazu jeder Ordner `.claude`), Bash mit
        allen Prüfungen außer den Netzprogrammen (`einfacher_befehl`, VOLL_VERBOTEN, VOLL_PUSH) und dazu den gestarteten Skripten (`_skript`). Monitor führt
        einen eigenen Befehl aus und wird geprüft wie Bash."""
        if name in profile.STAB_NACHRICHTEN_WERKZEUGE:
            if name == "SendMessage":
                self._nachricht_vermerken(eingabe)
            return None
        if name in VOLL_WERKZEUG_GESPERRT:
            raise Sperre(f"werkzeug_gesperrt_{name}")
        if name in SUBAGENT_WERKZEUGE or name.startswith("mcp__"):
            return None
        if name == "Monitor" and "command" in eingabe:
            self._bash(eingabe)
        return self._inhalt(name, eingabe)

    def _bash(self, eingabe):
        """Bash (und in der vollen Stab-Sitzung Monitor): die ganze Zeile wie die Shell, nie außerhalb der Sandbox."""
        befehl = eingabe.get("command")
        if not isinstance(befehl, str):
            raise Unlesbar("command_fehlt")
        # U17m (k1, „Sandbox bleibt“): Kein Agent führt Bash außerhalb der Sandbox aus, in keiner Sitzung und in keinem Lauf. Die Einstellungen
        # (`allowUnsandboxedCommands` False) lassen das Feld schon wirkungslos; der Guard sperrt den Versuch zusätzlich, auch ohne gültige Einstellungen.
        if eingabe.get("dangerouslyDisableSandbox") not in (None, False):
            raise Sperre("ohne_sandbox")
        if len(befehl) > MAX_LAENGE:
            raise Unlesbar("befehl_zu_lang")
        self.firma_nicht_allein = False
        aufrufe_vorher = self.firma_aufrufe
        self.befehlszeile = befehl
        self.zeile(befehl)
        # S-894 (P0-4, BF-463/BF-478): Positivliste für die ganze Zeile, unabhängig vom Zerleger (der `${…}`, Quotes und Klammern anders liest als Bash).
        # Ruft die Zeile die Firma auf, darf sie nur aus einfachen Wörtern bestehen (kein `$` außer COASE_HOME, keine Klammer, kein Trenner, keine Umleitung, kein `#`, keine Tilde).
        if self.firma_aufrufe > aufrufe_vorher and not FIRMA_ZEILE.fullmatch(befehl):
            self.firma_nicht_allein = True
        if self.voll and any(self._in_der_zeile_geschrieben(pfad) for pfad in self.gestartet):
            raise Sperre("skript_in_der_zeile_geschrieben")  # U17v (k3): auch wenn die Zeile erst nach dem Start schreibt (Schleifen, Reihenfolge der Shell)
        if self.firma_relativ and self.ordner_gewechselt:
            raise Sperre("firma_ordner_gewechselt")
        if self.firma_nicht_allein:
            raise Sperre("firma_nicht_allein")  # S-894 (P0-4)
        return None

    def _bericht_vorgemerkt(self):
        """S-1481 (ADR 173): Wartet ein fertiger Bericht des laufenden Laufs auf die Vollmessung? Nur Daten der Plattform: `COASE_RUN` und `COASE_INSTANZ` aus
        dem Launcher, die Story aus `prozess.json` und die Zeile in `bericht_vormerkungen`, die noch zum Claim passt (`messlauf._vormerkung_passt`), nie
        Eingabe oder Freitext des Agenten. Gezählt wird die eigene Vormerkung an der Story des Laufs oder an einem Claim dieser Instanz. Ohne Lauf oder ohne
        Beleg, auch bei einem Lesefehler, nein: Dann bleibt es bei Eintrag 036."""
        lauf = os.environ.get("COASE_RUN")
        if not lauf:
            return False
        try:
            import messlauf  # spät, wie `backlog`: der Guard lädt es nur für ScheduleWakeup
            story = (kern.lauf_daten(lauf) or {}).get("story")
            story = story if isinstance(story, str) else ""
            instanz = os.environ.get("COASE_INSTANZ", "")
            with kern.lesen() as db:
                for zeile in db.execute("SELECT * FROM bericht_vormerkungen WHERE agent = ? AND (story = ? OR (instanz = ? AND instanz != ''))",
                                        (self.ich["id"], story, instanz)).fetchall():
                    eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (zeile["story"],)).fetchone()
                    if eintrag is not None and messlauf._vormerkung_passt(zeile, eintrag):
                        return True
        except Exception:  # nicht belegt: keine neue Sperre
            return False
        return False

    def werkzeug(self, name, eingabe):
        if self.voll:  # U17u: die volle Stab-Sitzung (gesetzt in `_ausfuehren`)
            return self.voll_werkzeug(name, eingabe)
        if name in profile.STAB_NACHRICHTEN_WERKZEUGE:  # U17h (k2): als erste Prüfung, vor jeder anderen Werkzeugregel und unabhängig vom Schalter
            return self.nachricht(name, eingabe)
        if name in WERKZEUG_GESPERRT:
            raise Sperre(f"werkzeug_gesperrt_{name}")
        if name in SUBAGENT_WERKZEUGE:
            return self.subagent(name, eingabe)
        if self.eigenstaendig and not profile.werkzeug_im_profil(self.profilname, name):
            raise Sperre(f"werkzeug_nicht_im_profil_{name[:64]}")
        if name == "ScheduleWakeup" and self._bericht_vorgemerkt():  # S-1481 (ADR 173): nach den Regeln oben, nur eine Sperre mehr
            raise Sperre("bericht_vorgemerkt")
        if name.startswith("mcp__"):
            # S-690 (U12): nur Werkzeuge der Plattformen der Firma. Jeder andere MCP-Server kann nach außen wirken, auch für eine Rolle ohne Subagenten.
            teile = name.split("__")
            if len(teile) < 3 or teile[1] not in profile.PLATTFORMEN:
                raise Sperre("mcp_ausserhalb_der_firma")
            return  # Plattformen prüfen selbst, gegen die Identität aus ihrer Umgebung.
        return self._inhalt(name, eingabe)

    def _inhalt(self, name, eingabe):
        """Der Inhalt eines Aufrufs (Bash, Pfade der lesenden, schreibenden und unbekannten Werkzeuge), nach den Werkzeugregeln von `werkzeug`.
        U17u: dieselbe Prüfung in der vollen Stab-Sitzung (`voll_werkzeug`)."""
        if name == "Bash":
            return self._bash(eingabe)
        felder = {f: eingabe[f] for f in PFAD_FELDER if f in eingabe}
        if not all(isinstance(wert, str) for wert in felder.values()):
            raise Unlesbar("pfad_kein_text")
        if name in ("Grep", "Glob", "LS"):
            basis = felder.get("path") or self.cwd
            self.lesen(basis)
            if name == "Grep":  # Bei Glob entscheidet das Muster, wie weit es reicht.
                self.suche(basis)
            self._claude_ordner(basis, suche=(name == "Grep"))  # U7ba
            for feld in ("glob", "pattern") if name == "Glob" else ("glob",):
                muster = eingabe.get(feld)
                if muster is None:
                    continue
                if not isinstance(muster, str):
                    raise Unlesbar("muster_kein_text")
                ganz = muster if os.path.isabs(muster) else os.path.join(basis, muster)
                self.suche(ganz)
                self.lesen(ganz)
                self._claude_ordner(ganz, suche=True)  # U7ba
                self._suchort_muster(ganz)  # U17v (k1)
            # U17v (k1): der Ort selbst; Grep durchsucht ihn ganz, LS zeigt die Einträge darin, Glob reicht so weit wie sein Muster (oben)
            self._suchort(basis, {"Grep": None, "LS": 1, "Glob": 0}[name])
            return
        if name in WERKZEUG_LESEN or name in WERKZEUG_SCHREIBEN:
            if not felder:
                raise Unlesbar("pfad_fehlt")
            for wert in felder.values():
                if name in WERKZEUG_SCHREIBEN:
                    self._schreibziel_sicherung(wert)
                self.lesen(wert)
                if name in WERKZEUG_LESEN:
                    self._claude_ordner(wert)  # U7ba
                if name in WERKZEUG_SCHREIBEN:
                    self.schreiben(wert)
                    self.schreib_positivliste(wert)  # S-890
            return
        for wert in felder.values():  # Unbekanntes Werkzeug mit Pfad: Es könnte schreiben.
            self.lesen(wert)
            self.schreiben(wert)


# --- Einstieg -------------------------------------------------------------

# 0.15.0, Baustein b: Ersatz, den die Meldung einer Sperre nennt, je Regel. Sonst bliebe dem Agenten nur die Freigabe-Anfrage.
HINWEISE = {
    # S-1481 (ADR 173)
    "bericht_vorgemerkt": "Bericht ist vorgemerkt, beende den Lauf. Die Plattform nimmt ihn nach der Vollmessung an und weckt dich bei Bedarf.",
    "git_schreiben_ueber_werkzeug": ("In werkstatt/ geht nur lesendes git (status, diff, log, show, ls-files, rev-parse, blame, grep). Committen: Werkzeug "
                                     "`commit_erstellen`. Hauptzweig oder Gerüst einarbeiten: `einarbeiten_anfordern` (beide Plattform backlog). Eine Datei "
                                     "zurückholen: `git -C … show HEAD:<pfad>` lesen und mit Write schreiben. Eine Datei löschen (`git rm`, `rm`): "
                                     "`commit_erstellen` mit `entfernen` (Liste der Pfade relativ zur Produktwurzel, O186)."),
    "git_startet_programm": ("`git grep -O`/`--open-files-in-pager` und `git cat-file --textconv`/`--filters` starten ein Programm. Treffer lesen: "
                             "`git grep -n <muster>`, Inhalt: `git show <commit>:<pfad>`. Muster und Werte als festen Text schreiben, nicht über eine Variable."),
    # U7ba (Umzug WSL)
    "lesen_claude_ordner": ("`~/.claude` (Anmeldung und Verläufe von Claude Code) liest kein Werkzeug eines Agenten. Einstellungen und Agenten der Firma "
                            "liegen in `.claude/` im Ordner der Firma."),
    "suche_umfasst_claude_ordner": "Die Suche reicht in `~/.claude`. Nenne einen engeren Pfad, etwa im Ordner der Firma.",
    # U15c
    "umzug_verdeckt": "`sicherung/umzug/` (Umzugsarchive mit den Detaildaten) liest kein Agent. Den Umzug macht nur der Gründer im eigenen Terminal.",
    "sicherung_verdeckt": "`sicherung/` (Archive und Datenkopien, darin die Anfragetexte) liest kein Agent. Geprüft werden sie mit `./firma pruefen`.",
    # S-1497
    "anfrage_freitext_verdeckt": "`laufzeit/anfrage_texte/` (Texte der Anfragen von außen) liest kein Agent als Datei. Die Triage nutzt anfrage_text_lesen, Q8 nutzt anfrage_beratung_lesen.",
    "probelauf_verdeckt": "`laufzeit/pruefung/probelauf/` (die eingebauten Fehler des Probelaufs) liest kein Agent. Den Probelauf rechnet die Plattform (`probelauf_buchen`).",
    "anfrage_gesperrt_verdeckt": "`laufzeit/pruefung/anfrage_gesperrt/` (Absenderangaben und zurückgehaltene Anfragen) liest kein Agent. Darüber entscheidet der Gründer.",
    # U17f
    **{regel: ("SendMessage und ListAgents gehen nur in der Stab-Sitzung, die Gruender mit `./firma stab` gestartet hat, und nur, wenn der Gründer den Schalter "
               "`stab_nachrichten` eingeschaltet hat; im Lauf nie. Der Weg ist sonst der Bus (`code_senden`, `inhalt_senden`).")
       for regel in ("nachricht_im_lauf", "nachricht_subagent", "nachricht_nur_stab", "nachricht_ohne_stab_sitzung", "nachricht_schalter_aus")},
    # U17m
    "ohne_sandbox": ("Bash läuft nur in der Sandbox, auch in der Stab-Sitzung mit `stab_lauf_ohne_rueckfrage`. Ruf den Befehl ohne "
                     "`dangerouslyDisableSandbox` auf; braucht er mehr, meldest du es, statt es zu umgehen."),
    # U17u, U17v (k3): ehrlich, ohne Weg um die Prüfung herum
    "skript_unklar": ("In der vollen Stab-Sitzung liest der Guard jedes Skript mit, das Bash startet; es muss mit festem Pfad genannt sein, bestehen, lesbar "
                      "und kürzer als die Grenze des Guards sein. Diese Prüfung ist eine Hürde nach bestem Bemühen, die tragende Schranke ist die Sandbox "
                      "ohne Anmeldedaten. Lässt sich das Skript so nicht starten, meldest du es, statt es zu umgehen."),
    "suche_umfasst_geheim": "Die Suche reicht in einen geheimen Ordner (etwa `~/.config/gh`). Nenne einen engeren Pfad.",
    # U17v
    "suche_zu_gross_nenne_engeren_pfad": "Der Suchort ist zu groß, um ihn auf Geheimes zu prüfen. Nenne einen engeren Pfad.",
    "skript_nullbyte": ("Das Skript (Zeile `#!` oder Shell-Endung) enthält ein Nullbyte. So ein Skript startet der Guard nicht, weil er es nicht sicher "
                        "lesen kann. Melde es, statt es zu umgehen."),
    # S-925 (Z-44 P0-4, P0-1)
    "firma_nicht_allein": ("`./firma` allein in der Zeile aufrufen, ohne Pipe, Umleitung, 2>&1, Semikolon, && oder $(…); die Ausgabe liest du direkt. "
                           "Freitext in einfachen Anführungszeichen."),
    "schreiben_ohne_claim": "Dieser Lauf hat keine Story; schreiben nur im Story-Lauf, sonst über die Plattform melden.",
    "schreiben_ausserhalb_arbeitsbaum": ("Schreiben nur im Arbeitsbaum deiner Story (werkstatt/<Story>/<Produkt>); angelegt mit `arbeitsbaum_anlegen`, "
                                         "committet mit `commit_erstellen`."),
    "schreiben_namenssperre": "Anweisungsdateien ändert nur Gruender bzw. ein Release; Befund an den E-PO.",
    # S-1060 (OPL-47 Weg 1)
    "arbeitsbaum_option": "`rm` nur mit -f, -r, -R, -d, -v und `cp` nur mit -p, -n, -v. Kein Wort beginnt mit `=`. Ziele nur in werkstatt/<Story>/.",
    "arbeitsbaum_zeile": ("`rm` und `cp` stehen allein in der Zeile: ein Befehl je Aufruf, Pfad ab dem Firmenordner, ohne Pipe, `;`, `&&`, `cd`, "
                          "Variablen, Umleitung oder vorgeschalteten Befehl (`xargs`, `env`, `find -exec`)."),
    "skript_in_der_zeile_geschrieben": ("Dieselbe Befehlszeile schreibt auf ein Skript, das sie startet (Umleitung, cp, mv, tee, sed -i). Den Inhalt beim "
                                        "Start kann der Guard so nicht prüfen; er startet es nicht. Melde es, statt es zu umgehen."),
}


def _sperren(regel, eingabe):
    """Der Eintrag trägt Regel, Werkzeug und eine Prüfsumme. Nie den Befehlstext: Pfade und Inhalte bleiben aus der Kette.
    0.14.0, K3: Die bereinigte Eingabe steht als Detailsatz in `laufzeit/detail/`, der Eintrag verweist darauf (`detail`) und trägt `teil`."""
    werkzeug = eingabe.get("tool_name") if isinstance(eingabe, dict) else None
    roh = json.dumps(eingabe, ensure_ascii=False, sort_keys=True, default=str)
    try:
        if isinstance(eingabe, dict):
            detail.satz_schreiben(str(werkzeug), "pre", f"gesperrt:{regel}", eingabe=eingabe.get("tool_input"), tool_use_id=eingabe.get("tool_use_id"), teil=detail.teil_aus(eingabe),
                                  sitzung_claude=eingabe.get("session_id"))
    except Exception as fehler:
        print(f"guard: Detailsatz nicht geschrieben ({type(fehler).__name__})", file=sys.stderr)
    try:
        kern.nachweis("guard.sperre", {"regel": regel, "werkzeug": str(werkzeug)[:64], "sha256": hashlib.sha256(roh.encode("utf-8")).hexdigest()}, "REFUSED")
    except Exception as fehler:
        print(f"guard: Nachweis nicht geschrieben ({type(fehler).__name__})", file=sys.stderr)
    return 2, "", f"REFUSED {regel}: Vom Guard gesperrt. Das umgehst du nicht; wenn es nötig ist, stelle eine Freigabe-Anfrage." + (f" {HINWEISE[regel]}" if regel in HINWEISE else "")


def ausfuehren(text):
    """Liefert (Exit-Code, stdout, stderr). Alles Unerwartete sperrt. Läuft in einer Kopie des Kontexts: Die Teil-Identität dieses Aufrufs gilt nur für ihn."""
    return contextvars.copy_context().run(_ausfuehren, text)


def _erlaubt(eingabe, teil, kennung):
    """0.14.0, K3: Je erlaubtem Aufruf ein Detailsatz, je erlaubtem MCP-Aufruf dazu die Zuordnung für den Server (`detail.aufruf_ablegen`). Scheitert das Schreiben,
    sperrt der Guard: Ohne Spur läuft kein Werkzeug."""
    try:
        verweis = detail.satz_schreiben(eingabe["tool_name"], "pre", "erlaubt", eingabe=eingabe["tool_input"], tool_use_id=kennung, teil=teil, sitzung_claude=eingabe.get("session_id"))
        if eingabe["tool_name"].startswith("mcp__"):
            detail.aufruf_ablegen(kennung, eingabe["tool_name"], teil=teil, detail=verweis, sitzung_claude=eingabe.get("session_id"))
    except Exception as fehler:
        raise Sperre(f"detail_nicht_geschrieben_{type(fehler).__name__}") from None


def _ausfuehren(text):
    eingabe = None
    try:
        if kern is None:
            return 2, "", "REFUSED guard_kaputt"
        kern.einstieg("hook", "PreToolUse")  # 0.14.0: Ohne Agenten in der Umgebung sperrt der Guard mit `identitaet_fehlt`, der Eintrag steht unter `hook`
        eingabe = json.loads(text)
        if not isinstance(eingabe, dict) or not isinstance(eingabe.get("tool_name"), str) or not isinstance(eingabe.get("tool_input"), dict):
            raise Unlesbar("eingabe_form")
        # 0.14.0, K3: Teil-Identität und Kennung des Aufrufs vor jedem Eintrag. Nur `agent_id` unterscheidet den Subagenten (Probe P1).
        teil, kennung = detail.teil_aus(eingabe), detail.kennung(eingabe.get("tool_use_id"))
        k = detail.kontext_mit_teil(teil, detail.verweis(kennung))
        if k is not None:
            kern.kontext_wechseln(k)
        kern.wie_ergaenzen(aufruf=kennung)
        m = kern.modell()
        pruefung = Pruefung(kern.ich(m), m, eingabe.get("cwd"), teil)
        if pruefung.sitzung_voll():  # U17t (k4): volle Stab-Sitzung, nur die harten Sperren; sonst alles wie bisher
            pruefung.voll = True
            pruefung.voll_werkzeug(eingabe["tool_name"], eingabe["tool_input"])
        else:
            if eingabe["tool_name"] in profile.STAB_NACHRICHTEN_WERKZEUGE:  # U17h (k2): als erste Prüfung, vor S-420 und unabhängig vom Schalter
                pruefung.stab_sitzung_pruefen()
            if teil:  # S-420: vor jeder Regel zum Werkzeug
                pruefung.subagent_gebucht(eingabe.get("agent_id"))
            pruefung.werkzeug(eingabe["tool_name"], eingabe["tool_input"])
        _erlaubt(eingabe, teil, kennung)
        if pruefung.nachricht_nachweis is not None:  # U17h (k3): erst nach dem gesicherten Detailsatz; scheitert er, sperrt der Aufruf
            kern.nachweis("guard.nachricht", pruefung.nachricht_nachweis)
        if pruefung.detail_gelesen:  # S-616: ohne Nachweis kein Lesen, ein Fehler sperrt
            detail.lesen_buchen(pruefung.detail_gelesen)
        if pruefung.rueckfrage:
            kern.nachweis("guard.rueckfrage", {"werkzeug": eingabe["tool_name"], "regel": "git_netz"})
            antwort = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask", "permissionDecisionReason": "git mit Netz nur nach Rückfrage an den Menschen."}}
            return 0, json.dumps(antwort, ensure_ascii=False), ""
        return 0, "", ""
    except Sperre as sperre:
        return _sperren(sperre.regel, eingabe)
    except kern.Verweigert as fehler:
        return _sperren(fehler.grund, eingabe)
    except Exception as fehler:
        return _sperren(f"unlesbar:{type(fehler).__name__}:{fehler.args[0] if isinstance(fehler, Unlesbar) else ''}", eingabe)


def main():
    code, ausgabe, fehler = 2, "", "REFUSED guard_fehler"
    try:
        code, ausgabe, fehler = ausfuehren(sys.stdin.read())
    except BaseException:
        pass
    if ausgabe:
        print(ausgabe)
    if fehler:
        print(fehler, file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
