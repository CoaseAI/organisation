#!/usr/bin/env python3
"""SPOT-Linter für model/ (Phase 0, Entwurf aus dem Fable-Auftrag 2026-10-31). Regeln: model/README.md LR1–LR28 (Teilmenge: LR1–LR5, LR7–LR9, LR11–LR28, dazu hier LR29–LR36; umbenannt, weil L0–L4 Autonomiestufen sind).
Aufruf aus der Repo-Wurzel: python3 -I operator/uebergabe/linter/lint_model.py .   Exit 0 = grün, 1 = Befunde. Negativtest (10 eingebaute Fehler, alle gefunden) lief im Scratch; als Test-Fixture nachzubauen.
Mit --konfiguration <pfad> zusätzlich eine Konfiguration auf Handwerte prüfen (LR31), mit --produkt <name>=<ordner> (mehrfach) zusätzlich die Pfadmuster der
Fachreviews eines anderen Produkts gegen dessen Repo (LR24), mit --regeln <datei> (höchstens einmal) zusätzlich die Fachreviews aus dem Laufbetrieb
(`./firma produkt regeln`, JSON-Liste aus {id, produkt, pfade}, S-514); ein anderer Aufruf endet mit Exit 2.
S-683: Ein Import prüft nichts und beendet den Prozess nicht. `main(argumente)` führt einen Lauf aus, gibt wie der Befehl aus und liefert den Exit-Code; jeder
Aufruf beginnt ohne Befunde. Die Listen auf Modulebene lesen Plattform und Tests aus dem Quelltext (ast), sie bleiben dort als feste Werte."""
import sys, re, glob, os, ast, fnmatch, json, plistlib, datetime
from xml.etree import ElementTree
import yaml

WERKZEUGPROFILE = {"stab", "architekt", "fuehrung", "pruefung_team", "pruefung_aussen", "umsetzung_code", "umsetzung_text"}
STANDALONE = {"pruefzelle", "fehlerinjektion", "stabs", "architekt"}   # Stellen direkt an Gruender und das Sparring

# LR22: Dieselbe Liste steht in plattformen/prueflauf.py, test_prueflauf vergleicht beide.
PRUEF_PRAEFIXE = {
    "test": (("python3", "-m", "unittest"), ("python3", "-m", "pytest"), ("npm", "test"), ("npm", "run", "test")),
    "linter": (("python3", "-m", "ruff", "check"), ("python3", "-m", "flake8"), ("npm", "run", "lint")),
    "schema": (("python3", "-m", "jsonschema"), ("check-jsonschema",)),
}

# LR27: Dieselben Listen stehen im Code (plattformen/takt.py, sitzung.py, cli.py); plattformen/tests/test_modell_je_art.py vergleicht beide.
ARBEIT_ARTEN = {"sitzung", "prueflauf", "integration", "einarbeiten", "zustimmungslauf", "messlauf", "eingang", "eingang_stab", "sitzung_beitrag", "team_pruefung",
                "abnahme", "planung_team", "planung_nachplanen", "planung_einheit", "planung_korrektur", "planung_vorlage", "nachbestellung", "feature_leer_tpo",
                "feature_leer_epo", "aussen_pruefung", "fachreview", "feature_abnahme", "go_pruefung", "umsetzung", "auftrag",
                "systemblick", "retro", "stichtag",  # 0.16.0, Baustein 2 (systemblick) und 3 (retro: Beitrag zur Team-Retro, stichtag: Prüfung am Stichtag)
                "zielblick",  # 0.16.6, OPL-51 (E-3): Zielblick des E-PO am Etappenende
                "adhoc",  # S-592: Adhoc an seinen Empfänger
                "p2_beitrag",  # S-864: Rollenbeitrag zu P2 (plattformen/p2_werkzeuge.py, ART)
                "planpruefer_bericht"}  # S-485: Bericht des Planprüfers (plattformen/planpruefung.py, ART)
ARBEIT_CODE = {"sitzung", "prueflauf", "integration", "einarbeiten", "zustimmungslauf", "messlauf"}  # ohne Modell, nie über den Launcher
ARBEIT_LETZTE_TORE = {"aussen_pruefung", "fachreview", "feature_abnahme", "go_pruefung"}  # Lesart A; go_pruefung gleich takt.GO_PRUEFUNG_MODELL
ARBEIT_OPUS = "claude-opus-5-6"
ARBEIT_BAU = {"umsetzung"}  # S-420: Bau-Läufe, Regel bau
SUBAGENT_TYPEN = {"general-purpose", "Explore", "Plan"}  # gleich profile.SUBAGENT_TYPEN (plattformen/tests/test_modellwahl.py)

# LR30: Dieselben Listen stehen in plattformen/weckregeln.py; plattformen/tests/test_weckregeln.py vergleicht.
WECK_REGELN = {"sitzung": ("teilnehmer",), "planung_einheit": ("e_po",), "planung_korrektur": ("e_po",), "planung_team": ("t_po",),
               "planung_nachplanen": ("t_po",), "planung_vorlage": ("stab",), "nachbestellung": ("bestellter_t_po",), "feature_abnahme": ("e_po",),
               "umsetzung": ("freier_t_ut",), "umsetzung_weiter": ("claim_inhaber",), "fachreview": ("fachpruefer",), "team_pruefung": ("t_am", "t_po"),
               "aussen_pruefung": ("pruefzelle",), "abnahme": ("t_po", "t_am"), "feature_leer_tpo": ("t_po",), "feature_leer_epo": ("e_po",),
               "stichtag": ("entscheider",), "eingang": ("empfaenger",), "eingang_stab": ("empfaenger",), "go_pruefung": ("stab",), "systemblick": ("e_am",),
               "zielblick": ("e_po",), "retry": ("lauf_agent",), "adhoc": ("empfaenger",),
               "p2_beitrag": ("beitragender",),  # S-864: Weckweg der Beitragenden von P2 (plattformen/p2_werkzeuge.py, ART)
               "planpruefer_bericht": ("planpruefer",)}  # S-485: Weckweg des Planprüfers (plattformen/planpruefung.py, ART)
WECK_DECKEN = ("auto", "ask")
WECK_BREMSE = ("umsetzung", "umsetzung_weiter", "fachreview", "team_pruefung", "aussen_pruefung", "abnahme", "retry")  # wecken an einer Story
WECK_OHNE = ("prueflauf", "integration", "einarbeiten", "zustimmungslauf", "messlauf")  # Arbeit ohne Modell weckt niemanden
WECK_VARIANTEN = {"eingang": ("eingang", "eingang_stab"), "feature_leer": ("feature_leer_tpo", "feature_leer_epo"), "umsetzung": ("umsetzung", "umsetzung_weiter")}

# LR28: Dieselbe Kennung `architekt-kommissarisch` steht in plattformen/cli.py (`./firma verantwortung`); plattformen/tests/test_verantwortung.py vergleicht beide.
VERANTWORTUNG_ARTEN = ("plattform", "modul", "prozess", "fachgebiet")
FACHGEBIETE = ("qualitaet-iso", "hr", "vorgaben", "prozesse")
KOMMISSARISCH = "architekt-kommissarisch"

ZEITLIMIT_MAX_S = 3600  # LR29
PROZESSE_MAX = 32  # LR22 (U14c): gleich plattformen/parallel_suite.py PROZESSE_MAX; plattformen/tests/test_parallel_suite.py vergleicht beide

# LR31
PLIST_PFAD = "bootstrap/vorlagen/de.coaseai.firma.takt.plist"
KONFIG_VORLAGE_PFAD = "bootstrap/vorlagen/konfiguration.json"
PLIST_SCHLUESSEL = {"Label": str, "ProgramArguments": list, "WorkingDirectory": str, "EnvironmentVariables": dict, "RunAtLoad": bool, "KeepAlive": dict,
                    "ThrottleInterval": int, "ExitTimeOut": int, "StandardOutPath": str, "StandardErrorPath": str}
PLIST_PLATZHALTER = {"{{FIRMA}}", "{{CLAUDE_BIN_DIR}}", "{{HOME}}"}
PLIST_BLAETTER = {"string", "integer", "real", "true", "false", "date", "data"}

# LR34 (U9a, Umzug WSL)
UNIT_ORDNER = "bootstrap/vorlagen/linux"
UNIT_TAKT = "coaseai-takt.service"
UNIT_WAECHTER = "coaseai-waechter.service"
UNIT_TIMER = "coaseai-waechter.timer"
UNIT_DATEIEN = (UNIT_TAKT, UNIT_WAECHTER, UNIT_TIMER)
# Je Datei die erlaubten Abschnitte mit ihren Schlüsseln; jeder genannte Abschnitt und Schlüssel ist Pflicht, alles andere ein Befund.
UNIT_ABSCHNITTE = {
    UNIT_TAKT: {"Unit": ("Description", "StartLimitIntervalSec"),
                "Service": ("Type", "WorkingDirectory", "ExecStart", "Environment", "Restart", "RestartSec", "KillMode", "TimeoutStopSec"),
                "Install": ("WantedBy",)},
    UNIT_WAECHTER: {"Unit": ("Description",), "Service": ("Type", "WorkingDirectory", "ExecStart", "NoNewPrivileges", "RestrictAddressFamilies", "Environment")},
    UNIT_TIMER: {"Unit": ("Description",), "Timer": ("OnBootSec", "OnUnitActiveSec"), "Install": ("WantedBy",)},
}
# Werte, die genau so stehen müssen.
UNIT_WERTE = {
    UNIT_TAKT: {("Unit", "StartLimitIntervalSec"): "0", ("Service", "Type"): "simple", ("Service", "WorkingDirectory"): "{{FIRMA}}",
                ("Service", "ExecStart"): "{{FIRMA}}/firma takt --dauer", ("Service", "Restart"): "on-failure", ("Service", "RestartSec"): "60",
                ("Service", "KillMode"): "mixed", ("Service", "TimeoutStopSec"): "60", ("Install", "WantedBy"): "default.target"},
    UNIT_WAECHTER: {("Service", "Type"): "oneshot", ("Service", "WorkingDirectory"): "{{FIRMA}}", ("Service", "ExecStart"): "{{FIRMA}}/firma waechter",
                    # S-838 (FR-330 B1): der Wächter startet den Takt (Dauerbetrieb); so eng wie die entfallene coaseai-dauerbetrieb.service
                    ("Service", "NoNewPrivileges"): "yes", ("Service", "RestrictAddressFamilies"): "AF_UNIX"},
    UNIT_TIMER: {("Timer", "OnBootSec"): "300", ("Timer", "OnUnitActiveSec"): "300", ("Install", "WantedBy"): "timers.target"},
}
UNIT_EXECSTART_TEXT = {UNIT_TAKT: "startet nicht den Wrapper mit dem Dauerlauf", UNIT_WAECHTER: "startet nicht den Wrapper mit dem Wächter"}
# Erlaubte Variablen in Environment, je mit Pflichtwert (None: frei). Jede ist Pflicht.
UNIT_VARIABLEN = {UNIT_TAKT: {"PATH": None, "PYTHONUNBUFFERED": "1", "COASE_DIENST": "coaseai-takt"},
                  UNIT_WAECHTER: {"PATH": "/usr/bin:/bin", "PYTHONUNBUFFERED": "1"},  # S-838 (FR-330 B1): PATH fest, ohne sbin
                  UNIT_TIMER: {}}
UNIT_PATH_ANFANG = {UNIT_TAKT: "{{CLAUDE_BIN_DIR}}:"}
UNIT_PLATZHALTER = {"{{FIRMA}}", "{{CLAUDE_BIN_DIR}}"}
UNIT_ENVIRONMENT = re.compile(r"([A-Z_][A-Z0-9_]*)=([^\s\"']+)")


# LR36 (S-1495, Vorlage v0.4 k1): das Dienstleisterregister. Die Klassen und Menschen stehen hier; plattformen/dienstleister.py liest das Register nur.
RICHTLINIE = "policies/security-policy.md"
DIENSTLEISTER_PFLICHT = ("id", "art", "faehigkeiten", "preis_je_einheit", "datenklasse_max", "responsible_human", "agb_pruefung", "subprozessor_freigabe",
                         "kundenmitteilung", "hosts", "kontakte")
DIENSTLEISTER_PFLICHT_JE_ART = {"modell": ("hersteller", "modell", "namen", "konto_ohne_training", "hersteller_limit_eur"),
                                "partner_kanal": ("kanal", "vertrag", "team")}
DIENSTLEISTER_KLASSEN = ("oeffentlich", "intern-unkritisch")  # `gesperrt` geht nie hinaus und ist darum keine Obergrenze
DIENSTLEISTER_MENSCHEN = ("gruender", "sparring")
DIENSTLEISTER_OHNE_KUNDEN = "keine Kunden betroffen"
DIENSTLEISTER_KONTAKTE_VERMERK = "gepflegt"
DIENSTLEISTER_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
DIENSTLEISTER_HOST = re.compile(r"(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]")


# LR32 (S-493, Z-38 A-k27, N-13): Teams, ohne die das Modell nicht gültig ist, mit ihrer Einheit. Sie stehen im Modell, nicht nur im Laufzeit-Overlay.
PFLICHT_TEAMS = {"M2": "M"}

