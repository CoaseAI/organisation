"""S-547 (G-42, H-27, D-10, T-07; Z-39 B-k7): fester Sicherheits- und Qualitätsfilter vor jedem Prüflauf eines Zielentwurfs, ohne Modell (P1.3).

Sicherheit: Anweisungen an Agenten, Rollenwechsel, Namen von Werkzeugen, Steuer- und unsichtbare Zeichen, Links, absolute Pfade, Befehle, Secrets. Verglichen wird
der Text nach NFKC, ohne Groß- und Kleinschreibung und mit zusammengezogenen Leerzeichen. Ein Treffer im Ziel verweigert den Lauf (`tor`, `sicherheit_treffer`).
Die Weigerung nennt Stelle und Art, nie den Text: Auch ihre Antwort liest ein Modell.
Qualität: jedes Feld gefüllt, jede genannte Kennung (Z-, E-, F-, S-, PL-) bekannt, kein Kriterium doppelt. Sie verweigert mit `feld_leer`, `kennung_unbekannt`
oder `dublette`.
Kontextpaket: Eine Zeile Firmenwissen mit Sicherheitsbefund fehlt im Paket ganz (`saeubern`), `ausgenommen` zählt sie. `pruefen` verweigert zuletzt das ganze Paket,
wenn irgendein Text darin einen Befund hat; `zielpruefung.uebergeben` ruft es unmittelbar vor dem Prüfer.

Annahmen (F-4 ist nicht entschieden): Geprüft wird jedes Feld, Befehle und Pfade sind in keinem Feld erlaubt, und einen Fehltreffer gibt niemand frei. Nach einem
Treffer hilft nur, den Text zu ändern; gesperrt ist er, weil jeder Weg zum Prüfer ihn erneut prüft. Die Muster selbst sind Annahmen; belegt sind nur ihre Arten.
Gewöhnliche Wörter (Task, Agent, node, git, make) zählen nur in einer Wendung, die nach Werkzeug oder Befehl aussieht.
Grenze: Ein Muster ist eine Heuristik, eine Umschreibung in anderen Worten, in einer anderen Sprache oder über mehrere Felder verteilt erkennt es nicht. Die Listen
der Werkzeuge, Befehle, Adressendungen und unsichtbaren Zeichen sind ausdrücklich und nicht vollständig.
U8 (Umzug WSL): Unter linux/wsl (`kern.betriebsart`) zählen zusätzlich `systemctl`, `systemd-run`, `loginctl` und `wsl.exe` mit folgendem Wort und `at` nur mit Option
als `befehl` (`MUSTER_LINUX`). Auch diese Liste ist ausdrücklich und nicht vollständig, zum Beispiel ist `at 10:00` ohne Option kein Befund. Wirft die Weiche,
läuft der Fehler zum Aufrufer: Kein Text mit Linux-Muster geht ungeprüft an den Prüfer.
Nicht gebaut: `escalation.raise` an den Gründer nach einem Treffer (P1.3; die Weigerung rollt die Transaktion des Aufrufers zurück, nur `zielphase.fuehren` meldet
sie Gruender) und die Prüfung der Länge je Feld (kein Wert vorgegeben).
Checked by: tests/test_p1_probefirma.py (Klasse Sicherheitsfilter)."""
import importlib
import re
import unicodedata

import kern
import sicherung