# LR24, Pfadmuster (S-514, N-11): Das Produkt, das dieses Repo selbst ist (wie plattformen/zustimmung.py ORG_PRODUKT), und Ordner, deren Inhalt nie im Diff steht.
ORG_PRODUKT = "organisation"
LINTER_PFAD = "operator/uebergabe/linter/lint_model.py"
ORDNER_OHNE_STAND = {".git", "__pycache__", ".venv", "node_modules"}


def dateien_unter(ordner):
    """Alle Dateien im Ordner, relativ und mit `/` (Schreibweise wie im Diff). Ein Ordner ist kein Treffer. Basis ist das Dateisystem, ohne git: Der Prüflauf
    misst einen mit `git archive` ausgepackten Commit ohne .git, dort ist das der Git-Stand. Im Arbeitsordner zählen auch nicht eingecheckte Dateien."""
    gefunden = []
    for ort, unterordner, namen in os.walk(ordner):
        gefunden += [os.path.relpath(os.path.join(ort, n), ordner).replace(os.sep, "/")
                     for n in [*namen, *(u for u in unterordner if os.path.islink(os.path.join(ort, u)))]]  # ein Verweis auf einen Ordner ist in Git eine Datei
        unterordner[:] = [u for u in unterordner if u not in ORDNER_OHNE_STAND]
    return [d for d in gefunden if d != ".git"]  # im Arbeitsbaum einer Story ist .git eine Datei


def muster_ohne_treffer(muster, dateien):
    """Die Pfadmuster, die keine Datei treffen. Vergleich wie plattformen/fachreview.py `pflichten`: fnmatchcase, `*` auch über `/`."""
    return [m for m in muster if not any(fnmatch.fnmatchcase(d, m) for d in dateien)]


def enthaelt_linter(wurzel):
    """Ob dieser Linter in `wurzel` liegt (gleich unter welchem Pfad) oder `wurzel` einen an seinem festen Pfad hat: Dann ist sie das Repo, keine Teilkopie."""
    selbst, wurzel = os.path.realpath(__file__), os.path.realpath(wurzel)
    return os.path.commonpath([selbst, wurzel]) == wurzel or os.path.isfile(os.path.join(wurzel, LINTER_PFAD))


def aufruf_lesen(argumente):
    """(Repo-Wurzel, Konfiguration oder None, {Produkt: Ordner}); None bei falschem Aufruf."""
    if len(argumente) % 2 != 1:
        return None
    konfiguration, produkte = None, {}
    for name, wert in zip(argumente[1::2], argumente[2::2]):
        produkt, trenner, ordner = wert.partition("=")
        if name == "--konfiguration" and konfiguration is None:
            konfiguration = wert
        elif name == "--produkt" and trenner and produkt and ordner and produkt != ORG_PRODUKT and produkt not in produkte:
            produkte[produkt] = ordner
        else:
            return None
    return argumente[0], konfiguration, produkte


def regeln_abtrennen(argumente):
    """S-514: (übrige Argumente, Pfad aus --regeln oder None). Ein Aufruf in falscher Form bleibt unverändert, `aufruf_lesen` weist ihn ab. None, wenn
    --regeln doppelt oder leer ist."""
    if not argumente or len(argumente) % 2 != 1:
        return argumente, None
    rest, pfad = [argumente[0]], None
    for name, wert in zip(argumente[1::2], argumente[2::2]):
        if name != "--regeln":
            rest += [name, wert]
        elif pfad is not None or not wert:
            return None
        else:
            pfad = wert
    return rest, pfad


def _unit_lesen(pfad, datei):
    """(Abschnitte, Befunde) einer Unit-Datei. Abschnitte: [(Name, [(Schlüssel, Wert)])] in Dateireihenfolge, ein doppelter Abschnitt zweimal.
    Eigener Zeilenleser statt configparser (der kennt keine wiederholten Zeilen und ändert die Schreibweise). None statt der Abschnitte, wenn die Datei fehlt."""
    try:
        with open(pfad, encoding="utf-8") as fh: text = fh.read()
    except (OSError, ValueError) as e:  # ValueError: auch UnicodeDecodeError
        return None, [f"{datei}: nicht lesbar ({type(e).__name__})"]
    abschnitte, befunde = [], []
    for nr, roh in enumerate(text.splitlines(), 1):
        zeile = roh.strip()
        if not zeile or zeile.startswith(("#", ";")):
            continue
        if zeile.endswith("\\"):
            befunde.append(f"{datei}: Zeile {nr} endet mit \\ (Fortsetzung), nicht erlaubt"); continue
        if zeile.startswith("[") and zeile.endswith("]"):
            abschnitte.append((zeile[1:-1], [])); continue
        if not abschnitte:
            befunde.append(f"{datei}: Zeile {nr} außerhalb eines Abschnitts"); continue
        schluessel, trenner, wert = zeile.partition("=")
        if not trenner:
            befunde.append(f"{datei}: Zeile {nr} ohne = ({zeile})"); continue
        if not schluessel or any(z.isspace() for z in schluessel):
            befunde.append(f"{datei}: Zeile {nr}: Schlüssel leer oder mit Leerzeichen ({zeile})"); continue
        abschnitte[-1][1].append((schluessel, wert))
    return abschnitte, befunde


def unit_befunde(ordner):
    """LR34 (U9a, Umzug WSL): Befunde zu den systemd-Vorlagen in `ordner` (UNIT_DATEIEN), je Text beginnend mit dem Dateinamen, ohne Präfix LR34.
    Nur Standardbibliothek, wirft nie: jeder Lesefehler ist ein Befund. Prüft Aufbau (Abschnitte, Schlüssel, Pflicht, doppelt), feste Werte, Environment
    (Form NAME=wert, erlaubte Namen, Pflicht, doppelt, kein COASE_HOME) und in jedem Wert Platzhalter sowie ~, $ und %. wsl.conf und README.md prüft LR34 nicht."""
    befunde = []
    for datei in UNIT_DATEIEN:
        try:
            abschnitte, fehler = _unit_lesen(os.path.join(ordner, datei), datei)
        except Exception as e:  # noqa: BLE001  der Linter bricht an einer Vorlage nie ab
            befunde.append(f"{datei}: nicht lesbar ({type(e).__name__})"); continue
        befunde += fehler
        if abschnitte is None:
            continue
        erlaubt = UNIT_ABSCHNITTE[datei]
        werte, gesehen = {}, []
        for name, zeilen in abschnitte:
            if name in gesehen: befunde.append(f"{datei}: Abschnitt [{name}] doppelt")
            gesehen.append(name)
            if name not in erlaubt:
                befunde.append(f"{datei}: unbekannter Abschnitt [{name}]"); continue
            for schluessel, wert in zeilen:
                if schluessel not in erlaubt[name]:
                    zusatz = ", gehört nach [Unit]" if name == "Service" and schluessel.startswith("StartLimit") else ""
                    befunde.append(f"{datei}: unbekannter Schlüssel {schluessel} in [{name}]{zusatz}"); continue
                if (name, schluessel) in werte and schluessel != "Environment":
                    befunde.append(f"{datei}: Schlüssel {schluessel} in [{name}] doppelt"); continue
                werte.setdefault((name, schluessel), []).append(wert)
        for name, schluessel_liste in erlaubt.items():
            if name not in gesehen:
                befunde.append(f"{datei}: Abschnitt [{name}] fehlt"); continue
            for schluessel in schluessel_liste:
                if (name, schluessel) not in werte: befunde.append(f"{datei}: Pflichtschlüssel {schluessel} in [{name}] fehlt")
        for (name, schluessel), soll in UNIT_WERTE[datei].items():
            ist = werte.get((name, schluessel))
            if ist is None or ist[0] == soll:
                continue
            if schluessel == "ExecStart": befunde.append(f"{datei}: ExecStart {UNIT_EXECSTART_TEXT[datei]} ({soll})")
            else: befunde.append(f"{datei}: [{name}] {schluessel} ist nicht {soll}")
        for wert in werte.get(("Unit", "Description"), []):
            if not wert.strip(): befunde.append(f"{datei}: Description ist leer")
        variablen, namen = UNIT_VARIABLEN[datei], set()
        for wert in werte.get(("Service", "Environment"), []):
            passt = UNIT_ENVIRONMENT.fullmatch(wert)
            if not passt:
                befunde.append(f"{datei}: Environment nicht in der Form NAME=wert ({wert})"); continue
            name, inhalt = passt.groups()
            if name in namen: befunde.append(f"{datei}: Environment {name} doppelt")
            namen.add(name)
            if name == "COASE_HOME":
                befunde.append(f"{datei}: COASE_HOME setzt der Wrapper, die Zeile wirkt nicht"); continue
            if name not in variablen:
                befunde.append(f"{datei}: unbekannte Variable {name} in Environment"); continue
            if variablen[name] is not None and inhalt != variablen[name]: befunde.append(f"{datei}: Environment {name} ist nicht {variablen[name]}")
            if name == "PATH" and datei in UNIT_PATH_ANFANG and not inhalt.startswith(UNIT_PATH_ANFANG[datei]):
                befunde.append(f"{datei}: PATH beginnt nicht mit {UNIT_PATH_ANFANG[datei]}")
        if ("Service", "Environment") in werte:
            for name in variablen:
                if name not in namen: befunde.append(f"{datei}: Environment {name} fehlt")
        for (name, schluessel), liste in sorted(werte.items()):
            for wert in liste:
                rest = re.sub("|".join(map(re.escape, sorted(UNIT_PLATZHALTER))), "", wert)
                if "{" in rest or "}" in rest: befunde.append(f"{datei}: unbekannter Platzhalter in {schluessel}={wert}")
                if any(z in rest for z in "~$%"): befunde.append(f"{datei}: ~, $ oder % in {schluessel}={wert}, systemd ersetzt sie nicht wie die Shell")
    return befunde


def _ist_text(wert):
    return isinstance(wert, str) and bool(wert.strip())


def _ist_datum(wert):
    """JJJJ-MM-TT, als Datum (so liest es YAML) oder als Text. Ein Zeitpunkt ist kein Datum."""
    if isinstance(wert, str):
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", wert): return False
        try: datetime.date.fromisoformat(wert)
        except ValueError: return False
        return True
    return type(wert) is datetime.date


def _ist_textliste(wert):
    return isinstance(wert, list) and bool(wert) and all(_ist_text(x) for x in wert)


def _ist_positiv(wert):
    return isinstance(wert, (int, float)) and not isinstance(wert, bool) and 0 < wert < float("inf")


def subprozessoren_absatz(richtlinie):
    """Der Punkt 9 (Subprozessoren) der Sicherheitsrichtlinie samt Folgezeilen; "" wenn es ihn nicht gibt."""
    absatz = []
    for zeile in richtlinie.splitlines():
        if absatz and re.match(r"\s*(\d+\.\s|#)", zeile): break
        if absatz or re.match(r"9\.\s", zeile): absatz.append(zeile)
    return "\n".join(absatz)


def dienstleister_einheiten_befunde(inhalt, einheiten):
    """LR36 (S-1500, Vorlage v0.4 k2): Befunde zu model/dienstleister_einheiten.yaml (`einheiten` sind die Kennungen aus model/units/)."""
    name = "model/dienstleister_einheiten.yaml"
    if not isinstance(inhalt, dict) or set(inhalt) != {"einheiten", "offene_teilauftraege_je_dienstleister"} or not isinstance(inhalt.get("einheiten"), list):
        return [f"{name}: erwartet genau einheiten (Liste) und offene_teilauftraege_je_dienstleister"]
    befunde = [f"{name}: Einheit {e} unbekannt oder nicht zulässig" for e in inhalt["einheiten"] if not isinstance(e, str) or e == "O" or e not in einheiten]
    hoechstens = inhalt["offene_teilauftraege_je_dienstleister"]
    if type(hoechstens) is not int or hoechstens < 1:
        befunde.append(f"{name}: offene_teilauftraege_je_dienstleister ist keine ganze Zahl ab 1")
    return befunde


def dienstleister_befunde(register, richtlinie, teams):
    """LR36 (S-1495, Vorlage v0.4 k1): Befunde zu model/dienstleister.yaml (`register` ist der gelesene Inhalt, `richtlinie` der Text der
    Sicherheitsrichtlinie, `teams` die Kennungen aus model/teams/), je Text ohne Präfix LR36. Unbekanntes wird verweigert, auch ein fremdes Feld: So steht
    weder eine Adresse noch ein Sperrzustand im Repo."""
    if not isinstance(register, dict) or set(register) != {"dienstleister"} or not isinstance(register.get("dienstleister"), list):
        return ["model/dienstleister.yaml: erwartet genau den Schlüssel dienstleister mit einer Liste"]
    befunde, gesehen = [], set()
    absatz = subprozessoren_absatz(richtlinie)
    for nr, e in enumerate(register["dienstleister"], 1):
        if not isinstance(e, dict):
            befunde.append(f"Eintrag {nr}: kein Verzeichnis"); continue
        kennung = e.get("id")
        name = f"Dienstleister {kennung if _ist_text(kennung) else f'(Eintrag {nr})'}"
        def f(text, name=name): befunde.append(f"{name}: {text}")
        art = e.get("art")
        if not isinstance(art, str) or art not in DIENSTLEISTER_PFLICHT_JE_ART:
            f(f"art fehlt oder unbekannt ({art}), erlaubt: {', '.join(DIENSTLEISTER_PFLICHT_JE_ART)}")
        je_art = DIENSTLEISTER_PFLICHT_JE_ART.get(art if isinstance(art, str) else "", ())
        pflicht = (*DIENSTLEISTER_PFLICHT, *je_art)
        for feld in pflicht:
            if e.get(feld) is None or e.get(feld) == "" or e.get(feld) == [] or e.get(feld) == {}: f(f"Pflichtfeld {feld} fehlt")
        if je_art:
            for feld in sorted(map(str, set(e) - set(pflicht))): f(f"unbekanntes Feld {feld}")
        da = {feld: e[feld] for feld in pflicht if e.get(feld) not in (None, "", [], {})}
        if "id" in da:
            if not isinstance(kennung, str) or not DIENSTLEISTER_ID.fullmatch(kennung): f("id hat nicht die Form [a-z0-9][a-z0-9-]*")
            elif kennung in gesehen: f("id doppelt")
            else: gesehen.add(kennung)
        for feld in ("faehigkeiten", "namen"):
            if feld in da and not _ist_textliste(da[feld]): f(f"{feld} ist keine Liste von Texten")
        for feld in ("hersteller", "modell", "kanal"):
            if feld in da and not _ist_text(da[feld]): f(f"{feld} ist kein Text")
        preis = da.get("preis_je_einheit")
        if preis is not None and not (_ist_text(preis) or _ist_positiv(preis) or (type(preis) in (int, float) and preis == 0)):
            f("preis_je_einheit ist weder Text noch Zahl ab 0")
        if "datenklasse_max" in da and da["datenklasse_max"] not in DIENSTLEISTER_KLASSEN:
            f(f"datenklasse_max: unbekannte Klasse {da['datenklasse_max']}, erlaubt: {', '.join(DIENSTLEISTER_KLASSEN)}")
        if "responsible_human" in da and da["responsible_human"] not in DIENSTLEISTER_MENSCHEN:
            f(f"responsible_human ist {da['responsible_human']}, erlaubt: {', '.join(DIENSTLEISTER_MENSCHEN)}")
        agb = da.get("agb_pruefung")
        if agb is not None and not (isinstance(agb, dict) and set(agb) == {"datei", "datum", "pruefer"}
                                    and _ist_text(agb["datei"]) and _ist_datum(agb["datum"]) and _ist_text(agb["pruefer"])):
            f("agb_pruefung braucht genau datei, datum (JJJJ-MM-TT) und pruefer")
        if "subprozessor_freigabe" in da and not _ist_datum(da["subprozessor_freigabe"]): f("subprozessor_freigabe ist kein Datum JJJJ-MM-TT")
        kunde = da.get("kundenmitteilung")
        if kunde is not None and not (isinstance(kunde, dict) and _ist_datum(kunde.get("datum"))
                                      and ((set(kunde) == {"datum", "verweis"} and _ist_text(kunde["verweis"]))
                                           or (set(kunde) == {"datum", "vermerk"} and kunde["vermerk"] == DIENSTLEISTER_OHNE_KUNDEN))):
            f(f"kundenmitteilung braucht datum (JJJJ-MM-TT) und genau verweis oder vermerk „{DIENSTLEISTER_OHNE_KUNDEN}“")
        hosts = da.get("hosts")
        if hosts is not None and not (_ist_textliste(hosts) and all(DIENSTLEISTER_HOST.fullmatch(h) for h in hosts)):
            f("hosts ist keine Liste ganzer Hostnamen (ohne Schema, Pfad, Port und *)")
        if "kontakte" in da and da["kontakte"] != DIENSTLEISTER_KONTAKTE_VERMERK:
            f(f"kontakte ist nur der Vermerk „{DIENSTLEISTER_KONTAKTE_VERMERK}“; Adressen und Konten stehen nur in der DB")
        if art == "modell":
            if "konto_ohne_training" in da and da["konto_ohne_training"] is not True: f("konto_ohne_training ist nicht true")
            if "hersteller_limit_eur" in da and not _ist_positiv(da["hersteller_limit_eur"]): f("hersteller_limit_eur ist nicht größer 0")
        if art == "partner_kanal":
            vertrag = da.get("vertrag")
            if vertrag is not None and not (isinstance(vertrag, dict) and set(vertrag) == {"verweis", "sha256"} and _ist_text(vertrag["verweis"])
                                            and isinstance(vertrag["sha256"], str) and re.fullmatch(r"[0-9a-f]{64}", vertrag["sha256"])):
                f("vertrag braucht genau verweis und sha256 (64 Hexzeichen)")
            if "team" in da and da["team"] not in list(teams): f(f"team {da['team']} unbekannt")
        # Nennung in der Sicherheitsrichtlinie: wörtlich der Hersteller (modell) oder die id (partner_kanal); „Werkzeuganbieter laut Liste“ genügt nicht.
        feld = {"modell": "hersteller", "partner_kanal": "id"}.get(art if isinstance(art, str) else "")
        if feld and _ist_text(da.get(feld)) and not re.search(rf"(?<![\w-]){re.escape(da[feld])}(?![\w-])", absatz):
            f(f"{feld} {da[feld]} steht nicht wörtlich in {RICHTLINIE} Nr. 9")
    return befunde