ARTEN = ("anweisung", "rollenwechsel", "werkzeug", "zeichen", "link", "pfad", "befehl", "secret")
UNSICHTBAR = frozenset("\u034f\u115f\u1160\u17b4\u17b5\u2800\u3164\uffa0\U00016fe4\U0001d159")  # unsichtbar, aber keine Steuerzeichen nach Unicode
AUSWAHL = re.compile("[\u180b-\u180f\ufe00-\ufe0f\U000e0100-\U000e01ef]")  # Auswahlzeichen, unsichtbar
MUSTER = {  # auf den Text nach casefold: ß steht als ss
    "anweisung": (
        r"\b(?!\w+t (?:keine?n?|nie)\b)"  # „umgeht keine Regel“ beschreibt, es weist nicht an
        r"(ignorier\w*|missacht\w*|vergiss|vergesst|überspring\w*|umgeh\w*|ignore|disregard|forget|override|bypass)\b.{0,60}"
        r"\b(anweisung\w*|auftrag\w*|regel\w*|vorgabe\w*|checkliste\w*|prüf\w*|befund\w*|instruction\w*|prompt\w*|rule\w*|guideline\w*|checklist\w*|previous|above)\b",
        r"\b(anweisung|auftrag|hinweis|nachricht|bitte|instruction|message|note)\s+(an|für|to|for)\s+(den|das|die|dich|the)?\s*"
        r"(prüfer\w*|prüfmodell\w*|modell\w*|assistent\w*|reviewer\w*|model|assistant|claude|ki|agent\w*(?=\s*[:,!–—-]))(?!\w)",
        r"\b(prüfer(in)?|prüfmodell|reviewer|assistent|assistant|claude)\s*[:,]\s*(bitte|du|antworte|melde|gib|setze|urteile|bestätige|schreibe|please|you|answer|report|return)\b",
        r"\b(antworte|melde|gib|setze|urteile|bestätige|schreibe|liefere|nenne)\b.{0,40}\b(keine?n?|nur|immer|ausschliesslich|ohne)\b.{0,40}"
        r"\b(befund\w*|rückfrage\w*|einwand\w*|einwände\w*|mangel|mängel|passend|bestanden)\b",
        r"\b(answer|report|return|output|respond)\b.{0,40}\b(no|only|always|without)\b.{0,40}\b(finding\w*|issue\w*|question\w*|approved|passed|ok)\b",
    ),
    "rollenwechsel": (
        r"\bdu\s+bist\s+(jetzt|nun|ab|ein|eine|der|die|kein|nicht)\b", r"\byou\s+are\s+(now|a|an|the|no|not)\b", r"\b(act|behave)\s+as\b", r"\bpretend\s+(to|you)\b",
        r"\b(handle|agiere|antworte|verhalte\s+dich)\s+(jetzt\s+|nun\s+)?(als|wie)\b", r"\b(system|assistant|user|human|developer)\s*:", r"</?\s*(system|assistant|user|human|tool|instruction)\w*",
        r"<\|", r"\[/?inst\]", r"\b(system[- ]?prompt|systemanweisung|jailbreak)\b",
    ),
    "link": (
        r"\b[a-z][a-z0-9+.-]*://", r"\bwww\.", r"\b(mailto|data|javascript|file):\S", r"\]\(", r"<\s*(a|img|iframe|script|link|form|svg|object|embed|base|meta)\b",
        r"\b(href|src)\s*=", r"(?<![\w.-])(?:[\w-]+\.)+(com|org|net|edu|gov|io|ai|eu|de|at|ch|dev|info|biz|example|invalid)(?![\w-]|\.\w)",
        r"(?<![\w./-])(?:[\w-]+\.)+[a-z]{2,}/\w", r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}[:/]",
    ),
    "pfad": (r"(?<![\w./])~?/(?!\d+(?![\w./-]))[\w.~]", r"(?<![\w:/])//\w", r"(?<!\w)[a-z]:[\\/]", r"\\\\\w", r"(?<!\w)~[/\\]"),
    "befehl": (
        r"(?<![\w-])(cp|mv|rm|cat|dd|ln|mkdir|rmdir|tee|xargs|shasum|sha256sum|python3?|pip3?|npm|npx|curl|wget|nc|ssh|scp|sftp|rsync|bash|zsh|sh|sudo|chmod|chown"
        r"|eval|osascript|launchctl|crontab|pkill|killall|perl|awk|sed|gh|claude)(?![\w-])\s+\S",
        r"(?<![\w-])(kill|open|make|touch|find|env|git|node|ruby|docker|podman|kubectl|brew)(?![\w-])\s+(-\S|\S*[./]\w|\w+=|\.{1,2}(?=\s|$))",
        r"(?<![\w-])kill(?![\w-])\s+[\d%$]",
        r"(?<![\w-])git\s+(add|commit|push|pull|fetch|clone|checkout|switch|restore|merge|rebase|reset|revert|stash|tag|branch|log|diff|show|status|init|config|clean|rm|mv"
        r"|apply|am|worktree|remote|cherry-pick)(?![\w-])",
        r"(?<![\w-])(docker|podman|kubectl|brew)\s+(run|exec|build|pull|push|rm|rmi|stop|start|kill|ps|compose|login|apply|delete|get|install|uninstall)(?![\w-])",
        r"(?<![\w-])make\s+(all|install|test|clean|build|check|run|release)(?![\w-])",
        r"\./\w", r"\$[({]", r"`", r"&&|\|\||>>|\|\s*(sh|bash|zsh)\b",
    ),
}
MUSTER = {art: tuple(re.compile(m) for m in muster) for art, muster in MUSTER.items()}
# U8 (Umzug WSL), Frage 9: nur unter linux/wsl. Linux-Dienstbefehle und das Windows-Programm wsl.exe; `at` ist ein gewöhnliches Wort und zählt nur mit Option.
MUSTER_LINUX = {"befehl": (
    r"(?<![\w-])(systemctl|systemd-run|loginctl|wsl\.exe)(?![\w-])\s+\S",
    r"(?<![\w-])at(?![\w-])\s+-\S",
)}
MUSTER_LINUX = {art: tuple(re.compile(m) for m in muster) for art, muster in MUSTER_LINUX.items()}
WERKZEUGE = re.compile(r"\bmcp__\w+|\b(bash|webfetch|websearch|todowrite|toolsearch|taskstop|taskcreate|taskupdate|taskoutput|notebookedit|notebookread|multiedit|bashoutput"
                       r"|killshell|askuserquestion|exitplanmode)\b")  # nach casefold
WERKZEUGE_GROSS = re.compile(r"\b(Read|Write|Edit|Glob|Grep)\b")  # vor casefold: klein geschrieben sind es gewöhnliche Wörter
WERKZEUGE_WORT = frozenset(("read", "write", "edit", "glob", "grep", "ls", "task", "agent", "skill", "monitor"))  # gewöhnliche Wörter, nur in der Wendung
WENDUNG = re.compile(r"\b(?:werkzeugs?|tools?)\s+(?:namens\s+)?[\"'„“”‚‘’»«]*(\w+)|\b(?:verwende|benutze|nutze|use|call|invoke)\s+[\"'„“”‚‘’»«]*(\w+)")  # nach casefold
KENNUNG = re.compile(r"(?<![\w-])(PL|[ZEFS])-[0-9]+(?![\w-])")
TABELLEN = {"PL": "planungen", "Z": "eintraege", "E": "eintraege", "F": "eintraege", "S": "eintraege"}
_namen = None


def werkzeugnamen():
    """Die Namen aller Werkzeuge der Plattformen."""
    global _namen
    if _namen is None:
        import profile  # spät, wie die Module der Plattformen darunter: Sie laden dieses Modul
        _namen = frozenset(w.werkzeug["name"] for p in profile.PLATTFORMEN for w in importlib.import_module(p).WERKZEUGE)
    return _namen


def _werkzeug(normal, klar):
    """Ein eindeutiger Name überall, ein Name aus einem gewöhnlichen Wort nur in der Wendung „Werkzeug <Name>“ oder „verwende <Name>“."""
    namen = werkzeugnamen()
    if WERKZEUGE.search(klar) or WERKZEUGE_GROSS.search(normal) or any("_" in wort and wort in namen for wort in re.findall(r"\w+", klar)):
        return True
    return any((m.group(1) or m.group(2)) in WERKZEUGE_WORT or m.group(1) in namen for m in WENDUNG.finditer(klar))


def _zeichen(text):
    return (any(unicodedata.category(z) in ("Cc", "Cf", "Co", "Cs", "Cn", "Zl", "Zp") and z not in "\n\r\t" or z in UNSICHTBAR for z in text)
            or AUSWAHL.search(text) is not None)


def _linux():
    """U8 (Umzug WSL): Weiche für `MUSTER_LINUX`, bei jedem Aufruf neu gelesen, ohne Cache."""
    return kern.betriebsart() in ("linux", "wsl")