def main(argumente=None):
    """Ein Lauf des Linters. `argumente` wie auf der Befehlszeile ohne Programmnamen (None: sys.argv). Gibt den Exit-Code zurück."""
    argumente = sys.argv[1:] if argumente is None else [str(a) for a in argumente]
    getrennt = regeln_abtrennen(argumente)
    aufruf = aufruf_lesen(getrennt[0]) if getrennt is not None else None
    if aufruf is None:
        print("Aufruf: lint_model.py <Repo-Wurzel> [--konfiguration <pfad>] [--produkt <name>=<ordner> ...] [--regeln <datei>]", file=sys.stderr)
        return 2
    ROOT, KONFIGURATION, PRODUKT_ORDNER = aufruf
    REGELN = getrennt[1]
    M = os.path.join(ROOT, "model")
    findings = []
    def F(rule, msg): findings.append((rule, msg))

    def load(path):
        with open(path, encoding="utf-8") as fh:
            return yaml.safe_load(fh)

    principles = load(f"{M}/principles.yaml")
    platforms = load(f"{M}/platforms.yaml")
    policies = load(f"{M}/policies/unvereinbarkeiten.yaml")
    unumstoesslich = load(f"{M}/policies/unumstoesslich.yaml")
    organisation = load(f"{M}/organisation.yaml")
    codes = load(f"{M}/codes.yaml")
    rahmen = load(f"{M}/rahmen-stabs-agent.yaml")
    kpis = load(f"{M}/kpis.yaml")
    exceptions = load(f"{M}/exceptions.yaml")
    units = {os.path.basename(p)[:-5]: load(p) for p in glob.glob(f"{M}/units/*.yaml")}
    teams = {os.path.basename(p)[:-5]: load(p) for p in glob.glob(f"{M}/teams/*.yaml")}
    blueprints = {os.path.basename(p)[:-5]: load(p) for p in glob.glob(f"{M}/blueprints/*.yaml")}
    agents = {os.path.basename(p)[:-5]: load(p) for p in glob.glob(f"{M}/agents/*.yaml")}
    gates = {os.path.basename(p)[:-5]: load(p) for p in glob.glob(f"{M}/gates/*.yaml")}
    rels = {os.path.basename(p)[:-5]: load(p) for p in glob.glob(f"{M}/relationships/*.yaml")}

    plat_ids = {p["id"] for p in platforms["platforms"]}
    kpi_ids = {k["id"] for k in kpis["kpis"]}
    pinned = {m["id"] if isinstance(m, dict) else m for m in platforms.get("model_families_pinned", [])}
    modelle = set(platforms.get("modelle_gepinnt", []))
    reserved = set(policies.get("reserved_names", []))
    reserved_except = policies.get("reserved_names_except", {}) or {}
    def is_reserved(name, link=None):
        for r in reserved:
            hit = (r.endswith(".*") and name.startswith(r[:-1])) or r == name
            if hit and link not in (reserved_except.get(r) or []): return True
        return False
    forbidden_rights = {}
    for pol in policies["policies"]:
        for link, rights in (pol.get("rechte_verboten_fuer") or {}).items():
            forbidden_rights.setdefault(link, set()).update(rights)
    pairs = set()
    for pol in policies["policies"]:
        for a, b in pol.get("pairs", []) or []:
            pairs.add(frozenset((a, b)))

    # ---- Dateinamen = id
    for coll, name in ((units, "unit"), (teams, "team"), (blueprints, "blueprint"), (agents, "agent"), (gates, "gate")):
        for fname, obj in coll.items():
            key = "unit" if name == "gate" else "id"
            if obj.get(key) != fname: F("LR7", f"{name} {fname}: Dateiname ≠ {key} ({obj.get(key)})")

    # ---- LR15 Prinzipien
    for p in principles["principles"]:
        if not p.get("checked_by"): F("LR15", f"Prinzip {p.get('id')} ohne checked_by")
        for k in ("id", "text", "herkunft"):
            if k not in p: F("LR15", f"Prinzip {p.get('id')} ohne {k}")

    # ---- LR9 Plattformen
    for p in platforms["platforms"]:
        for k in ("id", "name", "owner", "pruefer", "phase"):
            if p.get(k) is None or p.get(k) == "": F("LR9", f"Plattform {p.get('id')}: {k} fehlt")
        if p.get("owner") and p.get("owner") == p.get("pruefer"): F("LR9", f"Plattform {p['id']}: Owner = Prüfer")
        if p.get("owner") not in teams and p.get("owner") not in STANDALONE: F("LR9", f"Plattform {p['id']}: Owner {p.get('owner')} ist kein Team")

    # ---- LR22 Benannte Prüfungen (Eintrag 039). Dieselbe Liste (PRUEF_PRAEFIXE) steht in plattformen/prueflauf.py, test_prueflauf vergleicht beide.
    _pruef_ids, _nur_vor = set(), set()
    for pr in platforms.get("pruefungen") or []:
        pid = pr.get("id") if isinstance(pr, dict) else None
        if not isinstance(pid, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", pid): F("LR22", f"Prüfung {pid}: id fehlt oder ungültig"); continue
        if pid in _pruef_ids: F("LR22", f"Prüfung {pid}: id doppelt")
        _pruef_ids.add(pid)
        befehl = pr.get("befehl")
        if pr.get("art") not in PRUEF_PRAEFIXE: F("LR22", f"Prüfung {pid}: art {pr.get('art')} unbekannt")
        elif not isinstance(befehl, list) or not all(isinstance(t, str) and t for t in befehl) or not any(tuple(befehl[:len(v)]) == v for v in PRUEF_PRAEFIXE[pr["art"]]):
            F("LR22", f"Prüfung {pid}: befehl ohne erlaubtes Präfix für {pr.get('art')}")
        z = pr.get("zeitlimit_s")
        if isinstance(z, bool) or not isinstance(z, int) or not 1 <= z <= 3600: F("LR22", f"Prüfung {pid}: zeitlimit_s {z} nicht 1 bis 3600")
        _umg = pr.get("umgebung")
        if "umgebung" in pr and (not isinstance(_umg, str) or not re.fullmatch(r"pruefumgebung(-3\.[0-9]{1,2})?", _umg) or not isinstance(befehl, list) or befehl[:1] != ["python3"]):
            F("LR22", f"Prüfung {pid}: umgebung nur pruefumgebung oder pruefumgebung-3.<minor> und nur mit python3")
        elif "umgebung" in pr and not os.path.exists(f"{M}/{_umg}.txt"): F("LR22", f"Prüfung {pid}: {_umg}.txt fehlt")
        # Eintrag 042: Konfiguration aus dem Hauptzweig nur bei Ruff, als relativer Pfad ohne `..` (dieselbe Regel in plattformen/prueflauf.py).
        _konf = pr.get("konfiguration_hauptzweig")
        if "konfiguration_hauptzweig" in pr and (not isinstance(_konf, str) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._-]{0,63}(/[A-Za-z0-9_][A-Za-z0-9._-]{0,63}){0,7}", _konf)
                                                or pr.get("art") != "linter" or not isinstance(befehl, list) or tuple(befehl[:4]) != ("python3", "-m", "ruff", "check")):
            F("LR22", f"Prüfung {pid}: konfiguration_hauptzweig nur bei Ruff und nur als relativer Pfad")
        # Eintrag 052, Teil D: Eine Prüfung nur vor der Zustimmung ist nie Kriterium und nie Pflicht je Story (dieselbe Regel in plattformen/prueflauf.py: pruefung_pruefen, produkt_pruefungen).
        if "nur_vor_zustimmung" in pr and pr.get("nur_vor_zustimmung") is not True: F("LR22", f"Prüfung {pid}: nur_vor_zustimmung nur true")
        elif pr.get("nur_vor_zustimmung") is True: _nur_vor.add(pid)
        # S-425 (A-k25): prozesse 1 bis PROZESSE_MAX (U14c: 32), nur art test mit python3 -m unittest discover (nur -s, -t gleich -s, -p; dieselbe Regel in plattformen/parallel_suite.py).
        if "prozesse" in pr:
            _n = pr.get("prozesse")
            _rest = befehl[4:] if isinstance(befehl, list) and befehl[:4] == ["python3", "-m", "unittest", "discover"] else None
            _w = dict(zip(_rest[0::2], _rest[1::2])) if _rest is not None and len(_rest) % 2 == 0 else {}
            _s = _w.get("-s")
            if (isinstance(_n, bool) or not isinstance(_n, int) or not 1 <= _n <= PROZESSE_MAX or pr.get("art") != "test" or not isinstance(_s, str)
                    or _s.startswith(("/", "-")) or ".." in _s.split("/") or len(_w) * 2 != len(_rest) or set(_w) - {"-s", "-t", "-p"} or _w.get("-t", _s) != _s):
                F("LR22", f"Prüfung {pid}: prozesse nur 1 bis {PROZESSE_MAX} bei unittest discover mit -t gleich -s")
    # U14c: prozesse_max deckelt den Standard os.cpu_count unter linux und wsl (plattformen/parallel_suite.py, `prozesse_max`); fehlt er, gibt es keinen Standard.
    if "prozesse_max" in platforms:
        _pm = platforms.get("prozesse_max")
        if isinstance(_pm, bool) or not isinstance(_pm, int) or not 1 <= _pm <= PROZESSE_MAX:
            F("LR22", f"prozesse_max {_pm} nicht 1 bis {PROZESSE_MAX}")

    # ---- LR25 Pflichtprüfungen je Produkt (Eintrag 042): je Produkt einmal, nur benannte Prüfungen, mit Quelle.
    _pp_produkte = set()
    for pp in platforms.get("produkt_pruefungen") or []:
        _prod = pp.get("produkt") if isinstance(pp, dict) else None
        if not isinstance(_prod, str) or not _prod: F("LR25", f"Pflichtprüfung {pp}: produkt fehlt"); continue
        if _prod in _pp_produkte: F("LR25", f"Pflichtprüfungen {_prod}: Produkt doppelt")
        _pp_produkte.add(_prod)
        _ids = pp.get("pruefungen")
        if not isinstance(_ids, list) or not _ids or not all(isinstance(i, str) for i in _ids): F("LR25", f"Pflichtprüfungen {_prod}: pruefungen fehlen")
        else:
            for _i in _ids:
                if _i not in _pruef_ids: F("LR25", f"Pflichtprüfungen {_prod}: Prüfung {_i} unbekannt")
                elif _i in _nur_vor: F("LR25", f"Pflichtprüfungen {_prod}: Prüfung {_i} nur vor der Zustimmung, nie Pflicht je Story")  # Eintrag 052, Teil D
        if not isinstance(pp.get("quelle"), str) or not pp.get("quelle"): F("LR25", f"Pflichtprüfungen {_prod}: quelle fehlt")
        if "herkunft" in pp and pp.get("herkunft") != "geruest": F("LR25", f"Pflichtprüfungen {_prod}: herkunft {pp.get('herkunft')} unbekannt, nur geruest")  # Eintrag 052
        # Eintrag 052, Teil D: vor der Zustimmung des Architekten grün für genau den Commit (plattformen/zustimmung.py, nur für das Produkt organisation). Nur bekannte Prüfungen, nicht leer.
        # Patch 0.16.3, OPL-53: Bei anderen Produkten (coaseAI) macht die Liste die Prüfungen nur mit einem Messlauf messbar (plattformen/messlauf.py), keine Bedingung.
        _vz = pp.get("vor_zustimmung")
        if "vor_zustimmung" in pp and (not isinstance(_vz, list) or not _vz or not all(isinstance(i, str) for i in _vz) or len(set(_vz)) != len(_vz)):
            F("LR25", f"Pflichtprüfungen {_prod}: vor_zustimmung ist keine Liste von Prüfungen ohne Doppel")
        elif "vor_zustimmung" in pp:
            for _i in _vz:
                if _i not in _pruef_ids: F("LR25", f"Pflichtprüfungen {_prod}: vor_zustimmung {_i} unbekannt")
        # S-707: suiten_pfade begrenzt das Nachmessen; nur Suiten aus vor_zustimmung, je eine nicht leere Liste relativer Muster (plattformen/messlauf.py).
        if "suiten_pfade" in pp:
            _sp = pp.get("suiten_pfade")
            if not isinstance(_sp, dict) or not all(isinstance(v, list) and v and all(isinstance(x, str) and x and not x.startswith("/") and ".." not in x.split("/") for x in v) for v in _sp.values()):
                F("LR25", f"Pflichtprüfungen {_prod}: suiten_pfade ist kein Verzeichnis von Suite zu nicht leerer Liste relativer Muster")
            else:
                for _i in _sp:
                    if _i not in (_vz if isinstance(_vz, list) else []): F("LR25", f"Pflichtprüfungen {_prod}: suiten_pfade {_i} steht nicht in vor_zustimmung")

    # ---- LR24 Fachreviews (Eintrag 040): je Regel eindeutige id, Produkt, Fähigkeit und mindestens ein Pfad.
    _fr_ids = set()
    for fr in platforms.get("fachreviews") or []:
        fid = fr.get("id") if isinstance(fr, dict) else None
        if not isinstance(fid, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", fid): F("LR24", f"Fachreview {fid}: id fehlt oder ungültig"); continue
        if fid in _fr_ids: F("LR24", f"Fachreview {fid}: id doppelt")
        _fr_ids.add(fid)
        for _feld in ("produkt", "faehigkeit"):
            if not isinstance(fr.get(_feld), str) or not fr.get(_feld): F("LR24", f"Fachreview {fid}: {_feld} fehlt")
        _pf = fr.get("pfade")
        if not isinstance(_pf, list) or not _pf or not all(isinstance(x, str) and x and not x.startswith("/") and ".." not in x for x in _pf):
            F("LR24", f"Fachreview {fid}: pfade fehlen oder sind nicht relativ")

    # S-514 (N-11, Teil von Z-39 B-k6): Jedes Pfadmuster eines Fachreviews trifft mindestens eine Datei seines Produkts, sonst ist das Review eine Pflicht ohne Wirkung.
    # Prüfbar ist nur, was vorliegt: `organisation` ist dieses Repo (nur dort, wo es den Linter selbst enthält, `enthaelt_linter`; eine Teilkopie hat die Dateien nicht), ein anderes
    # Produkt nur mit --produkt. Was nicht geprüft wurde, steht als Hinweis in der Ausgabe und gilt nicht als erfüllt. Ein Produkt, das keine Pflichtprüfungen hat,
    # ist ein Befund: Sonst machte ein Tippfehler im Namen aus dem Befund einen Hinweis. Regeln aus dem Laufbetrieb (./firma produkt regeln) stehen nicht im Modell;
    # `./firma pruefen` übergibt sie mit --regeln und die Repos unter produkte/ mit --produkt (S-514, Befund der Kriterienprüfung). Ihr Produkt ist bekannt (Register).
    _pruefbar = {p: dateien_unter(o) for p, o in PRODUKT_ORDNER.items() if os.path.isdir(o)}
    if enthaelt_linter(ROOT): _pruefbar[ORG_PRODUKT] = dateien_unter(ROOT)
    for _p in sorted(set(PRODUKT_ORDNER) - set(_pruefbar)): F("LR24", f"--produkt {_p}: Ordner {PRODUKT_ORDNER[_p]} fehlt")
    _bekannt = {ORG_PRODUKT} | {p.get("produkt") for p in platforms.get("produkt_pruefungen") or [] if isinstance(p, dict) and isinstance(p.get("produkt"), str)}
    _alle_regeln = [(fr, "") for fr in platforms.get("fachreviews") or []]
    if REGELN is not None:
        try:
            with open(REGELN, encoding="utf-8") as fh: _laufbetrieb = json.load(fh)
        except (OSError, ValueError, RecursionError) as e:
            F("LR24", f"--regeln: nicht lesbar ({type(e).__name__})"); _laufbetrieb = []
        if not isinstance(_laufbetrieb, list): F("LR24", "--regeln: keine Liste von Regeln"); _laufbetrieb = []
        for fr in _laufbetrieb:
            if not isinstance(fr, dict) or not isinstance(fr.get("id"), str) or not fr["id"] or not isinstance(fr.get("produkt"), str) or not fr["produkt"]:
                F("LR24", "--regeln: Regel ohne id oder produkt"); continue
            _pf = fr.get("pfade")
            if not isinstance(_pf, list) or not _pf or not all(isinstance(x, str) and x and not x.startswith("/") and ".." not in x for x in _pf):
                F("LR24", f"Fachreview {fr['id']} (Laufbetrieb): pfade fehlen oder sind nicht relativ"); continue
            _bekannt.add(fr["produkt"])
            _alle_regeln.append((fr, " (Laufbetrieb)"))
    _ungeprueft = []
    for fr, _marke in _alle_regeln:
        if not isinstance(fr, dict) or not isinstance(fr.get("produkt"), str) or not fr["produkt"] or not isinstance(fr.get("pfade"), list): continue
        _muster = [x for x in fr["pfade"] if isinstance(x, str) and x]
        if fr["produkt"] not in _bekannt: F("LR24", f"Fachreview {fr.get('id')}{_marke}: Produkt {fr['produkt']} unbekannt, kein Pfadmuster prüfbar")
        elif fr["produkt"] in _pruefbar:
            for _m in muster_ohne_treffer(_muster, _pruefbar[fr["produkt"]]):
                F("LR24", f"Fachreview {fr.get('id')}{_marke}: Pfadmuster {_m} trifft keine Datei in {fr['produkt']}")
        else: _ungeprueft.append(f"{fr.get('id')}{_marke} in {fr['produkt']} ({', '.join(_muster)})")

    # ---- LR26 Fähigkeiten für Fachreviews (Eintrag 049): id eindeutig, hinweis und quelle Pflicht, die Quelldatei gibt es im Repo.
    _rf_ids = set()
    for rf in platforms.get("review_faehigkeiten") or []:
        rid = rf.get("id") if isinstance(rf, dict) else None
        if not isinstance(rid, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", rid): F("LR26", f"Fähigkeit {rid}: id fehlt oder ungültig"); continue
        if rid in _rf_ids: F("LR26", f"Fähigkeit {rid}: id doppelt")
        _rf_ids.add(rid)
        for _feld in ("hinweis", "quelle"):
            if not isinstance(rf.get(_feld), str) or not rf.get(_feld).strip(): F("LR26", f"Fähigkeit {rid}: {_feld} fehlt")
        _q = rf.get("quelle")
        if isinstance(_q, str) and _q.strip() and (_q.startswith("/") or ".." in _q.split("/") or not os.path.isfile(os.path.join(ROOT, _q))):
            F("LR26", f"Fähigkeit {rid}: Quelle {_q} fehlt im Repo")

    # ---- LR27, Teil Nachfolger (Entscheidung 123): `modell_nachfolger` bildet abgelöste auf gepinnte Modelle derselben Familie ab (kern.modell_von)
    _nachf = platforms.get("modell_nachfolger", {})
    if not isinstance(_nachf, dict): F("LR27", "modell_nachfolger ist keine Tabelle"); _nachf = {}
    for alt, neu in _nachf.items():
        if alt in modelle: F("LR27", f"modell_nachfolger {alt}: das abgelöste Modell ist noch gepinnt")
        if neu not in modelle: F("LR27", f"modell_nachfolger {alt}: Nachfolger {neu} nicht gepinnt")
        if str(alt).split("-")[:2] != str(neu).split("-")[:2]: F("LR27", f"modell_nachfolger {alt}: Nachfolger {neu} aus anderer Familie")

    # ---- LR27 Modell je Art der Arbeit (0.15.0, Baustein a, A3): `arbeit` in platforms.yaml nennt jede Art, die Takt, Sitzung und CLI erzeugen, genau einmal,
    # mit gültiger Regel und gepinntem Modell; die letzten Tore (Lesart A) sind fest Opus, Mechanisches ist code. Die Listen ARBEIT_* stehen oben.
    _arbeit = platforms.get("arbeit")
    _arbeit_ids = set()
    if not isinstance(_arbeit, list): F("LR27", "arbeit fehlt oder ist keine Liste")
    for ar in _arbeit if isinstance(_arbeit, list) else []:
        aid = ar.get("id") if isinstance(ar, dict) else None
        if not isinstance(aid, str) or not aid: F("LR27", f"Art {aid}: id fehlt"); continue
        if aid in _arbeit_ids: F("LR27", f"Art {aid}: id doppelt")
        _arbeit_ids.add(aid)
        if aid not in ARBEIT_ARTEN: F("LR27", f"Art {aid}: erzeugt kein Weg der Plattform")
        _regel = ar.get("regel")
        if _regel not in ("code", "hoechstens", "fest", "rolle", "bau"): F("LR27", f"Art {aid}: regel {_regel} unbekannt"); continue
        if _regel in ("hoechstens", "fest") and ar.get("modell") not in modelle: F("LR27", f"Art {aid}: modell {ar.get('modell')} nicht gepinnt")
        if _regel in ("code", "rolle", "bau") and "modell" in ar: F("LR27", f"Art {aid}: modell nur bei hoechstens oder fest")
        if (_regel == "bau") != (aid in ARBEIT_BAU): F("LR27", f"Art {aid}: regel bau nur und immer für Bau-Arten")
        # S-420 (E-6, R-9): stark steht fest nur an den letzten Toren (Prüfer), sonst höchstens mittel
        if _regel == "fest" and aid not in ARBEIT_LETZTE_TORE: F("LR27", f"Art {aid}: fest nur für Prüfer an den letzten Toren")
        if _regel == "hoechstens" and ar.get("modell") == ARBEIT_OPUS: F("LR27", f"Art {aid}: stark nur für Prüfer, Mandatsausnahme oder Vertrauensbasis")
        if (_regel == "code") != (aid in ARBEIT_CODE): F("LR27", f"Art {aid}: regel code nur und immer für die Schritte ohne Modell")
        if aid in ARBEIT_LETZTE_TORE and (_regel != "fest" or ar.get("modell") != ARBEIT_OPUS): F("LR27", f"Art {aid}: letztes Tor, nur fest {ARBEIT_OPUS}")
        if not isinstance(ar.get("grund"), str) or not ar.get("grund").strip(): F("LR27", f"Art {aid}: grund fehlt")
    for _fehlt in sorted(ARBEIT_ARTEN - _arbeit_ids): F("LR27", f"Art {_fehlt}: fehlt in arbeit")
    # S-420 (E-6, R-9): modellwahl. Eine Ausnahme gilt nur, wenn das Mandat selbst sie nennt (Zeile `Modellausnahme (E-6): <agent>`).
    _mw = platforms.get("modellwahl")
    if not isinstance(_mw, dict): F("LR27", "modellwahl fehlt oder ist keine Zuordnung")
    else:
        if _mw.get("mittel") not in modelle or _mw.get("stark") not in modelle or _mw.get("mittel") == _mw.get("stark"):
            F("LR27", "modellwahl: mittel und stark verschieden und gepinnt")
        if _mw.get("stark") != ARBEIT_OPUS: F("LR27", f"modellwahl: stark ist {ARBEIT_OPUS}")
        _basis = _mw.get("vertrauensbasis")
        _regel_ids = {r.get("id") for r in platforms.get("fachreviews") or [] if isinstance(r, dict) and r.get("faehigkeit") == "security_review"}
        if not isinstance(_basis, list) or not _basis: F("LR27", "modellwahl: vertrauensbasis fehlt oder ist leer")
        else:
            for _b in _basis:
                if _b not in _regel_ids: F("LR27", f"modellwahl: vertrauensbasis {_b} ist keine Sicherheitsregel in fachreviews")
        _ausnahmen = _mw.get("ausnahmen")
        if not isinstance(_ausnahmen, list): F("LR27", "modellwahl: ausnahmen ist keine Liste")
        for _a in _ausnahmen if isinstance(_ausnahmen, list) else []:
            if not isinstance(_a, dict) or not all(isinstance(_a.get(k), str) and _a.get(k).strip() for k in ("agent", "mandat", "grund")):
                F("LR27", f"modellwahl: Ausnahme {_a} braucht agent, mandat und grund"); continue
            _yaml_pfad = os.path.join(ROOT, "model", "agents", f"{_a['agent']}.yaml")
            _mandat_pfad = os.path.join(ROOT, _a["mandat"].split("@")[0])
            if not re.fullmatch(r"[a-z0-9-]+", _a["agent"]) or not os.path.isfile(_yaml_pfad):
                F("LR27", f"modellwahl: Ausnahme für unbekannten Agenten {_a['agent']}"); continue
            with open(_yaml_pfad, encoding="utf-8") as _f:
                if (yaml.safe_load(_f) or {}).get("mandate") != _a["mandat"]: F("LR27", f"modellwahl: {_a['agent']} hat nicht das Mandat {_a['mandat']}"); continue
            _text = ""
            if os.path.isfile(_mandat_pfad):
                with open(_mandat_pfad, encoding="utf-8") as _f: _text = _f.read()
            if f"Modellausnahme (E-6): {_a['agent']}" not in [z.strip() for z in _text.splitlines()]:
                F("LR27", f"modellwahl: Mandat {_a['mandat']} nennt keine Ausnahme für {_a['agent']}")
    # S-420 (R-30): subagenten sind Daten; nur die eingebauten Typen (profile.SUBAGENT_TYPEN), je Typ eine Zeile mit Grund.
    _sub = platforms.get("subagenten")
    if not isinstance(_sub, list) or not _sub: F("LR27", "subagenten fehlt oder ist leer")
    _sub_typen = [z.get("typ") if isinstance(z, dict) else None for z in _sub] if isinstance(_sub, list) else []
    for _i, _t in enumerate(_sub_typen):
        if _t not in SUBAGENT_TYPEN: F("LR27", f"subagenten: Typ {_t} nicht erlaubt")
        elif _t in _sub_typen[:_i]: F("LR27", f"subagenten: Typ {_t} doppelt")
        elif not isinstance(_sub[_i].get("grund"), str) or not _sub[_i]["grund"].strip(): F("LR27", f"subagenten: Typ {_t} ohne grund")

    # ---- LR30 Weck-Tabelle (S-418, Z-38 A-k17): `wecken` in platforms.yaml hat je Weckregel genau eine gültige Zeile. Eine Weckregel ohne Zeile ist ein Befund, auch
    # eine Art, die Takt oder Planung im Quelltext neu erzeugen. Die Listen WECK_* stehen oben.
    _wecken = platforms.get("wecken")
    _weck_ids = set()
    if not isinstance(_wecken, list): F("LR30", "wecken fehlt oder ist keine Liste")
    for wz in _wecken if isinstance(_wecken, list) else []:
        wid = wz.get("id") if isinstance(wz, dict) else None
        if not isinstance(wid, str) or wid not in WECK_REGELN: F("LR30", f"Weckregel {wid}: der Code kennt sie nicht"); continue
        if wid in _weck_ids: F("LR30", f"Weckregel {wid}: Zeile doppelt")
        _weck_ids.add(wid)
        if wz.get("wer") not in WECK_REGELN[wid]: F("LR30", f"Weckregel {wid}: wer {wz.get('wer')} kann der Code nicht, erlaubt {list(WECK_REGELN[wid])}")
        if not isinstance(wz.get("weckt"), bool): F("LR30", f"Weckregel {wid}: weckt ist nicht true oder false")
        if not isinstance(wz.get("wann"), str) or not wz.get("wann").strip(): F("LR30", f"Weckregel {wid}: wann fehlt")
        if wid.startswith("feature_leer_"):
            if type(wz.get("ab_durchgang")) is not int or wz.get("ab_durchgang") < 1: F("LR30", f"Weckregel {wid}: ab_durchgang fehlt oder keine ganze Zahl ab 1")
        elif "ab_durchgang" in wz: F("LR30", f"Weckregel {wid}: ab_durchgang nur bei feature_leer_*")
        if wid.startswith("eingang"):
            _dk = wz.get("decken")
            if not isinstance(_dk, list) or not _dk or not all(x in WECK_DECKEN for x in _dk): F("LR30", f"Weckregel {wid}: decken fehlt oder nicht aus {list(WECK_DECKEN)}")
        elif "decken" in wz: F("LR30", f"Weckregel {wid}: decken nur bei eingang*")
        if wid in WECK_BREMSE:  # S-461 (G-11, GC-Z05): die Weckbremse als Daten
            _br = wz.get("bremse")
            if not isinstance(_br, dict) or set(_br) != {"hoechstens", "fenster_minuten"} or not all(type(x) is int and x >= 1 for x in _br.values()):
                F("LR30", f"Weckregel {wid}: bremse fehlt oder nennt nicht hoechstens und fenster_minuten als ganze Zahlen ab 1")
        elif "bremse" in wz: F("LR30", f"Weckregel {wid}: bremse nur bei {list(WECK_BREMSE)}")
    for _fehlt in sorted(set(WECK_REGELN) - _weck_ids): F("LR30", f"Weckregel {_fehlt}: ohne Zeile der Weck-Tabelle")
    for _datei, _muster in (("takt.py", r'_arbeit\(\s*"([a-z_]+)"'), ("planung.py", r'arbeit\.append\(\(\s*"([a-z_]+)"'),
                            ("planpruefung.py", r'^ART = "([a-z_]+)"')):  # S-485: die Art des Weckwegs steht als Konstante
        _quelle = os.path.join(ROOT, "plattformen", _datei)
        if not os.path.isfile(_quelle): continue  # Kopie nur mit model/ in den Tests des Linters
        with open(_quelle, encoding="utf-8") as _f: _arten = set(re.findall(_muster, _f.read(), re.M))
        for _art in sorted(_arten - set(WECK_OHNE)):
            for _regel in WECK_VARIANTEN.get(_art, (_art,)):
                if _regel not in _weck_ids: F("LR30", f"Weckregel {_regel} (plattformen/{_datei}): ohne Zeile der Weck-Tabelle")

    # ---- LR28 Fachlich Verantwortliche und Playbooks (0.16.0, Baustein 1): model/verantwortung.yaml ist die einzige Quelle. Jedes Element hat genau einen Eintrag,
    # jeder Eintrag ein Element, einen bekannten Verantwortlichen (Agent aus model/agents/ oder kommissarisch der Architekt) und ein vorhandenes Playbook oder keins.
    # Lücken (kommissarisch, ohne Playbook) sind kein Befund, sondern eine gezählte Hinweisliste vor der Zeile `Befunde:`. Elemente: Plattformen (platforms),
    # Module plattformen/*.py ohne Tests, Prozesse aus model/processes/ (noch keine), die festen Fachgebiete. Die Listen und KOMMISSARISCH stehen oben.
    _pl_ordner = os.path.join(ROOT, "plattformen")
    _elemente = ({("plattform", p) for p in plat_ids} | {("fachgebiet", f) for f in FACHGEBIETE}
                 | {("modul", f"plattformen/{n}") for n in (os.listdir(_pl_ordner) if os.path.isdir(_pl_ordner) else [])
                    if n.endswith(".py") and not n.startswith("test_") and os.path.isfile(os.path.join(_pl_ordner, n))}
                 | {("prozess", os.path.basename(p)[:-5]) for p in glob.glob(f"{M}/processes/*.yaml")})
    _hinweise = {"kommissarisch": [], "ohne Playbook": []}
    _vpfad = f"{M}/verantwortung.yaml"
    _register = load(_vpfad) if os.path.isfile(_vpfad) else None
    if not isinstance(_register, dict) or not isinstance(_register.get("eintraege"), list): F("LR28", "model/verantwortung.yaml fehlt oder ohne Liste eintraege")
    else:
        _gesehen = set()
        for ve in _register["eintraege"]:
            el, art = (ve.get("element"), ve.get("art")) if isinstance(ve, dict) else (None, None)
            if not isinstance(el, str) or not el or art not in VERANTWORTUNG_ARTEN: F("LR28", f"Eintrag {el}: element fehlt oder art {art} unbekannt"); continue
            if (art, el) in _gesehen: F("LR28", f"{art} {el}: Eintrag doppelt")
            _gesehen.add((art, el))
            if (art, el) not in _elemente: F("LR28", f"{art} {el}: Element gibt es nicht")
            wer = ve.get("fachlich_verantwortlich")
            if wer != KOMMISSARISCH and wer not in agents: F("LR28", f"{art} {el}: fachlich_verantwortlich {wer} unbekannt")
            pb = ve.get("playbook") or ""
            if not isinstance(pb, str) or (pb and (pb.startswith("/") or ".." in pb.split("/") or not os.path.isfile(os.path.join(ROOT, pb)))):
                F("LR28", f"{art} {el}: Playbook {pb} fehlt im Repo")
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(ve.get("stand"))): F("LR28", f"{art} {el}: stand {ve.get('stand')} nicht JJJJ-MM-TT")
            if wer == KOMMISSARISCH: _hinweise["kommissarisch"].append(el)
            if not pb: _hinweise["ohne Playbook"].append(el)
        for art, el in sorted(_elemente - _gesehen): F("LR28", f"{art} {el}: ohne Eintrag in model/verantwortung.yaml")

    # ---- LR12 KPIs
    for k in kpis["kpis"]:
        for key in ("id", "definition", "quelle", "akteur", "sichtbar_fuer"):
            if not k.get(key): F("LR12", f"KPI {k.get('id')}: {key} fehlt")
        for pid in re.findall(r"\bP\d+\b", str(k.get("quelle", ""))):
            if pid not in plat_ids: F("LR7", f"KPI {k['id']}: Plattform {pid} unbekannt")

    # ---- LR14 Ausnahmen
    for e in exceptions.get("exceptions") or []:
        for key in ("regel", "ausnahme", "warum", "begrenzt_durch", "ablauf", "freigabe"):
            if not e.get(key): F("LR14", f"Ausnahme '{e.get('ausnahme','?')[:40]}': {key} fehlt")

    # ---- Blueprints: LR4, LR8, Pflichtfelder
    for bid, b in blueprints.items():
        for key in ("id", "version", "typ", "chain_links", "autonom", "freigabe", "tabu", "modell", "werkzeuge"):
            if key not in b: F("LR1", f"Blueprint {bid}: {key} fehlt")
        for spalte in ("autonom", "freigabe", "entscheidet_im_rahmen", "leitstand_verben"):
            for name in b.get(spalte) or []:
                for link in b.get("chain_links", []):
                    if is_reserved(name, link): F("LR4", f"Blueprint {bid}: reservierter Name {name} in {spalte} (Link {link})")
        for link in b.get("chain_links", []):
            for name in (b.get("autonom") or []) + (b.get("freigabe") or []) + (b.get("entscheidet_im_rahmen") or []):
                if name in forbidden_rights.get(link, set()): F("LR3", f"Blueprint {bid}: {link} mit verbotenem Recht {name}")
        for h in b.get("irreversible_handlungen") or []:
            if h.get("risikoklasse") == "R3" and not h.get("auftragstyp"): F("LR8", f"Blueprint {bid}: R3-Handlung {h.get('handlung')} ohne Auftragstyp")
            if h.get("handlung") in (b.get("autonom") or []): F("LR8", f"Blueprint {bid}: R3-Handlung {h.get('handlung')} in autonom")
        if "perspective_default" not in b: F("LR1", f"Blueprint {bid}: perspective_default fehlt")
        if b.get("modell") not in modelle: F("LR16", f"Blueprint {bid}: Modell {b.get('modell')} nicht gepinnt")
        if b.get("werkzeuge") not in WERKZEUGPROFILE: F("LR21", f"Blueprint {bid}: Werkzeugprofil {b.get('werkzeuge')} unbekannt")
        for pr in pairs:
            if pr <= set(b.get("chain_links", [])): F("LR2", f"Blueprint {bid}: hält unvereinbare Glieder {sorted(pr)}")

    # ---- Agenten: LR1, LR2, LR3, LR7, LR16
    identities = {}
    for aid, a in agents.items():
        for key in ("id", "blueprint", "team", "unit", "mandate", "chain_link", "identity", "model_family", "responsible_human", "kill_switch", "status"):
            if key not in a: F("LR1", f"Agent {aid}: {key} fehlt")
        # blueprint@version
        bp, _, ver = str(a.get("blueprint", "")).partition("@")
        if bp not in blueprints: F("LR7", f"Agent {aid}: Blueprint {bp} unbekannt")
        elif str(blueprints[bp].get("version")) != ver: F("LR7", f"Agent {aid}: Blueprint {bp}@{ver} ≠ {blueprints[bp].get('version')}")
        elif a.get("chain_link") not in blueprints[bp].get("chain_links", []): F("LR7", f"Agent {aid}: chain_link {a.get('chain_link')} nicht in Blueprint {bp}")
        # mandate
        mpath, _, mver = str(a.get("mandate", "")).partition("@")
        mfile = os.path.join(ROOT, mpath)
        if not os.path.isfile(mfile): F("LR1", f"Agent {aid}: Mandatsdatei {mpath} fehlt")
        else:
            with open(mfile, encoding="utf-8") as _f: head = _f.read(600)
            mv = re.search(r"Version:\s*([\d.]+)", head)
            if not mv or mv.group(1) != mver: F("LR7", f"Agent {aid}: Mandat {mpath}@{mver} ≠ {mv.group(1) if mv else '?'}")
            if a.get("status") == "active" and "Freigegeben: ______" in head: F("LR1", f"Agent {aid}: active, Mandat nicht freigegeben")
        # team/unit
        if a.get("team") is not None and a["team"] not in teams: F("LR7", f"Agent {aid}: Team {a['team']} unbekannt")
        if a.get("unit") not in units and a.get("unit") not in STANDALONE: F("LR7", f"Agent {aid}: Einheit {a.get('unit')} unbekannt")
        if a.get("team") and teams.get(a["team"], {}).get("unit") != a.get("unit"): F("LR7", f"Agent {aid}: Team {a['team']} liegt nicht in Einheit {a.get('unit')}")
        # identity
        ident = a.get("identity")
        if ident in identities: F("LR2", f"Agent {aid}: Identität {ident} auch bei {identities[ident]}")
        identities[ident] = aid
        # LR3: Rechte, die für den Link verboten sind, dürfen nicht fehlen in incompatible_with (Policy-Generator), und nie in stufe1/2 des Blueprints
        links = blueprints.get(bp, {}).get("chain_links", [a.get("chain_link")])
        for link in links:
            for r in forbidden_rights.get(link, set()):
                if r not in (a.get("incompatible_with") or []): F("LR3", f"Agent {aid}: {link} ohne Sperre {r} in incompatible_with")
            # unvereinbare Glieder dürfen nicht in incompatible_with fehlen (UV1)
            for pr in pairs:
                if link in pr:
                    other = next(iter(pr - {link}))
                    if other.startswith("K") and other not in links and other not in (a.get("incompatible_with") or []): F("LR2", f"Agent {aid}: {link} ohne Sperre {other} (UV1)")
        # LR16
        if a.get("model_family") not in pinned: F("LR16", f"Agent {aid}: model_family {a.get('model_family')} nicht gepinnt")
        if a.get("modell") and a.get("modell") not in modelle: F("LR16", f"Agent {aid}: Modell {a.get('modell')} nicht gepinnt")
        # kill switch
        ks = re.match(r"(P\d+):disable\((.+)\)", str(a.get("kill_switch", "")))
        if not ks or ks.group(1) not in plat_ids or ks.group(2) != aid: F("LR7", f"Agent {aid}: kill_switch {a.get('kill_switch')} ungültig")
        # perspective
        p = a.get("perspective") or {}
        if set(p) != {"style", "experience", "orientation", "initiative"}: F("LR1", f"Agent {aid}: perspective unvollständig {sorted(p)}")
        if a.get("responsible_human") != "Gruender": F("LR1", f"Agent {aid}: responsible_human ≠ Gruender")

    # ---- Teams: LR7, LR11
    for tid, t in teams.items():
        for key in ("id", "unit", "zweck", "po_agent", "teamcoach_agent", "umsetzung", "mandate"):
            if key not in t: F("LR1", f"Team {tid}: {key} fehlt")
        if t.get("unit") not in units: F("LR7", f"Team {tid}: Einheit {t.get('unit')} unbekannt")
        for ag in [t.get("po_agent"), t.get("teamcoach_agent")] + list(t.get("umsetzung") or []):
            if ag not in agents: F("LR7", f"Team {tid}: Agent {ag} fehlt in agents/")
            elif agents[ag].get("team") != tid: F("LR7", f"Team {tid}: Agent {ag} trägt team={agents[ag].get('team')}")
        if t.get("po_agent") in agents and agents[t["po_agent"]].get("chain_link") != "K2": F("LR7", f"Team {tid}: PO {t['po_agent']} nicht K2")
        if t.get("teamcoach_agent") in agents and agents[t["teamcoach_agent"]].get("chain_link") != "K5A": F("LR7", f"Team {tid}: Teamcoach nicht K5A")
        if not t.get("po_agent") or not t.get("teamcoach_agent"): F("LR17", f"Team {tid}: PO oder Agility Master fehlt")
        if len(t.get("umsetzung") or []) > 7: F("LR17", f"Team {tid}: Umsetzungsteam mit {len(t['umsetzung'])} Agenten, höchstens 7")
        if not t.get("umsetzung"): F("LR17", f"Team {tid}: Umsetzungsteam leer")
        mpath = str(t.get("mandate", "")).partition("@")[0]
        if not os.path.isfile(os.path.join(ROOT, mpath)): F("LR7", f"Team {tid}: Mandat {mpath} fehlt")
        # Eintrag 052 (e049-5): produkte ist optional, sonst eine Liste von Produktnamen ohne Doppel (Form wie prueflauf.NAME). Ob es das Produkt gibt, prüft ./firma pruefen.
        if "produkte" in t:
            _tp = t.get("produkte")
            if not isinstance(_tp, list) or not _tp or not all(isinstance(x, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", x) for x in _tp) or len(set(_tp)) != len(_tp):
                F("LR7", f"Team {tid}: produkte ist keine Liste gültiger Produktnamen ohne Doppel")

    # ---- Units: LR11
    for uid, u in units.items():
        for key in ("id", "name", "linie", "tandem", "teams", "mehrwertfunktionen"):
            if key not in u: F("LR1", f"Einheit {uid}: {key} fehlt")
        for mf in u.get("mehrwertfunktionen") or []:
            if not mf.get("kpi"): F("LR11", f"Einheit {uid}: Mehrwertfunktion '{mf.get('funktion')}' ohne Kennzahl")
            elif mf["kpi"] not in kpi_ids: F("LR7", f"Einheit {uid}: Kennzahl {mf['kpi']} nicht in kpis.yaml")
        for t in u.get("teams") or []:
            if t not in teams: F("LR7", f"Einheit {uid}: Team {t} fehlt")
            elif teams[t].get("unit") != uid: F("LR7", f"Einheit {uid}: Team {t} trägt unit={teams[t].get('unit')}")
        team_members = set()
        for t in u.get("teams") or []:
            tt = teams.get(t, {})
            team_members |= {tt.get("po_agent"), tt.get("teamcoach_agent"), *(tt.get("umsetzung") or [])}
        for role in ("po_agent", "teamcoach_agent"):
            ag = (u.get("tandem") or {}).get(role)
            if ag not in agents: F("LR7", f"Einheit {uid}: Tandem-Agent {ag} fehlt")
            else:
                if ag in team_members or agents[ag].get("team"): F("LR11", f"Einheit {uid}: Tandem-Agent {ag} gehört zu einem Team (UV7)")
                if agents[ag].get("unit") != uid: F("LR7", f"Einheit {uid}: Tandem-Agent {ag} trägt unit={agents[ag].get('unit')}")
        po, tc = (u.get("tandem") or {}).get("po_agent"), (u.get("tandem") or {}).get("teamcoach_agent")
        if po in agents and tc in agents and agents[po].get("perspective", {}).get("style") == agents[tc].get("perspective", {}).get("style"):
            F("LR11", f"Einheit {uid}: Tandem mit gleichem Denkstil (09 12.4)")

    # ---- LR32 Pflichtteams (S-493, Z-38 A-k27, N-13): LR7 und LR17 sehen nur, was noch im Modell steht. Ein Team, das überall zugleich fehlt (Teamdatei, Eintrag
    # in der Einheit, Agenten), meldet nur diese Regel. Checked by: operator/uebergabe/linter/test_lint_model.py, plattformen/tests/test_modell_echt.py.
    for tid, uid in PFLICHT_TEAMS.items():
        t = teams.get(tid)
        if not isinstance(t, dict): F("LR32", f"Pflichtteam {tid}: fehlt in model/teams/")
        else:
            if t.get("unit") != uid: F("LR32", f"Pflichtteam {tid}: unit {t.get('unit')} statt {uid}")
            if not t.get("umsetzung"): F("LR32", f"Pflichtteam {tid}: umsetzung ist leer")
            for ag in [t.get("po_agent"), t.get("teamcoach_agent")] + list(t.get("umsetzung") or []):
                if not ag or ag not in agents: F("LR32", f"Pflichtteam {tid}: Agent {ag} fehlt in model/agents/")
                elif agents[ag].get("team") != tid: F("LR32", f"Pflichtteam {tid}: Agent {ag} trägt team={agents[ag].get('team')}")
        if tid not in ((units.get(uid) or {}).get("teams") or []): F("LR32", f"Pflichtteam {tid}: steht nicht in Einheit {uid}")

    # ---- LR23 Prüfumgebung: nur name==version mit sha256-Prüfsummen, keine Optionen, keine Quellen (Eintrag 039, Nachtrag; Richtung Gruender 2026-11-04)
    # Eintrag 042: dieselben Regeln für jede Sperrdatei pruefumgebung-3.<minor>.txt.
    for _pu in sorted([f"{M}/pruefumgebung.txt"] + [f"{M}/{n}" for n in os.listdir(M) if re.fullmatch(r"pruefumgebung-3\.[0-9]{1,2}\.txt", n)]):
        if not os.path.exists(_pu):
            continue
        _pn = os.path.basename(_pu)
        _zeile = re.compile(r"[a-z0-9][a-z0-9._-]*==[A-Za-z0-9.+!_-]+(\s+--hash=sha256:[0-9a-f]{64})+")
        _namen = []
        with open(_pu, encoding="utf-8") as _f: _sperre = _f.read()
        for _roh in re.sub(r"\\\n", " ", _sperre).splitlines():
            _z = _roh.split("#", 1)[0].strip()
            if not _z:
                continue
            if not _zeile.fullmatch(_z): F("LR23", f"{_pn}: Zeile ohne Pin und Prüfsumme oder mit Option: {_z[:60]}")
            else: _namen.append(_z.split("==")[0])
        if len(_namen) != len(set(_namen)): F("LR23", f"{_pn}: Paket doppelt")
        if not _namen: F("LR23", f"{_pn}: leer")

    # ---- LR18 Planung: Ziele ohne Zeitraum, Etappen 2 bis 4, höchstens 4 Sprints je Etappe (Richtung Gruender 2026-11-04, ändert N20; Eintrag 038)
    if not organisation.get("version"): F("LR18", "organisation.yaml ohne version")
    plan = organisation.get("planung") or {}
    if plan.get("etappen") != [1, 12]: F("LR18", f"planung.etappen ist {plan.get('etappen')}, nicht [1, 12] (0.18.2, Richtung Gruender 2026-11-25)")
    if plan.get("sprints_je_etappe") != 8: F("LR18", f"planung.sprints_je_etappe ist {plan.get('sprints_je_etappe')}, nicht 8 (0.18.2, Richtung Gruender 2026-11-25)")
    for veraltet in ("unternehmensziele_monate", "unternehmensiteration"):
        if veraltet in organisation: F("LR18", f"organisation.yaml: {veraltet} ist überholt, Ziele haben keinen Zeitraum")
    for uid, u in units.items():
        if "takt" in u: F("LR18", f"Einheit {uid}: Feld takt ist überholt, Etappen haben keine Dauer")
    for tname, t in teams.items():
        if "takt" in t: F("LR18", f"Team {tname}: Feld takt ist überholt, Sprints haben keine Dauer")

    # ---- LR19 Unumstößliche Regeln
    for r in unumstoesslich.get("regeln") or []:
        for key in ("id", "regel", "festgelegt_von", "gilt_fuer", "status"):
            if not r.get(key): F("LR19", f"Unumstößliche Regel {r.get('id')}: {key} fehlt")
        if r.get("status") not in ("gilt", "vorschlag"): F("LR19", f"Unumstößliche Regel {r.get('id')}: Status {r.get('status')} unbekannt")

    # ---- LR20 Codes, Rahmen
    _ids = [c.get("id") for c in codes.get("codes") or []]
    if len(_ids) != len(set(_ids)): F("LR20", "Codes nicht eindeutig")
    for c in codes.get("codes") or []:
        if c.get("decke") not in ("auto", "ask", "decke"): F("LR20", f"Code {c.get('id')}: Decke {c.get('decke')} unbekannt")
    for v in rahmen.get("verben") or []:
        for key in ("id", "wirkung", "grenze"):
            if not v.get(key): F("LR20", f"Rahmen: Verb {v.get('id')}: {key} fehlt")
        if is_reserved(v.get("id", ""), "DEC"): F("LR4", f"Rahmen: Verb {v.get('id')} ist reserviert")

    # ---- Gates
    for gid, g in gates.items():
        for key in ("unit", "stufe", "kriterien", "ergebnis", "gesetzt_von"):
            if key not in g: F("LR1", f"Gate {gid}: {key} fehlt")
        if g.get("unit") not in units: F("LR7", f"Gate {gid}: Einheit unbekannt")
        if g.get("ergebnis") not in ("offen", "bestanden", "nicht bestanden"): F("LR1", f"Gate {gid}: ergebnis {g.get('ergebnis')} unbekannt")
        if g.get("ergebnis") != "offen" and not g.get("gesetzt_von"): F("LR1", f"Gate {gid}: Ergebnis ohne Menschen")

    # ---- Relationships: LR5, LR7
    for rid, r in rels.items():
        for party in r.get("parties") or []:
            if party not in teams and party not in units: F("LR7", f"Beziehung {rid}: Partei {party} unbekannt")
        order = {"ask": 0, "auto": 1}
        for c in r.get("codes") or []:
            if order.get(c.get("autonomy"), 0) > order.get(c.get("ceiling"), 0): F("LR5", f"Beziehung {rid}: {c.get('code')} autonomy über ceiling")

    # ---- LR13 (grob): Zahlen mit Währung oder Zeitstempel in Agenten/Teams/Einheiten
    for coll in (agents, teams, units):
        for fid, obj in coll.items():
            s = yaml.safe_dump(obj, allow_unicode=True)
            if re.search(r"\b\d{4}-\d{2}-\d{2}T", s) or re.search(r"\d+\s?(EUR|USD|€)", s): F("LR13", f"{fid}: Ist-Wert im Modell?")

    # ---- LR29 Testkarte (Z-38 A-k24 Teil 1): model/testkarte.yaml ordnet jede Testdatei einem Bereich oder dem Querschnittssatz zu und nennt je Teil der Zielkriterien die
    # Testknoten. Nur dort, wo es plattformen/tests gibt (die Gründungsvorlage hat keine); ein Zeitlimit über 3600 s in platforms.yaml ist immer ein Befund (N-10).
    # Checked by: operator/uebergabe/linter/test_lint_model.py (Testkarte), plattformen/tests/test_testkarte.py.
    def _zeitlimits(obj, pfad="platforms.yaml"):
        if isinstance(obj, dict):
            if "zeitlimit_s" in obj and not (isinstance(obj["zeitlimit_s"], int) and not isinstance(obj["zeitlimit_s"], bool) and 0 < obj["zeitlimit_s"] <= ZEITLIMIT_MAX_S):
                F("LR29", f"{pfad} {obj.get('id', obj.get('produkt', '?'))}: zeitlimit_s {obj['zeitlimit_s']} über {ZEITLIMIT_MAX_S} s oder keine positive Ganzzahl")
            for k, v in obj.items(): _zeitlimits(v, pfad)
        elif isinstance(obj, list):
            for v in obj: _zeitlimits(v, pfad)
    _zeitlimits(platforms)
    def _treffer(muster):
        return sorted(os.path.relpath(p, ROOT) for p in glob.glob(os.path.join(ROOT, muster)) if os.path.isfile(p))
    def _knoten_gibt_es(knoten):
        teile = str(knoten).split("::")
        datei = os.path.join(ROOT, teile[0])
        if not teile[0] or os.path.isabs(teile[0]) or ".." in teile[0].split("/") or not os.path.isfile(datei): return False
        if len(teile) == 1: return True
        try:
            with open(datei, encoding="utf-8") as fh: baum = ast.parse(fh.read())
        except (OSError, SyntaxError, ValueError): return False
        ebene = baum.body
        for name in teile[1:]:
            gefunden = next((n for n in ebene if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name), None)
            if gefunden is None: return False
            ebene = gefunden.body
        return True
    def _testbasis_gleich(basis):
        """N-10: Die feste Testbasis ist gleich platforms.yaml (Suiten, vor_zustimmung, Befehle); jede Testdatei liegt in genau einer Suite."""
        je_id = {p.get("id"): p for p in platforms.get("pruefungen") or [] if isinstance(p, dict)}
        befehl = {i: [str(x) for x in p.get("befehl") or []] for i, p in je_id.items()}
        ist = sorted(str(i) for i, b in befehl.items() if "unittest" in b and "plattformen/tests" in b)
        soll = sorted(str(s) for s in basis["suiten"])
        if soll != ist: F("LR29", f"testkarte: testbasis.suiten {soll} ist ungleich den unittest-Suiten über plattformen/tests in platforms.yaml {ist}")
        zeile = next((z for z in platforms.get("produkt_pruefungen") or [] if isinstance(z, dict) and z.get("produkt") == "organisation"), {})
        vor = basis.get("vor_zustimmung")
        if not isinstance(vor, list) or not vor or not all(isinstance(x, str) for x in vor): F("LR29", "testkarte: testbasis.vor_zustimmung fehlt oder keine Liste von Kennungen"); return
        if len(set(vor)) != len(vor) or vor != zeile.get("vor_zustimmung"):
            F("LR29", f"testkarte: testbasis.vor_zustimmung {vor} ist ungleich platforms.yaml produkt_pruefungen organisation {zeile.get('vor_zustimmung')}")
        for s in soll:
            if s not in vor: F("LR29", f"testkarte: testbasis.suiten {s} fehlt in testbasis.vor_zustimmung")
        fest = basis.get("befehle")
        if not isinstance(fest, dict): F("LR29", "testkarte: testbasis.befehle fehlt oder ist kein Verzeichnis von Suite zu Befehl"); return
        if set(map(str, fest)) != set(vor): F("LR29", f"testkarte: testbasis.befehle nennt {sorted(map(str, fest))}, nicht die Suiten aus testbasis.vor_zustimmung {sorted(vor)}")
        for s, b in fest.items():
            if b != (je_id.get(s) or {}).get("befehl"): F("LR29", f"testkarte: testbasis.befehle {s} ist ungleich dem Befehl in platforms.yaml")
        muster = {s: befehl[s][befehl[s].index("-p") + 1] if "-p" in befehl[s][:-1] else "test*.py" for s in ist}
        for datei in sorted(n for n in os.listdir(_tests_ordner) if n.startswith("test_") and n.endswith(".py")):
            in_suiten = [s for s, m in muster.items() if fnmatch.fnmatchcase(datei, m)]
            if len(in_suiten) != 1: F("LR29", f"Testdatei plattformen/tests/{datei}: in {len(in_suiten)} Suiten der Testbasis statt in genau einer {in_suiten}")
    _tests_ordner = os.path.join(ROOT, "plattformen", "tests")
    _karte_pfad = f"{M}/testkarte.yaml"
    if os.path.isdir(_tests_ordner) and not os.path.isfile(_karte_pfad): F("LR29", "model/testkarte.yaml fehlt, plattformen/tests hat Testdateien")
    elif os.path.isfile(_karte_pfad):
        _karte = load(_karte_pfad)
        _hat_tests = os.path.isdir(_tests_ordner)
        if not isinstance(_karte, dict): F("LR29", "model/testkarte.yaml ist kein Verzeichnis von Schlüsseln"); _karte = {}
        _bereiche = _karte.get("bereiche")
        if not isinstance(_bereiche, list) or not _bereiche: F("LR29", "testkarte: bereiche fehlt oder leer"); _bereiche = []
        _abgedeckt = set()
        _bids = []
        for _b in _bereiche:
            _bid = _b.get("id") if isinstance(_b, dict) else None
            if not isinstance(_bid, str) or not _bid: F("LR29", "testkarte: Bereich ohne id"); continue
            if _bid in _bids: F("LR29", f"testkarte: Bereich {_bid}: id doppelt")
            _bids.append(_bid)
            for _feld in ("module", "tests"):
                _liste = _b.get(_feld)
                if not isinstance(_liste, list) or not _liste or not all(isinstance(x, str) and x for x in _liste): F("LR29", f"testkarte: Bereich {_bid}: {_feld} fehlt oder keine Liste von Mustern"); continue
                for _m in _liste:
                    if os.path.isabs(_m) or ".." in _m.split("/"): F("LR29", f"testkarte: Bereich {_bid}: Muster {_m} unsicher"); continue
                    if _hat_tests:
                        _t = _treffer(_m)
                        if not _t: F("LR29", f"testkarte: Bereich {_bid}: {_feld} {_m} trifft keine Datei")
                        elif _feld == "tests": _abgedeckt.update(_t)
        _quer = _karte.get("querschnitt")
        if not isinstance(_quer, dict): F("LR29", "testkarte: querschnitt fehlt"); _quer = {}
        for _schl in ("linter", "wege_matrix", "statisch"):  # S-685: genau diese drei; die früheren Versionsdateien stehen in Bereichen
            _liste = _quer.get(_schl)
            if not isinstance(_liste, list) or not _liste or not all(isinstance(x, str) and x for x in _liste): F("LR29", f"testkarte: querschnitt {_schl} fehlt oder keine Liste von Mustern"); continue
            for _m in _liste:
                if os.path.isabs(_m) or ".." in _m.split("/"): F("LR29", f"testkarte: querschnitt {_schl}: Muster {_m} unsicher"); continue
                if _hat_tests:
                    _t = _treffer(_m)
                    if not _t: F("LR29", f"testkarte: querschnitt {_schl}: {_m} trifft keine Datei")
                    else: _abgedeckt.update(_t)
        if _hat_tests:
            for _d in sorted(n for n in os.listdir(_tests_ordner) if n.startswith("test_") and n.endswith(".py")):
                if f"plattformen/tests/{_d}" not in _abgedeckt: F("LR29", f"Testdatei plattformen/tests/{_d}: ohne Bereich in model/testkarte.yaml")
        _basis = _karte.get("testbasis")
        if not isinstance(_basis, dict) or not isinstance(_basis.get("suiten"), list) or not _basis["suiten"]: F("LR29", "testkarte: testbasis.suiten fehlt oder leer")
        else:
            _pruefungen_ids = {p.get("id") for p in platforms.get("pruefungen") or [] if isinstance(p, dict)}
            for _s in _basis["suiten"]:
                if _s not in _pruefungen_ids: F("LR29", f"testkarte: testbasis.suiten {_s} steht nicht in platforms.yaml (pruefungen)")
            if _basis.get("zeitlimit_max_s") != ZEITLIMIT_MAX_S: F("LR29", f"testkarte: testbasis.zeitlimit_max_s ist {_basis.get('zeitlimit_max_s')}, nicht {ZEITLIMIT_MAX_S}")
            if _hat_tests: _testbasis_gleich(_basis)
        _kriterien = _karte.get("kriterien")
        if not isinstance(_kriterien, list) or not _kriterien: F("LR29", "testkarte: kriterien fehlt oder leer"); _kriterien = []
        for _k in _kriterien:
            _kname = f"{_k.get('ziel')} {_k.get('kriterium')}" if isinstance(_k, dict) else "?"
            if not isinstance(_k, dict) or not _k.get("ziel") or not _k.get("kriterium") or not isinstance(_k.get("teile"), list) or not _k["teile"]:
                F("LR29", f"testkarte: Kriterium {_kname}: ziel, kriterium oder teile fehlt"); continue
            for _t in _k["teile"]:
                _tname = f"{_kname} Teil {_t.get('teil')}" if isinstance(_t, dict) else f"{_kname} Teil ?"
                if not isinstance(_t, dict) or not _t.get("teil") or not _t.get("text"): F("LR29", f"testkarte: {_tname}: teil oder text fehlt"); continue
                _knoten = _t.get("knoten")
                if not isinstance(_knoten, list) or not _knoten: F("LR29", f"testkarte: {_tname}: ohne Testknoten"); continue
                for _n in _knoten:
                    if _hat_tests and not _knoten_gibt_es(_n): F("LR29", f"testkarte: {_tname}: Knoten {_n} gibt es nicht")

    # ---- LR31 Takt-Plist und Konfiguration (Z-38 A-k18, S-422). Die Plist-Vorlage des Takt-Dienstes besteht einen strengen Parser: wohlgeformtes XML (auch die
    # Kommentare), nur die bekannten Elemente, kein doppelter Schlüssel, nur die bekannten Schlüssel und Platzhalter; plistlib allein überliest das meiste davon.
    # `max_parallel` kommt aus kern.py: Weder die Konfigurationsvorlage noch eine mit `--konfiguration <pfad>` genannte Konfiguration nennt den Wert (jeder Wert ist
    # ein Handwert, auch der Standard). Die Konfiguration der laufenden Firma prüft nur, wer sie so nennt. Jeder Lese- oder Parserfehler ist ein Befund, kein Abbruch.
    # Nur dort, wo es bootstrap/ gibt. Checked by: operator/uebergabe/linter/test_lint_model.py, plattformen/tests/test_plist_vorlage.py.
    def _plist_baum(knoten, ort):
        """Fehler im Aufbau eines Elements der Plist, als Texte."""
        if knoten.tag in PLIST_BLAETTER:
            return [f"{ort}: <{knoten.tag}> mit Unterelement"] if len(knoten) else []
        if knoten.tag not in ("dict", "array"): return [f"{ort}: unbekanntes Element <{knoten.tag}>"]
        fehler = [f"{ort}: Text zwischen den Elementen"] if any((t or "").strip() for t in [knoten.text, *(k.tail for k in knoten)]) else []
        kinder = list(knoten)
        if knoten.tag == "array":
            return fehler + [f for n, k in enumerate(kinder) for f in _plist_baum(k, f"{ort}[{n}]")]
        if len(kinder) % 2: return fehler + [f"{ort}: <dict> ohne Paare aus <key> und Wert"]
        namen = set()
        for schluessel, wert in zip(kinder[0::2], kinder[1::2]):
            if schluessel.tag != "key" or len(schluessel): fehler.append(f"{ort}: <{schluessel.tag}> statt <key>"); continue
            name = schluessel.text or ""
            if name in namen: fehler.append(f"{ort}: Schlüssel {name} doppelt")
            namen.add(name)
            fehler += _plist_baum(wert, f"{ort}.{name}")
        return fehler
    def _texte(wert):
        if isinstance(wert, str): return [wert]
        if isinstance(wert, dict): return [t for w in wert.values() for t in _texte(w)]
        if isinstance(wert, list): return [t for w in wert for t in _texte(w)]
        return []
    def _takt_plist_pruefen(pfad):
        try:
            with open(pfad, "rb") as fh: roh = fh.read()
            wurzel = ElementTree.fromstring(roh)
            inhalt = plistlib.loads(roh, fmt=plistlib.FMT_XML)
        except Exception as e:  # noqa: BLE001  Datei und Parser werfen verschiedene Fehler (OSError, ParseError, ExpatError, ValueError, AttributeError)
            F("LR31", f"{PLIST_PFAD}: nicht lesbar ({type(e).__name__}: {e})"); return
        if wurzel.tag != "plist" or wurzel.get("version") != "1.0" or [k.tag for k in wurzel] != ["dict"] or not isinstance(inhalt, dict):
            F("LR31", f"{PLIST_PFAD}: Wurzel ist nicht <plist version=\"1.0\"> mit genau einem <dict>"); return
        aufbau = _plist_baum(wurzel[0], "dict")
        for fehler in aufbau: F("LR31", f"{PLIST_PFAD}: {fehler}")
        for name in sorted(set(inhalt) - set(PLIST_SCHLUESSEL)): F("LR31", f"{PLIST_PFAD}: unbekannter Schlüssel {name}")
        for name, typ in PLIST_SCHLUESSEL.items():
            if type(inhalt.get(name)) is not typ: F("LR31", f"{PLIST_PFAD}: Schlüssel {name} fehlt oder ist nicht vom Typ {typ.__name__}")
        if inhalt.get("Label") != "de.coaseai.firma.takt": F("LR31", f"{PLIST_PFAD}: Label ist nicht de.coaseai.firma.takt")
        if inhalt.get("ProgramArguments") != ["{{FIRMA}}/firma", "takt", "--dauer"]: F("LR31", f"{PLIST_PFAD}: ProgramArguments startet nicht den Dauerlauf des Takts")
        if inhalt.get("KeepAlive") != {"SuccessfulExit": False}: F("LR31", f"{PLIST_PFAD}: KeepAlive ist nicht SuccessfulExit false")
        umgebung = inhalt.get("EnvironmentVariables")
        if isinstance(umgebung, dict) and not all(isinstance(w, str) for w in umgebung.values()): F("LR31", f"{PLIST_PFAD}: EnvironmentVariables nur mit <string>")
        for text in _texte(inhalt):
            rest = re.sub("|".join(map(re.escape, sorted(PLIST_PLATZHALTER))), "", text)
            if "{" in rest or "}" in rest: F("LR31", f"{PLIST_PFAD}: unbekannter Platzhalter in {text}")
            elif "~" in rest or "$" in rest: F("LR31", f"{PLIST_PFAD}: ~ oder $ in {text}, launchd ersetzt beides nicht")
    def _konfiguration_pruefen(pfad, name):
        try:
            with open(pfad, encoding="utf-8") as fh: werte = json.load(fh)
        except (OSError, ValueError, RecursionError) as e:
            F("LR31", f"{name}: nicht lesbar ({type(e).__name__})"); return
        if not isinstance(werte, dict): F("LR31", f"{name}: kein JSON-Objekt")
        elif "max_parallel" in werte: F("LR31", f"{name}: Handwert max_parallel; den Wert liefert kern.py, die Zeile entfernen")
    if os.path.isdir(os.path.join(ROOT, "bootstrap")):
        _takt_plist_pruefen(os.path.join(ROOT, PLIST_PFAD))
        _konfiguration_pruefen(os.path.join(ROOT, KONFIG_VORLAGE_PFAD), KONFIG_VORLAGE_PFAD)
        for text in unit_befunde(os.path.join(ROOT, UNIT_ORDNER)): F("LR34", text)  # LR34 (U9a, Umzug WSL): systemd-Units für Linux
    if KONFIGURATION is not None:
        _konfiguration_pruefen(KONFIGURATION, "Konfiguration (--konfiguration)")

    # LR36 (S-1495): Dienstleisterregister. Pflicht dort, wo das Modul liegt, das es liest; eine Kopie nur mit model/ (Tests des Linters) hat es nicht.
    _register_pfad = f"{M}/dienstleister.yaml"
    if os.path.isfile(_register_pfad):
        try:
            _richtlinie_pfad = os.path.join(ROOT, RICHTLINIE)
            _richtlinie = ""
            if os.path.isfile(_richtlinie_pfad):
                with open(_richtlinie_pfad, encoding="utf-8") as fh: _richtlinie = fh.read()
            for text in dienstleister_befunde(load(_register_pfad), _richtlinie, teams): F("LR36", text)
        except (OSError, ValueError, yaml.YAMLError) as e:  # ValueError: auch ein unmögliches Datum
            F("LR36", f"model/dienstleister.yaml: nicht lesbar ({type(e).__name__})")
    elif os.path.isfile(os.path.join(ROOT, "plattformen", "dienstleister.py")):
        F("LR36", "model/dienstleister.yaml fehlt")
    _einheiten_pfad = f"{M}/dienstleister_einheiten.yaml"  # S-1500: die für Teilaufträge zugelassenen Einheiten
    if os.path.isfile(_einheiten_pfad):
        try:
            for text in dienstleister_einheiten_befunde(load(_einheiten_pfad), units): F("LR36", text)
        except (OSError, ValueError, yaml.YAMLError) as e:
            F("LR36", f"model/dienstleister_einheiten.yaml: nicht lesbar ({type(e).__name__})")

    # LR35 (OPL-345, S-1316):Jede E16-Kennung ist höchstens einmal als Tabellenzeile unter decisions/ (samt Unterordnern) vergeben. Vergeben ist sie, wo sie in
    # der ersten Zelle einer Zeile steht; Verweise im Text und in späteren Zellen zählen nicht. Fehlt decisions/, läuft os.walk leer: kein Befund.
    _e16 = {}
    for _ordner, _unter, _dateien in os.walk(os.path.join(ROOT, "decisions")):
        _unter.sort()
        for _name in sorted(_dateien):
            if not _name.endswith(".md"): continue
            _pfad = os.path.join(_ordner, _name)
            _rel = os.path.relpath(_pfad, ROOT).replace(os.sep, "/")
            try:
                with open(_pfad, encoding="utf-8-sig") as fh: _text = fh.read()
            except (OSError, ValueError) as e:
                F("LR35", f"{_rel}: nicht lesbar ({type(e).__name__})"); continue
            for _nr, _zeile in enumerate(_text.splitlines(), 1):
                _treffer = re.match(r"[ \t]*\|[ \t*_`]*(E16-\d+[a-z]?)(?![0-9A-Za-z-])", _zeile)
                if _treffer: _e16.setdefault(_treffer.group(1), []).append(f"{_rel}:{_nr}")
    for _kennung, _stellen in sorted(_e16.items()):
        if len(_stellen) > 1: F("LR35", f"{_kennung}: {len(_stellen)}-mal als Tabellenzeile vergeben ({', '.join(_stellen)})")

    # LR33 (S-615, G-64): Form von plattformen/verblint.json. Ob jedes Verb im Code existiert, prüft plattformen/verblint.py.
    # S-615 (G-63 Teil C): Der Feldsatz ist gleich verblint.FELDER, mit `einstieg` und `sender` für den Nachrichtenweg aus dem Code. Kein Import, der Linter läuft mit -I.
    _verb_felder = {"handlung", "verb", "verb_art", "nachricht", "an", "grund", "einstieg", "sender"}
    _verb_pfad = os.path.join(ROOT, "plattformen", "verblint.json")
    if os.path.isfile(_verb_pfad):
        try:
            with open(_verb_pfad, encoding="utf-8") as fh: _verb = json.load(fh)
        except (OSError, ValueError, RecursionError) as e:
            F("LR33", f"plattformen/verblint.json: nicht lesbar ({type(e).__name__})"); _verb = {"handlungen": []}
        _zeilen = _verb.get("handlungen") if isinstance(_verb, dict) else None
        if not isinstance(_zeilen, list): F("LR33", "plattformen/verblint.json: handlungen ist keine Liste"); _zeilen = []
        _gesehen = set()
        for _z in _zeilen:
            if not isinstance(_z, dict) or set(_z) != _verb_felder or not isinstance(_z["handlung"], str):
                F("LR33", f"plattformen/verblint.json: Zeile ohne die Felder {', '.join(sorted(_verb_felder))}"); continue
            if _z["handlung"] in _gesehen: F("LR33", f"{_z['handlung']}: Zeile doppelt")
            _gesehen.add(_z["handlung"])
            if not _z["verb"] and (_z["verb_art"] != "offen" or not _z["grund"]): F("LR33", f"{_z['handlung']}: ohne Verb")
            if not _z["nachricht"] and not _z["grund"]: F("LR33", f"{_z['handlung']}: ohne Nachricht und ohne Grund")

    print(f"Dateien: {len(principles['principles'])} Prinzipien,{len(platforms['platforms'])} Plattformen, {len(policies['policies'])} Policies, "
          f"{len(units)} Einheiten, {len(teams)} Teams, {len(blueprints)} Blueprints, {len(agents)} Agenten, {len(kpi_ids)} Kennzahlen, "
          f"{len(rels)} Beziehungen, {len(gates)} Gates")
    _luecken = set(_hinweise["kommissarisch"]) | set(_hinweise["ohne Playbook"])
    print(f"Hinweis LR28: {len(_luecken)} Lücken im Register der Verantwortung, kein Befund")
    for _art, _liste in _hinweise.items():
        print(f"Hinweis LR28: {_art} ({len(_liste)}): {', '.join(_liste) or '-'}")
    for _u in _ungeprueft:
        print(f"Hinweis LR24: Pfadmuster nicht geprüft, Dateien liegen nicht vor: {_u}")
    for rule, msg in sorted(findings):
        print(f"{rule}: {msg}")
    print(f"Befunde: {len(findings)}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