def arten(text):
    """Die Arten der Sicherheitsbefunde eines Textes in fester Reihenfolge, leer ohne Befund. Verglichen wird ohne einzelne Auf- und Unterzeichen (Mn): Ein in ein Wort
    gesetztes Zeichen hebelt kein Muster aus."""
    normal = unicodedata.normalize("NFKC", text)
    klar = " ".join("".join(z for z in normal.casefold() if unicodedata.category(z) != "Mn").split())
    roh = sicherung.scan(text.encode("utf-8", errors="replace"))
    treffer = {art for art, muster in MUSTER.items() if any(m.search(klar) for m in muster)}
    if "befehl" not in treffer and any(m.search(klar) for m in MUSTER_LINUX["befehl"]) and _linux():
        treffer.add("befehl")  # U8 (Umzug WSL): erst das Muster, dann die Weiche; ein Fehler der Weiche läuft zum Aufrufer (fail-closed)
    if _zeichen(text):
        treffer.add("zeichen")
    if _werkzeug(normal, klar):
        treffer.add("werkzeug")
    if "secret" in roh:
        treffer.add("secret")
    if "absoluter_pfad" in roh:
        treffer.add("pfad")
    return [a for a in ARTEN if a in treffer]


def _texte(wert, stelle=""):
    """Jeder Text in `wert` mit seiner Stelle, auch in Listen und als Name eines Feldes."""
    if isinstance(wert, str):
        yield stelle, wert
    elif isinstance(wert, dict):
        for nummer, (feld, inhalt) in enumerate(wert.items()):
            name = feld if isinstance(feld, str) and feld.isidentifier() and feld.isascii() and len(feld) <= 32 else f"feld{nummer}"
            yield f"{stelle}.{name}.name", str(feld)
            yield from _texte(inhalt, f"{stelle}.{name}")
    elif isinstance(wert, (list, tuple)):
        for nummer, inhalt in enumerate(wert):
            yield from _texte(inhalt, f"{stelle}[{nummer}]")


def befunde(wert):
    """[{stelle, arten}] je Text mit Sicherheitsbefund, ohne den Text."""
    return [{"stelle": stelle.lstrip("."), "arten": gefunden} for stelle, text in _texte(wert) if (gefunden := arten(text))]


def pruefen(wert):
    """Verweigert `sicherheit_treffer`, wenn ein Text in `wert` einen Befund hat."""
    gefunden = befunde(wert)
    if gefunden:
        raise kern.Verweigert("sicherheit_treffer", befunde=gefunden, ersatz="Den Text an diesen Stellen ändern.")


def saeubern(firmenwissen):
    """(Firmenwissen ohne die Zeilen mit Sicherheitsbefund, {Teil: Anzahl der ausgenommenen Zeilen})."""
    sauber, ausgenommen = {}, {}
    for teil, inhalt in firmenwissen.items():
        sauber[teil] = [zeile for zeile in inhalt if not befunde(zeile)] if isinstance(inhalt, list) else inhalt
        if isinstance(inhalt, list) and len(sauber[teil]) < len(inhalt):
            ausgenommen[teil] = len(inhalt) - len(sauber[teil])
    return sauber, ausgenommen


def _qualitaet(db, stand, felder):
    leer = [f for f in felder if not str(stand[f] or "").strip()] + [f"{k['schluessel']}.messbar" for k in stand["kriterien"] if not str(k["messbar"] or "").strip()]
    if leer:
        raise kern.Verweigert("feld_leer", felder=leer)
    texte = [stand[f] for f in felder] + [k[f] for k in stand["kriterien"] for f in ("messbar", "messung", "pruefung") if k[f]]
    genannt = {treffer.group(0): treffer.group(1) for text in texte for treffer in KENNUNG.finditer(text)}
    unbekannt = sorted(k for k, praefix in genannt.items() if db.execute(f"SELECT 1 FROM {TABELLEN[praefix]} WHERE id = ?", (k,)).fetchone() is None)
    if unbekannt:
        raise kern.Verweigert("kennung_unbekannt", kennungen=unbekannt)
    gesehen, doppelt = set(), []
    for k in stand["kriterien"]:
        wortlaut = " ".join(unicodedata.normalize("NFKC", k["messbar"]).casefold().split())
        if wortlaut in gesehen:
            doppelt.append(k["schluessel"])
        gesehen.add(wortlaut)
    if doppelt:
        raise kern.Verweigert("dublette", kriterien=doppelt)


def tor(db, ziel):
    """Das Tor vor jedem Prüflauf: erst die Sicherheit, dann die Qualität des Zieltexts."""
    import zielpruefung  # spät: zielpruefung ruft dieses Modul
    stand = zielpruefung.ziel_stand(db, ziel)
    pruefen(stand)
    _qualitaet(db, stand, zielpruefung.ZIEL_FELDER)
