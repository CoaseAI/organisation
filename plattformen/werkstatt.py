"""0.15.0, Baustein b (e049-19, Option A): Kein Agent schreibt ins Git-Verzeichnis eines Produkts.

Die Sandbox sperrt `./produkte` (`bootstrap/erzeugen.sandbox`, B1). Damit schreibt kein Bash-Prozess eines Agenten mehr Hooks, Refs, Objekte oder Konfiguration
unter `produkte/<p>/.git`, auch nicht das Git-Verzeichnis seines Arbeitsbaums (`produkte/<p>/.git/worktrees/<n>`). Den Arbeitsbaum selbst
(`werkstatt/<story>/<produkt>`) ändert der T-UT weiter mit Write, Edit und seinen Skripten. Committen und Einarbeiten laufen nur noch über zwei Werkzeuge der
Plattform backlog, außerhalb der Sandbox (B2):

- `commit_erstellen(eintrag_id, fence, produkt, nachricht, entfernen)`: der ganze Arbeitsbaum nach `.gitignore` als ein Commit auf `story/<story>`. Autor ist der
  Agent (`<kennung> <kennung@agenten.coaseai.invalid>`), Committer die Identität der Firma (`integration.firmen_identitaet`, wie beim Einarbeiten des Takts).
  Steht eine Einarbeitung offen (B3, `MERGE_HEAD` im Git-Verzeichnis des Arbeitsbaums), schließt der Commit sie mit zwei Eltern ab. O186: `entfernen` (optional)
  löscht vorher Dateien des Arbeitsbaums, der einzige Weg dazu (`rm` und `git rm` sind gesperrt). O186e: auch ungetrackte und ignorierte Dateien; nur
  solche und sonst nichts zu committen, bleibt das Löschen ohne Commit (`nur_entfernt`, Nachweis `backlog.entfernen`).
- `einarbeiten_anfordern(eintrag_id, fence, produkt, quelle)`: bringt den Hauptzweig (`quelle` main) oder den Stand des Gerüsts (`quelle` geruest,
  `refs/geruest/kopf`) in den Story-Zweig. Nachfahre: Fast-Forward. Ohne Konflikt: Merge-Commit. Mit Konflikt: Marken im Arbeitsbaum, `MERGE_HEAD` gemerkt,
  der T-UT löst sie mit Write und Edit und schließt mit `commit_erstellen` ab (B3). Die Sperrliste des Takts gilt hier nicht (B7): Das Fachreview nach Pfad
  prüft danach. `quelle` buendel:<kopf> (BP2-S2.1, S-1256, ADR 134) bringt ein übernommenes Bündel (`refs/buendel/<kopf>`) in den Story-Zweig, nur wenn die
  Story diesen Ref nennt, immer als Merge-Commit und nie als Fast-Forward.

Den Zustand einer offenen Einarbeitung hält die Datei `MERGE_HEAD` im geprüften Git-Verzeichnis des Arbeitsbaums, kein Feld der Datenbank. Unter B1 schreibt
sie nur die Plattform. Git kennt die Datei (`git status` zeigt den offenen Merge), und der Takt arbeitet darüber nicht ein (`integration.VORGAENGE`,
`vorgang_offen`). Die Pfade mit Konflikt rechnet `commit_erstellen` aus `merge-tree` neu, statt sie zu speichern.

Jeder git-Aufruf hier läuft nach `prueflauf.git_konfiguration_pruefen`, mit `sicherung.git_umgebung`, dem geprüften Git-Verzeichnis (`prueflauf.git_orte`,
B5), ohne Hooks (`integration.OHNE_HOOKS`) und ohne System- und Benutzerkonfiguration (`OHNE_FREMDE_KONFIGURATION`, seit sicherheit-b-3 zentral in
`sicherung.git_umgebung`): `add -A` und `read-tree -u` lesen `.gitattributes` aus dem Baum des Agenten, und ein Filter aus der Konfiguration des Menschen
liefe sonst mit seinen Rechten (Bestandsaufnahme b, Risiko 3).
Beide Werkzeuge laufen in einer Transaktion: Sie serialisiert gegen den Takt (`integration.einarbeiten`) und die Abnahme (`integration.vorspulen`).
Dieses Modul importiert nicht `backlog` (`backlog` importiert es und führt seine Werkzeuge in `backlog.WERKZEUGE`, wie `messlauf`).
"""
import contextlib
import fnmatch
import hashlib
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import aussen
import bus
import detail
import entscheidungspflicht
import festpruefung
import integration
import kern
import messlauf
import planung
import prueflauf
import sicherung
import weckregeln

QUELLEN = {"main": "Hauptzweig des Produkts", "geruest": integration.GERUEST_REF}
# BP2-S2.1 (S-1256): die dritte Quelle `buendel:<kopf>`. Den Ref legt nur der Gründer an (`einspielen.BUENDEL_REF`, gleich geprüft in test_bp2_s21_buendel_einarbeiten).
BUENDEL_QUELLE = "buendel:"
BUENDEL_REF = "refs/buendel/"
BUENDEL_FELDER = ("was", "braucht", "eingang")  # Felder der Story, in denen der Kopf als `refs/buendel/<kopf>` stehen muss
AGENTEN_DOMAIN = "agenten.coaseai.invalid"  # RFC 2606: nie zustellbar; nie die Adresse eines Menschen
NACHRICHT_MAX = 4000  # Zeichen der Commit-Nachricht
# B5, Risiko 3: ohne `/etc/gitconfig` und ohne `~/.gitconfig` des Menschen. Blinde Sicherheitsprüfung 0.15.0, sicherheit-b-3: Das gilt jetzt für jedes git der
# Plattform ohne Netz, zentral in `sicherung.git_umgebung` (dazu System-Attribute, `core.attributesFile` und `core.excludesFile`). Der Name bleibt für Doku
# und Tests; `_git` setzt ihn zusätzlich, falls die zentrale Umgebung je wegfiele (doppelt hält besser).
OHNE_FREMDE_KONFIGURATION = dict(sicherung.GIT_OHNE_FREMDE_VARIABLEN)
# B3: Marken, die `merge-tree` in eine Datei mit Konflikt schreibt, am Zeilenanfang. `=======` allein zählt nicht: Es ist auch eine Überschrift in Markdown.
MARKE = re.compile(rb"^(<{7}|>{7})( |$)", re.M)
MERGE_DATEIEN = ("MERGE_HEAD", "MERGE_MSG", "MERGE_MODE")  # was `einarbeiten_anfordern` schreibt und `commit_erstellen` räumt
ANDERE_VORGAENGE = tuple(v for v in integration.VORGAENGE if v != "MERGE_HEAD")


def _git(ordner, *teile, zeit=120):
    prueflauf.git_konfiguration_pruefen(ordner)
    umgebung = {**sicherung.git_umgebung(), **prueflauf.git_orte(ordner), **OHNE_FREMDE_KONFIGURATION}
    return subprocess.run(["git", "-C", str(ordner), *integration.OHNE_HOOKS, *teile], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          stdin=subprocess.DEVNULL, env=umgebung, timeout=zeit)


def produkt_waehlen(m, wer, produkt):
    """Das Produkt für `arbeitsbaum_anlegen`, `commit_erstellen` und `einarbeiten_anfordern`, nach denselben Regeln: nennt das Team Produkte, nur diese
    (Eintrag 049); ein Produkt aus dem Gerüst nur, wenn das Team es nennt (Eintrag 052); ohne Angabe das einzige. Verweigert `produkt_nicht_im_team`,
    `produkt_fehlt`, `produkt_ungueltig`, `produkt_unbekannt`."""
    ordner = kern.home() / "produkte"
    produkte = sorted(p.name for p in ordner.iterdir() if (p / ".git").exists()) if ordner.is_dir() else []
    im_team = m["teams"].get(wer.get("team") or "", {}).get("produkte")  # Eintrag 049, offene Frage 5: Teams ohne das Feld wie bisher
    if isinstance(im_team, list) and im_team:
        if not produkt and len(im_team) == 1:
            produkt = im_team[0]
        if produkt and produkt not in im_team:
            raise kern.Verweigert("produkt_nicht_im_team", erlaubt=list(im_team))
        produkte = [p for p in produkte if p in im_team]
    # Eintrag 052: Ein Produkt aus dem Gerüst (Kopie von geruest/) bekommt nur ein Team, das es in `produkte` nennt, auch nicht bei automatischer Wahl.
    # Ein Agent ohne Team nennt keines.
    gesperrt = integration.produkte_aus_geruest(m) - set(im_team if isinstance(im_team, list) else [])
    produkte = [p for p in produkte if p not in gesperrt]
    if produkt in gesperrt:
        raise kern.Verweigert("produkt_nicht_im_team", erlaubt=produkte)
    if not produkt and len(produkte) == 1:
        produkt = produkte[0]
    if not produkt:
        raise kern.Verweigert("produkt_fehlt", produkte=produkte)
    if not prueflauf.NAME.fullmatch(produkt):
        raise kern.Verweigert("produkt_ungueltig")
    if not (ordner / produkt / ".git").exists():
        raise kern.Verweigert("produkt_unbekannt", produkte=produkte)
    return produkt


def _claim(db, eintrag_id, fence, wer):
    """Claim und Fence wie bei `bericht_abgeben`: Nur wer die Story gezogen hat, mit dem aktuellen Fence, vor Ablauf und vor dem fertigen Bericht. Danach
    gilt der berichtete Stand (Eintrag 040); ein neuer Commit gäbe die Story nur mit `stand_geaendert` zurück."""
    eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (eintrag_id,)).fetchone()
    if eintrag is None or eintrag["ebene"] != "story":
        raise kern.Verweigert("eintrag_unbekannt", id=eintrag_id)
    if eintrag["claim_agent"] != wer["id"] or eintrag["status"] not in ("gezogen", "in_arbeit"):
        raise kern.Verweigert("kein_claim")
    if eintrag["fence"] != fence:
        raise kern.Verweigert("fence_veraltet", aktuell=eintrag["fence"])
    if kern.zeit_lesen(eintrag["claim_ablauf"]) <= kern.jetzt():
        raise kern.Verweigert("claim_abgelaufen")
    if eintrag["bericht_fertig"]:
        raise kern.Verweigert("bericht_bereits_fertig", ersatz="Der berichtete Stand gilt. Kommt die Story zurück, ziehst du sie neu und committest dann.")
    return eintrag


def _arbeitsbaum(story, produkt):
    """(Ordner, geprüftes Git-Verzeichnis) des Arbeitsbaums `werkstatt/<story>/<produkt>`, nur aus Dateien (`prueflauf.arbeitsbaum_gitdir`)."""
    if not prueflauf.STORY.fullmatch(story or ""):
        raise kern.Verweigert("eintrag_unbekannt", id=story)
    basis = kern.home() / "werkstatt" / story
    ordner = basis / produkt
    if basis.is_symlink() or ordner.is_symlink() or not ordner.is_dir() or not os.path.lexists(ordner / ".git"):
        raise kern.Verweigert("arbeitsbaum_fehlt", produkte=[produkt], ersatz="Erst `arbeitsbaum_anlegen` für dieses Produkt.")
    gitdir = prueflauf.arbeitsbaum_gitdir(ordner, produkt)
    if gitdir is None:
        raise kern.Verweigert("fremder_arbeitsbaum", produkt=produkt)
    return ordner, gitdir


def _ref(ordner, ref):
    antwort = _git(ordner, "rev-parse", "--verify", "-q", f"{ref}^{{commit}}")
    wert = antwort.stdout.strip() if antwort.returncode == 0 else ""
    return wert if prueflauf.COMMIT.fullmatch(wert) else ""


def _kopf(ordner, story):
    """Der Commit auf `story/<story>`; HEAD muss symbolisch dorthin zeigen (`falscher_zweig`) und einen Commit haben (`kein_commit`)."""
    zweig = _git(ordner, "symbolic-ref", "-q", "HEAD")
    if zweig.returncode != 0 or zweig.stdout.strip() != f"refs/heads/story/{story}":
        raise kern.Verweigert("falscher_zweig", erwartet=f"story/{story}")
    alt = _ref(ordner, "HEAD")
    if not alt:
        raise kern.Verweigert("kein_commit")
    return alt


def _offene_einarbeitung(gitdir):
    """Commit aus `MERGE_HEAD`, "" ohne. Eine Datei, die keinen einzelnen Commit nennt, ist kein Zustand der Plattform: `vorgang_offen`."""
    datei = Path(gitdir) / "MERGE_HEAD"
    if not os.path.lexists(datei):
        return ""
    try:
        zeilen = datei.read_text(encoding="utf-8").split()
    except (OSError, UnicodeDecodeError):
        zeilen = []
    if datei.is_symlink() or len(zeilen) != 1 or not prueflauf.COMMIT.fullmatch(zeilen[0]):
        raise kern.Verweigert("vorgang_offen", ersatz="Gruender prüft das Git-Verzeichnis des Arbeitsbaums.")
    return zeilen[0]


def offen(story):
    """Für `bericht_abgeben`: Produkte der Story mit offener Einarbeitung (`MERGE_HEAD`). Der Bericht nennte sonst einen Stand ohne den eingearbeiteten Zweig."""
    werkstatt = kern.home() / "werkstatt" / story
    if not prueflauf.STORY.fullmatch(story or "") or not werkstatt.is_dir() or werkstatt.is_symlink():
        return []
    ergebnis = []
    for ordner in sorted(werkstatt.iterdir()):
        gitdir = prueflauf.arbeitsbaum_gitdir(ordner, ordner.name) if ordner.is_dir() and not ordner.is_symlink() else None
        if gitdir is not None and os.path.lexists(gitdir / "MERGE_HEAD"):
            ergebnis.append(ordner.name)
    return ergebnis


def _andere_vorgaenge(gitdir):
    if any(os.path.lexists(Path(gitdir) / name) for name in ANDERE_VORGAENGE):
        raise kern.Verweigert("vorgang_offen", ersatz="Im Git-Verzeichnis des Arbeitsbaums ist ein Rebase, Cherry-Pick, Revert oder Bisect offen. Gruender prüft es.")


def _untermodule(ordner):
    """B2: verschachtelte Repos (`.git` als Ordner oder Datei unter dem Arbeitsbaum) und Gitlinks im Index. `add -A` legte daraus einen Gitlink an; dessen
    Inhalt prüft niemand. Liefert relative Pfade, höchstens `integration.DATEIEN_MAX`."""
    funde = []
    for wurzel, ordnernamen, dateien in os.walk(ordner):
        if Path(wurzel) != Path(ordner) and (".git" in ordnernamen or ".git" in dateien):
            funde.append(Path(wurzel).relative_to(ordner).as_posix())
        ordnernamen[:] = [o for o in ordnernamen if o != ".git"]
        if len(funde) >= integration.DATEIEN_MAX:
            break
    liste = _git(ordner, "ls-files", "-s", "-z")
    if liste.returncode != 0:
        raise kern.Verweigert("commit_fehlgeschlagen", schritt="index")
    funde += [t.split("\t", 1)[1] for t in liste.stdout.split("\0") if t.startswith(integration.GITLINK + " ") and "\t" in t]
    return sorted(set(funde))[:integration.DATEIEN_MAX]


def _konflikte(ordner, alt, zweite, grund="commit_fehlgeschlagen"):
    """B3: Pfade mit Konflikt zwischen `alt` und `zweite`, neu gerechnet wie bei `einarbeiten_anfordern` (MERGE_KONFIG). Ohne Konflikt leer. `grund`: die
    Weigerung des aufrufenden Werkzeugs, wenn git scheitert."""
    probe = _git(ordner, *integration.MERGE_KONFIG, "merge-tree", "--write-tree", "-z", "--no-messages", alt, zweite)
    if probe.returncode not in (0, 1):
        raise kern.Verweigert(grund, schritt="merge-tree")
    teile = probe.stdout.split("\0")
    return sorted({t.split("\t", 1)[1] for t in teile[1:] if "\t" in t}) if probe.returncode == 1 else [], teile[0].strip()


def _mit_marken(ordner, pfade):
    """B3: Dateien unter `pfade`, in denen noch eine Marke am Zeilenanfang steht. Nie durch einen Verweis hindurch."""
    treffer = []
    for pfad in pfade:
        datei = Path(ordner) / pfad
        if integration._durch_verweis(ordner, pfad) or datei.is_symlink() or not datei.is_file():
            continue
        try:
            if MARKE.search(datei.read_bytes()):
                treffer.append(pfad)
        except OSError:
            treffer.append(pfad)
    return treffer


def _agent_identitaet(wer):
    """B2: Autor ist der Agent, nie ein Mensch. Name und Adresse in der Form, die auch die Identität der Firma hat (`integration.IDENTITAET_*`)."""
    name, email = wer["id"], f"{str(wer['id']).lower()}@{AGENTEN_DOMAIN}"
    if not integration.IDENTITAET_NAME.fullmatch(name) or not integration.IDENTITAET_EMAIL.fullmatch(email):
        raise kern.Verweigert("git_identitaet_ungueltig", ursache="agent")
    return name, email


def _konfig(autor, firma):
    """`-c` für commit-tree, read-tree und update-ref: Autor der Agent, Committer und Reflog die Firma, ohne Signatur, Nachricht als UTF-8."""
    paare = [("author.name", autor[0]), ("author.email", autor[1]), ("committer.name", firma[0]), ("committer.email", firma[1]),
             ("user.name", firma[0]), ("user.email", firma[1]), ("commit.gpgSign", "false"), ("i18n.commitEncoding", "UTF-8")]
    return tuple(teil for schluessel, wert in paare for teil in ("-c", f"{schluessel}={wert}"))


def _commit(ordner, konfig, baum, eltern, nachricht, autor, firma):
    """commit-tree mit `eltern`, nachgeprüft am Objekt: Eltern, Baum, Autor, Committer, Nachricht (wie `integration._zusammenfuehren`)."""
    lauf = _git(ordner, *konfig, "commit-tree", "--no-gpg-sign", *[t for e in eltern for t in ("-p", e)], "-m", nachricht, baum)
    neu = lauf.stdout.strip()
    if lauf.returncode != 0 or not prueflauf.COMMIT.fullmatch(neu):
        raise kern.Verweigert("commit_fehlgeschlagen", schritt="commit")
    kopf = _git(ordner, *integration.LOG_KOPF, neu, "--")
    werte = kopf.stdout.split("\0", 7)
    if kopf.returncode != 0 or len(werte) != 8 or werte[0] != neu or werte[1].split() != list(eltern) or werte[2] != baum:
        raise kern.Verweigert("commit_fehlgeschlagen", schritt="ergebnis")
    if werte[3:7] != [autor[0], autor[1], firma[0], firma[1]]:
        raise kern.Verweigert("commit_fehlgeschlagen", schritt="identitaet")
    if werte[7].rstrip("\n") != nachricht.rstrip("\n"):
        raise kern.Verweigert("commit_fehlgeschlagen", schritt="nachricht")
    return neu


def _zweig_setzen(ordner, konfig, story, neu, alt, text):
    """Compare-and-Swap: `story/<story>` nur, wenn er noch auf `alt` steht. Sonst `story_zweig_bewegt`, und nichts ist umgesetzt."""
    if _git(ordner, *konfig, "update-ref", "-m", text, f"refs/heads/story/{story}", neu, alt).returncode != 0:
        raise kern.Verweigert("story_zweig_bewegt")


def _merge_dateien_raeumen(gitdir):
    for name in MERGE_DATEIEN:
        datei = Path(gitdir) / name
        if datei.is_symlink() or datei.is_file():
            datei.unlink()


# --- O186: Dateien löschen über `commit_erstellen` mit `entfernen` -------------
# `rm` ist dem T-UT im don't-ask-Modus verweigert, schreibendes git in werkstatt/ sperrt der Guard (`git_schreiben_ueber_werkzeug`). Den Weg zum Löschen gibt
# darum das Werkzeug selbst: Jeder Pfad wird geprüft wie ein Ziel von `aussen_uebernehmen` (`aussen._ziel_teile`), Glied für Glied ohne Symlink geöffnet
# (`aussen._ordner`) und mit `unlink` relativ zum Ordner gelöscht, nie durch einen Verweis hindurch. Erst alle prüfen, dann alle löschen, und scheitert danach
# etwas, kommt jede Datei bytegenau mit ihren Rechten zurück (`_entfernen_zurueck`).
ENTFERNEN_MAX = 200  # Pfade je Aufruf (`entfernen_zu_viele`)
ENTFERNEN_MAX_BYTES = 100 * 1024 * 1024  # Inhalt aller zu löschenden Dateien zusammen, für die Rücknahme im Speicher (`entfernen_zu_gross`)
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
# O186e (k4b, Vorgabe Architekt): Pfade im Arbeitsbaum `werkstatt/<story>/<produkt>`, die die Plattform selbst anlegt oder liest. `entfernen` verweigert sie
# mit `pfad_plattform`, getrackt oder nicht. Je Eintrag (Pfad relativ zur Produktwurzel, Quelle); ein Ordner deckt alles darunter.
# O186f (k3): Suche am Stand END10, 2026-12-17. Suche des Auftraggebers: Im Arbeitsbaum legt die Plattform nur die Datei `.git` an
# (`backlog.arbeitsbaum_anlegen` über `git worktree add`; gelesen in prueflauf.py um Zeile 866 und 933, integration.py um 1906, werkstatt.py um 75, 95, 123);
# sie verweigert schon `aussen._ziel_teile` (`entfernen_pfad_ungueltig`, Test `Plattformpfade::test_s186f_k3_git_datei_verweigert_und_bleibt`). Nachgeprüft
# vom Prüfer mit dem Befehl `grep -nE "write_text|write_bytes|mkdir|open\(.*[\"'][wax]b?\+?[\"']|os\.replace|shutil\.copy|os\.open\(|mkstemp|mkdtemp|rename|
# symlink|os\.link|touch\(|makedirs|json_schreiben\(|text_schreiben\(|\.write\(" plattformen/*.py` (als Python-Regex über jede Zeile ausgeführt; der Prüfer hat
# kein Terminal). Fundstellen, die in einen Arbeitsbaum schreiben: `aussen._ziel_vorlegen`/`_ziel_ersetzen` (`aussen_uebernehmen`, nur auf das Ziel, das
# der Agent nennt; die Zwischendatei `.<name>.<hex>.tmp` ersetzt das Ziel oder fällt bei einem Fehler, sie ist kein Zustand der Plattform),
# `werkstatt._entfernen_zurueck` (legt nur die eben gelöschten Dateien des Agenten zurück) und die git-Aufrufe `read-tree -u` in `_einarbeiten` (Inhalt des
# Produkts samt Konfliktmarken, Dateien des Agenten). Alle übrigen schreiben außerhalb des Arbeitsbaums: prueflauf.py exportiert per `_export` in einen
# Platz unter temp (`_seriell_vorbereiten`, `_marke` neben dem Platz, Datei `hauptzweig`, EINSTUFUNG_DATEI, VORFAHR_DATEI, `_freigeben`), messlauf.py nach
# laufzeit/messlauf_junit (`_datei_ablegen`) und in tempfile (`teil_befund`, `_testzahl_und_namen`), integration.py in den Übergabeordner
# (`_produkt_stand`, `_uebernahme_schreiben`) und das Register der Produkte, MERGE_HEAD und MERGE_MSG ins Git-Verzeichnis unter produkte/<p>/.git
# (`_einarbeiten`), launcher.py legt nur werkstatt/<story> an (nicht darin), alle übrigen Module unter laufzeit/, postfach/, die Ablage oder temp.
# Kein Fund ergänzt die Liste; darum leer, die Prüfung bleibt als Haken für den ersten Eintrag (Gegenprobe `Plattformpfade` in tests/test_o186_entfernen.py).
ENTFERNEN_PLATTFORM_PFADE = ()


def _plattform_pfad(relativ):
    """O186e (k4b): Der Eintrag aus ENTFERNEN_PLATTFORM_PFADE, den `relativ` trifft (gleich oder darunter, ohne Groß- und Kleinschreibung wie auf macOS), sonst
    None."""
    klein = relativ.casefold()
    for pfad, _quelle in ENTFERNEN_PLATTFORM_PFADE:
        eintrag = pfad.strip("/").casefold()
        if klein == eintrag or klein.startswith(eintrag + "/"):
            return pfad
    return None


def _entfernen_teile(eintrag_id, produkt, entfernen):
    """O186 (k2): Die Pfade aus `entfernen` als [(Pfad relativ zur Produktwurzel, Teile ab der Firma)], ohne Dateisystem. Leer oder None: []. Verweigert
    `entfernen_ungueltig` (keine Liste oder ein Eintrag kein Text), `entfernen_zu_viele`, `entfernen_pfad_ungueltig` mit `nummer` (1-basiert) und `ursache`
    (der Grund von `aussen._ziel_teile`: ziel_ungueltig, ziel_ausserhalb, ziel_dateiname, ziel_geheim; nie der Pfad selbst, er kann wie ein Schlüssel
    aussehen), `pfad_plattform` (O186e k4b: ein Pfad aus ENTFERNEN_PLATTFORM_PFADE, mit nummer und datei) und `entfernen_doppelt`."""
    if entfernen is None or entfernen == []:
        return []
    if not isinstance(entfernen, list) or not all(isinstance(p, str) for p in entfernen):
        raise kern.Verweigert("entfernen_ungueltig", erwartet="Liste relativer Pfade im Arbeitsbaum, relativ zur Produktwurzel")
    if len(entfernen) > ENTFERNEN_MAX:
        raise kern.Verweigert("entfernen_zu_viele", hoechstens=ENTFERNEN_MAX)
    ergebnis, gesehen = [], set()
    for nummer, pfad in enumerate(entfernen, 1):
        try:
            teile = aussen._ziel_teile(f"werkstatt/{eintrag_id}/{produkt}/{pfad}", eintrag_id)
        except kern.Verweigert as fehler:
            raise kern.Verweigert("entfernen_pfad_ungueltig", nummer=nummer, ursache=fehler.grund,
                                  erwartet="relativer Pfad im Arbeitsbaum ohne werkstatt/…, ohne .., ., leeren Teil, .git und absoluten Pfad") from None
        if teile[:3] != ["werkstatt", eintrag_id, produkt]:  # `produkt` hat produkt_waehlen geprüft; ein Pfad kann den Anfang nicht verschieben
            raise kern.Verweigert("entfernen_pfad_ungueltig", nummer=nummer, ursache="ziel_ausserhalb")
        relativ = "/".join(teile[3:])
        plattform = _plattform_pfad(relativ)
        if plattform is not None:  # O186e (k4b): vor dem Dateisystem, getrackt oder nicht
            raise kern.Verweigert("pfad_plattform", nummer=nummer, datei=relativ, eintrag=plattform,
                                  ersatz="Diesen Pfad verwaltet die Plattform selbst; er wird nicht über `entfernen` gelöscht.")
        if relativ in gesehen:
            raise kern.Verweigert("entfernen_doppelt", nummer=nummer)
        gesehen.add(relativ)
        ergebnis.append((relativ, teile))
    return ergebnis


@contextlib.contextmanager
def _entfernen_ordner(teile, relativ):
    """`aussen._ordner` für den Ordner des Pfads, mit den Gründen von `entfernen`: Fehlt ein Ordner auf dem Weg oder ist er eine Datei, `pfad_fehlt`
    (O186e k3, bis O186 `entfernen_fehlt`); ein Symlink auf dem Weg scheitert am Deskriptor (`entfernen_symlink_weg`). Immer mit dem Pfad, wie der Agent
    ihn nannte (relativ zur Produktwurzel). Umgedeutet wird nur, was beim Öffnen scheitert, nicht, was im Block geschieht."""
    with contextlib.ExitStack() as stapel:
        try:
            fd = stapel.enter_context(aussen._ordner(teile[:-1], "ziel"))
        except kern.Verweigert as fehler:
            grund = {"ziel_fehlt": PFAD_FEHLT, "ziel_keine_datei": PFAD_FEHLT, "ziel_symlink": "entfernen_symlink_weg"}.get(fehler.grund)
            if grund is None:
                raise
            raise kern.Verweigert(grund, **_mit_pfad(grund, relativ)) from None
        yield fd


PFAD_FEHLT = "pfad_fehlt"  # O186e (k3): ein Pfad aus `entfernen`, den es nicht gibt; nie still übergangen


def _mit_pfad(grund, relativ):
    """Die Daten einer Weigerung am Dateisystem: `datei` wie bei jeder Weigerung von `entfernen`, bei `pfad_fehlt` zusätzlich `pfad` (O186e k3)."""
    return {"datei": relativ, **({"pfad": relativ} if grund == PFAD_FEHLT else {})}


def _sha256(stand):
    """O186e (k2): sha256 des Inhalts vor dem Löschen; bei einem Symlink des Link-Ziels als Text (UTF-8, Bytes des Namens wie `os.fsencode`)."""
    roh = stand["inhalt"] if stand["art"] == "datei" else stand["ziel"].encode("utf-8", "surrogateescape")
    return hashlib.sha256(roh).hexdigest()


def _zu_gross(relativ):
    """O186f (k1): `entfernen_zu_gross` wie bisher, mit dem Pfad, bei dem die Grenze erreicht ist (relativ zur Produktwurzel)."""
    return kern.Verweigert("entfernen_zu_gross", hoechstens=ENTFERNEN_MAX_BYTES, datei=relativ)


def _entfernen_lesen(fd, name, relativ, bisher=0):
    """O186 (k3, k4): Was vor dem Löschen festgehalten wird: {art: datei|link, modus, inhalt|ziel, dev, ino}. Nur eine Datei oder ein Symlink selbst (nie sein
    Ziel); ein Ordner verweigert `entfernen_kein_datei`, eine Sonderdatei (FIFO, Socket, Gerät) ebenso, eine fehlende Datei `pfad_fehlt`. Die Datei wird
    mit O_NOFOLLOW gelesen und am Deskriptor geprüft (wie `aussen._datei_lesen`).
    O186f (k1): `bisher` sind die Bytes der schon gelesenen Pfade dieses Aufrufs. Vor dem Lesen zählt `st_size` am offenen Deskriptor: Liegt er allein oder
    mit `bisher` über ENTFERNEN_MAX_BYTES, `entfernen_zu_gross` {hoechstens, datei}, ohne ein Byte zu lesen (etwa eine Sparse-Datei). Gelesen wird höchstens
    bis zur Grenze plus 1 (Muster `aussen._datei_lesen`); wächst die Datei nach `fstat`, greift die Grenze trotzdem. Nie bis EOF ohne Obergrenze."""
    try:
        info = os.stat(name, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        raise kern.Verweigert(PFAD_FEHLT, **_mit_pfad(PFAD_FEHLT, relativ)) from None
    if stat.S_ISLNK(info.st_mode):
        return {"art": "link", "ziel": os.readlink(name, dir_fd=fd), "modus": stat.S_IMODE(info.st_mode), "dev": info.st_dev, "ino": info.st_ino}
    if not stat.S_ISREG(info.st_mode):
        raise kern.Verweigert("entfernen_kein_datei", datei=relativ, ersatz="Gelöscht werden nur Dateien und Symlinks; nenne die Dateien im Ordner einzeln.")
    try:
        datei = os.open(name, os.O_RDONLY | _NOFOLLOW | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0), dir_fd=fd)
    except FileNotFoundError:
        raise kern.Verweigert(PFAD_FEHLT, **_mit_pfad(PFAD_FEHLT, relativ)) from None
    except OSError:
        raise kern.Verweigert("entfernen_unlesbar", datei=relativ) from None
    try:
        jetzt = os.fstat(datei)
        if not stat.S_ISREG(jetzt.st_mode) or (jetzt.st_dev, jetzt.st_ino) != (info.st_dev, info.st_ino):
            raise kern.Verweigert("entfernen_geaendert", datei=relativ)
        grenze = ENTFERNEN_MAX_BYTES - bisher  # so viele Bytes darf diese Datei noch haben
        if grenze < 0 or jetzt.st_size > grenze:
            raise _zu_gross(relativ)
        teile, gelesen = [], 0
        while gelesen <= grenze:  # höchstens grenze + 1 Bytes: Das eine Byte darüber zeigt, dass die Datei gewachsen ist
            stueck = os.read(datei, min(1024 * 1024, grenze + 1 - gelesen))
            if not stueck:
                break
            teile.append(stueck)
            gelesen += len(stueck)
        if gelesen > grenze:
            raise _zu_gross(relativ)
    finally:
        os.close(datei)
    return {"art": "datei", "inhalt": b"".join(teile), "modus": stat.S_IMODE(jetzt.st_mode), "dev": info.st_dev, "ino": info.st_ino}


def _getrackt(ordner, pfade):
    """O186e (k1, k2): die Pfade aus `pfade`, die git im Index führt (getrackt), vor dem Löschen. Ohne Pfade fragt es git nicht. Liest den ganzen Index
    (`ls-files -z`, ohne Pathspec: Sonderzeichen im Pfad wirken so nie als Muster). Scheitert git, `commit_fehlgeschlagen` {schritt index}."""
    if not pfade:
        return frozenset()
    liste = _git(ordner, "ls-files", "-z")
    if liste.returncode != 0:
        raise kern.Verweigert("commit_fehlgeschlagen", schritt="index")
    return frozenset(p for p in liste.stdout.split("\0") if p)


def _entfernen_pruefen(pfade, getrackt=frozenset()):
    """O186 (k3, k4): alle Pfade vor dem ersten Löschen auf dem Dateisystem prüfen und festhalten (alle oder keiner). Zwei Pfade auf dieselbe Datei
    (Groß- und Kleinschreibung auf macOS) verweigern `entfernen_doppelt`; zusammen mehr als ENTFERNEN_MAX_BYTES `entfernen_zu_gross`. O186e (k2): Jeder
    Stand trägt `sha256` (`_sha256`) und `getrackt` (der Pfad steht in `getrackt`, dem Index vor dem Löschen)."""
    plan, gesehen, summe = [], {}, 0
    for nummer, (relativ, teile) in enumerate(pfade, 1):
        with _entfernen_ordner(teile, relativ) as fd:
            stand = _entfernen_lesen(fd, teile[-1], relativ, summe)  # O186f (k1): die Grenze gilt schon beim Lesen
        if (stand["dev"], stand["ino"]) in gesehen:
            raise kern.Verweigert("entfernen_doppelt", nummer=nummer)
        gesehen[(stand["dev"], stand["ino"])] = relativ
        summe += len(stand.get("inhalt", b""))
        if summe > ENTFERNEN_MAX_BYTES:  # doppelt hält: `_entfernen_lesen` hat schon begrenzt
            raise _zu_gross(relativ)
        stand.update(sha256=_sha256(stand), getrackt=relativ in getrackt)
        plan.append((relativ, teile, stand))
    return plan


def _entfernt_dateien(geloescht):
    """O186e (k2): je gelöschtem Pfad {pfad, sha256, getrackt}, in der Reihenfolge von `entfernen`; für Antwort und Nachweis."""
    return [{"pfad": relativ, "sha256": stand["sha256"], "getrackt": stand["getrackt"]} for relativ, _, stand in geloescht]


def _entfernen_ausfuehren(plan, geloescht):
    """O186 (k3): löscht jeden geprüften Pfad mit `unlink` relativ zu seinem Ordner, nur wenn dort noch dieselbe Datei liegt (sonst `entfernen_geaendert`).
    Was gelöscht ist, steht danach in `geloescht` (für die Rücknahme). Leere Ordner bleiben: git kennt keine Ordner."""
    for relativ, teile, stand in plan:
        with _entfernen_ordner(teile, relativ) as fd:
            try:
                info = os.stat(teile[-1], dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                raise kern.Verweigert("entfernen_geaendert", datei=relativ) from None
            if (info.st_dev, info.st_ino) != (stand["dev"], stand["ino"]) or stat.S_ISDIR(info.st_mode):
                raise kern.Verweigert("entfernen_geaendert", datei=relativ)
            os.unlink(teile[-1], dir_fd=fd)
            geloescht.append((relativ, teile, stand))


def _entfernen_zurueck(ordner, geloescht):
    """O186 (k4): legt jede gelöschte Datei bytegenau mit ihren Rechten wieder an, einen Symlink mit seinem Ziel; danach stellt `git add` für genau diese
    Pfade den Index wieder her. O186e (k1): nur für getrackte Pfade; eine ungetrackte oder ignorierte Datei kommt zurück, wie sie war, ohne in den Index
    zu geraten. Wirft nicht: Der ursprüngliche Fehler geht weiter; was hier scheitert, steht auf stderr."""
    for relativ, teile, stand in reversed(geloescht):
        try:
            with aussen._ordner(teile[:-1], "ziel") as fd:
                if stand["art"] == "link":
                    os.symlink(stand["ziel"], teile[-1], dir_fd=fd)
                    continue
                neu = os.open(teile[-1], os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW | getattr(os, "O_BINARY", 0), stand["modus"], dir_fd=fd)
                with os.fdopen(neu, "wb") as datei:
                    datei.write(stand["inhalt"])
                    datei.flush()
                    os.fchmod(datei.fileno(), stand["modus"])
        except (OSError, kern.Verweigert) as fehler:
            print(f"commit_erstellen: {relativ} nicht wiederhergestellt ({getattr(fehler, 'grund', type(fehler).__name__)})", file=sys.stderr)
    getrackt = [relativ for relativ, _, stand in geloescht if stand.get("getrackt", True)]
    if getrackt:
        try:
            _git(ordner, "add", "-A", "--", *getrackt)
        except Exception as fehler:  # bewusst breit: die Dateien sind zurück, nur der Index bleibt dann wie nach `add -A`
            print(f"commit_erstellen: Index nach der Rücknahme nicht abgeglichen ({type(fehler).__name__})", file=sys.stderr)


@kern.werkzeug("Nach `arbeitsbaum_anlegen`: committet den ganzen Arbeitsbaum `werkstatt/<story>/<produkt>` (alle Änderungen, neue und gelöschte Dateien, nach "
               ".gitignore) als einen Commit auf `story/<story>`. Nur mit gültigem Claim und Fence, vor dem fertigen Bericht. Autor bist du, Committer die "
               "Firma. Teil-Commits gibt es nicht. Ist eine Einarbeitung offen (`einarbeiten_anfordern` meldete konflikt), schließt der Commit sie mit zwei "
               "Eltern ab, aber erst, wenn in den Dateien mit Konflikt keine Marke mehr steht (konfliktmarken). Verweigert nichts_zu_committen, untermodul "
               "(ein verschachteltes Repo im Baum), story_zweig_bewegt. In einem Produkt aus dem Gerüst laufen vorher die festen Prüfungen (Paketliste, LR28, "
               "Verantwortung): mit Befund festpruefung_rot, ohne Lauf festpruefung_nicht_moeglich. Nur mit Schalter geruest_pflicht (RS-02b, ausgeliefert aus) "
               "verweigert er in einem Produkt aus dem Gerüst auch zweig_ohne_geruest (dein Zweig enthält den Stand von geruest/ nicht: erst "
               "einarbeiten_anfordern mit quelle geruest, dann erneut), geruest_nicht_abgeglichen (Gruender holt den Stand: ./firma produkt abgleichen) und "
               "geruest_unbestimmt. `git add`, `git commit` und `git merge` im Bash sperrt der Guard. "
               "Dateien löschen (O186): `rm` und `git rm` sind gesperrt; der Weg ist `entfernen`, eine Liste relativer Pfade im Arbeitsbaum, relativ zur "
               "Produktwurzel (ohne werkstatt/<story>/<produkt>/), höchstens 200. Jeder Pfad nach den Regeln für ein Ziel von aussen_uebernehmen: kein .., kein "
               "., kein leerer Teil, kein absoluter Pfad, kein ~, kein Laufwerk, kein .git, jeder Teil nach den Regeln für Dateinamen, nichts Geheimes. Gelöscht "
               "wird nur eine Datei oder ein Symlink selbst (nie sein Ziel), getrackt, ungetrackt oder von .gitignore erfasst, je Datei, nie ein Ordner, erst "
               "nach allen Prüfungen oben und alle oder keiner; scheitert der Commit danach, kommen die Dateien unverändert zurück. Leere Ordner bleiben. "
               "Antwort und Nachweis nennen `entfernt` und `entfernt_dateien` (je Pfad pfad, sha256 des Inhalts vorher, beim Symlink des Ziels als Text, und "
               "getrackt). Löscht der Aufruf nur ungetrackte Dateien und ist sonst nichts zu committen, bleibt das Löschen: Antwort mit `commit: null` und "
               "`nur_entfernt: true`, Nachweis backlog.entfernen. Verweigert entfernen_ungueltig (keine Liste "
               "von Texten), entfernen_zu_viele, entfernen_doppelt, entfernen_pfad_ungueltig (mit nummer und ursache), pfad_fehlt (mit datei und pfad), "
               "pfad_plattform (ein Pfad, den die Plattform selbst verwaltet), "
               "entfernen_kein_datei (ein Ordner), entfernen_symlink_weg (ein Symlink-Ordner auf dem Weg), entfernen_zu_gross, entfernen_geaendert.")
@detail.ohne_zitat
@integration.meldet
def commit_erstellen(eintrag_id: str, fence: int, produkt: str, nachricht: str, entfernen: list = None):
    m = kern.modell()
    wer = kern.ich(m)
    kern.pflicht(nachricht=nachricht)
    if len(nachricht) > NACHRICHT_MAX or "\0" in nachricht:
        raise kern.Verweigert("nachricht_ungueltig", hoechstens=NACHRICHT_MAX)
    produkt = produkt_waehlen(m, wer, produkt)
    pfade = _entfernen_teile(eintrag_id, produkt, entfernen)  # O186 (k2): nur die Form, ohne Dateisystem; gelöscht wird erst unten
    autor = _agent_identitaet(wer)
    with kern.transaktion() as db:
        _claim(db, eintrag_id, fence, wer)
        ordner, gitdir = _arbeitsbaum(eintrag_id, produkt)
        entscheidungspflicht.rot_verlangen(db, m, wer["id"], eintrag_id)  # S-402: Reaktion auf einen roten Messlauf, dann der Commit selbst
        entscheidung = entscheidungspflicht.verlangen(db, m, wer["id"], eintrag_id, "commit")
        alt = _kopf(ordner, eintrag_id)
        _andere_vorgaenge(gitdir)
        zweite = _offene_einarbeitung(gitdir)
        unter = _untermodule(ordner)
        if unter:
            raise kern.Verweigert("untermodul", dateien=unter, ersatz="Entferne das verschachtelte Repo (Ordner oder Datei `.git`) aus dem Arbeitsbaum.")
        if zweite:
            konflikte, _ = _konflikte(ordner, alt, zweite)
            marken = _mit_marken(ordner, konflikte)
            if marken:
                raise kern.Verweigert("konfliktmarken", dateien=marken[:integration.DATEIEN_MAX],
                                      ersatz="Löse die Konflikte in diesen Dateien mit Write oder Edit (Zeilen mit <<<<<<< und >>>>>>> und die Seite, die nicht "
                                             "bleibt, entfernen), dann erneut commit_erstellen.")
        # RS-02b: nur mit eingeschaltetem Schalter geruest_pflicht; einer der Eltern muss den HEAD von geruest/ enthalten (der Merge einer Einarbeitung hat ihn)
        integration.geruest_pflicht_pruefen(produkt, ordner, [alt, zweite] if zweite else [alt], db=db, m=m)
        firma = integration.firmen_identitaet()
        plan = _entfernen_pruefen(pfade, _getrackt(ordner, pfade))  # O186 (k4): alle Pfade auf dem Dateisystem geprüft, bevor einer gelöscht wird
        geloescht, gesetzt, nur_entfernt = [], False, False
        try:
            _entfernen_ausfuehren(plan, geloescht)  # unmittelbar vor `add -A`
            if _git(ordner, "add", "-A").returncode != 0:
                raise kern.Verweigert("commit_fehlgeschlagen", schritt="add")
            baum = _git(ordner, "write-tree")
            baum = baum.stdout.strip() if baum.returncode == 0 else ""
            if not prueflauf.COMMIT.fullmatch(baum):
                raise kern.Verweigert("commit_fehlgeschlagen", schritt="baum")
            if not zweite and _git(ordner, "rev-parse", f"{alt}^{{tree}}").stdout.strip() == baum:
                # O186e (k1): Nur ungetrackte Dateien gelöscht und sonst nichts zu committen: Das Löschen bleibt, ohne Commit (Fall S-832). In jedem anderen
                # Fall (nichts gelöscht, oder ein getrackter Pfad dabei) nichts_zu_committen mit Rücknahme wie in O186 k4.
                if not geloescht or any(stand["getrackt"] for _, _, stand in geloescht):
                    raise kern.Verweigert("nichts_zu_committen")
                kern.nachweis("backlog.entfernen", {"story": eintrag_id, "produkt": produkt, "entfernt": [relativ for relativ, _, _ in geloescht],
                                                    "entfernt_dateien": _entfernt_dateien(geloescht), "commit": None, "nur_entfernt": True,
                                                    **({"entscheidung": entscheidung} if entscheidung else {})}, db=db)
                nur_entfernt = gesetzt = True  # die Kette nennt die Löschung; ab hier keine Rücknahme
            else:
                gelaufen = []
                if produkt in integration.produkte_aus_geruest(m):  # S-432 (A-k23 Teil 7, T-95): feste Prüfungen auf dem Baum, der committet würde
                    gelaufen = festpruefung.pruefen(_git, ordner, [alt, zweite] if zweite else [alt], baum)
                konfig = _konfig(autor, firma)
                eltern = [alt, zweite] if zweite else [alt]
                neu = _commit(ordner, konfig, baum, eltern, nachricht, autor, firma)
                _zweig_setzen(ordner, konfig, eintrag_id, neu, alt, f"commit_erstellen von {autor[0]} (0.15.0)")
                gesetzt = True  # ab hier hält der Zweig die Löschung; eine Rücknahme legte Dateien neben einen HEAD, der sie nicht mehr hat
        except BaseException:
            if not gesetzt:
                _entfernen_zurueck(ordner, geloescht)
            raise
        entfernt, dateien = [relativ for relativ, _, _ in geloescht], _entfernt_dateien(geloescht)
        if nur_entfernt:
            return {"commit": None, "nur_entfernt": True, "zweig": f"story/{eintrag_id}", "ordner": f"werkstatt/{eintrag_id}/{produkt}", "entfernt": entfernt,
                    "entfernt_dateien": dateien}
        if zweite:
            _merge_dateien_raeumen(gitdir)
        geaendert = _git(ordner, "diff-tree", "-r", "-z", "--no-renames", "--no-commit-id", "--name-only", alt, neu, "--")
        zahl = len([p for p in geaendert.stdout.split("\0") if p]) if geaendert.returncode == 0 else None
        messlauf.vormerkung_bei_commit(db, eintrag_id)  # S-652: Ein neuer Commit verwirft die laufende Vollmessung und den vorgemerkten Bericht.
        weckregeln.bremse_loesen(db, eintrag_id)  # S-461: ein neuer Commit erlaubt das Wecken wieder
        kern.nachweis("backlog.commit_erstellen", {"story": eintrag_id, "produkt": produkt, "commit": neu, "eltern": eltern, "dateien_zahl": zahl,
                                                   "autor": autor[0], "committer": firma[0], **({"entscheidung": entscheidung} if entscheidung else {}),
                                                   **({"festpruefungen": gelaufen} if gelaufen else {}),
                                                   **({"entfernt": entfernt, "entfernt_dateien": dateien} if entfernt else {})}, db=db)
    return {"commit": neu, "eltern": eltern, "zweig": f"story/{eintrag_id}", "ordner": f"werkstatt/{eintrag_id}/{produkt}", "dateien": zahl,
            "einarbeitung_abgeschlossen": bool(zweite), **({"festpruefungen": gelaufen} if gelaufen else {}),
            **({"entfernt": entfernt, "entfernt_dateien": dateien} if entfernt else {})}


def _frei(ordner, pfade):
    """Wie `integration._frei`, mit diesem `_git`: Der Arbeitsbaum ist sauber, auch ohne unversionierte Dateien auf einem Pfad, den read-tree schreibt."""
    sauber, frei = _git(ordner, *integration.STATUS), _git(ordner, *integration.UNVERSIONIERT)
    if sauber.returncode != 0 or frei.returncode != 0:
        raise kern.Verweigert("einarbeiten_fehlgeschlagen", schritt="status")
    if sauber.stdout.strip("\0"):
        raise kern.Verweigert("arbeitsbaum_nicht_sauber", ersatz="Erst `commit_erstellen` (oder die Änderungen verwerfen), dann erneut einarbeiten_anfordern.")
    getroffen = integration._beruehrt([p for p in frei.stdout.split("\0") if p], list(pfade))
    if getroffen:
        raise kern.Verweigert("ignorierte_datei", dateien=getroffen[:integration.DATEIEN_MAX],
                              ersatz="Diese ignorierten oder unversionierten Dateien lägen auf Pfaden der Quelle. Entferne oder verschiebe sie, dann erneut.")


def _geaendert(ordner, von, nach):
    antwort = _git(ordner, "diff-tree", "-r", "-z", "--no-renames", "--no-commit-id", von, nach, "--")
    if antwort.returncode != 0:
        raise kern.Verweigert("einarbeiten_fehlgeschlagen", schritt="diff")
    teile = antwort.stdout.split("\0")
    ergebnis = {}
    for kopf, pfad in zip(teile[0::2], teile[1::2]):
        felder = kopf.lstrip(":").split()
        if len(felder) < 2 or not pfad:
            raise kern.Verweigert("einarbeiten_fehlgeschlagen", schritt="diff")
        ergebnis[pfad] = (felder[0], felder[1])
    return ergebnis


def _buendel_genannt(eintrag, kopf):
    """Nennt die Story `refs/buendel/<kopf>` in einem Feld aus BUENDEL_FELDER? Nur der volle Ref zählt, nie ein Anfang eines längeren Hashs."""
    muster = re.compile(re.escape(BUENDEL_REF + kopf) + r"(?![0-9a-f])")
    return any(muster.search(eintrag[feld] or "") for feld in BUENDEL_FELDER)


def _einarbeiten(db, story, produkt, ordner, alt, ziel, autor, firma, ref, festpruefen, nie_vorspulen=False):
    """Fast-Forward, Merge-Commit, Konflikt oder `pruefung_rot`. Jeder Schritt in `e` vermerkt; scheitert read-tree oder update-ref, nimmt
    `integration._zuruecknehmen` den eigenen Schritt zurück (nie fremde Arbeit), sonst melden Stab und Gruender es (`integration._zuruecksetzen_melden`).
    S-432: Mit `festpruefen` laufen die festen Prüfungen vor jedem Merge-Commit. Mit Befund entsteht keiner; der Merge bleibt offen wie bei einem Konflikt,
    und erst `commit_erstellen` schließt ihn ab, wenn die Prüfungen grün sind. Liefert (ergebnis, commit, konflikte, pruefung).
    S-1256: `nie_vorspulen` erzwingt den Merge-Commit auch bei einem Nachfahren. Ein Fast-Forward liefe ohne feste Prüfungen, und der Inhalt eines Bündels ist
    anders als Hauptzweig und Gerüst noch nie geprüft worden."""
    basis = _git(ordner, "merge-base", "--is-ancestor", alt, ziel)
    vorspulen = basis.returncode == 0 and not nie_vorspulen
    konflikte, pruefung = [], {}
    if vorspulen:
        neu = baum = ziel
    else:
        konflikte, baum = _konflikte(ordner, alt, ziel, "einarbeiten_fehlgeschlagen")
        if not prueflauf.COMMIT.fullmatch(baum):
            raise kern.Verweigert("einarbeiten_fehlgeschlagen", schritt="merge-tree")
        neu = ""
    pfade = _geaendert(ordner, alt, baum)
    gitlinks = sorted(p for p, modi in pfade.items() if integration.GITLINK in modi)
    if gitlinks:
        raise kern.Verweigert("untermodul", dateien=gitlinks[:integration.DATEIEN_MAX])
    _frei(ordner, pfade)
    konfig = _konfig(autor, firma)
    text = f"{ref} ({ziel[:12]}) eingearbeitet auf Anforderung von {autor[0]} (0.15.0)"
    if not vorspulen and not konflikte and festpruefen:
        try:
            pruefung = {"festpruefungen": festpruefung.pruefen(_git, ordner, [alt, ziel], baum)}
        except kern.Verweigert as fehler:
            if fehler.grund != "festpruefung_rot":
                raise  # kann nicht laufen: nichts geändert
            pruefung = {k: fehler.daten[k] for k in ("befunde", "befunde_zahl")}
    offen = bool(konflikte) or "befunde" in pruefung
    if not vorspulen and not offen:
        neu = _commit(ordner, konfig, baum, [alt, ziel], text, autor, firma)
    e = {"story": story, "produkt": produkt, "ordner": ordner, "alt": alt, "neu": neu or baum, "main": ziel, "baum": False, "zweig": False, "pfade": pfade,
         "identitaet": firma}
    try:
        e["baum"] = "begonnen"
        if _git(ordner, *konfig, "read-tree", "-m", "-u", alt, neu or baum).returncode != 0:
            raise kern.Verweigert("einarbeiten_fehlgeschlagen", schritt="arbeitsbaum")
        e["baum"] = True
        if offen:
            gitdir = prueflauf.arbeitsbaum_gitdir(ordner, produkt)
            (gitdir / "MERGE_HEAD").write_text(ziel + "\n", encoding="utf-8")
            (gitdir / "MERGE_MSG").write_text(text + "\n", encoding="utf-8")
        else:
            _zweig_setzen(ordner, konfig, story, neu, alt, text)
            e["zweig"] = True
    except BaseException:
        if offen:
            gitdir = prueflauf.arbeitsbaum_gitdir(ordner, produkt)
            if gitdir is not None:
                _merge_dateien_raeumen(gitdir)
        integration.einarbeitung_zuruecksetzen([e], db)
        raise
    ergebnis = "vorgespult" if vorspulen else "konflikt" if konflikte else "pruefung_rot" if offen else "eingearbeitet"
    return ergebnis, ("" if offen else neu), konflikte, pruefung


@kern.werkzeug("Bringt die Quelle in deinen Story-Zweig, statt `git merge`: quelle main (der Hauptzweig des Produkts; den arbeitet die Plattform in der "
               "Merge-Queue ein, du nur nach einer Rückgabe, deren Text es verlangt, nie bei geändertem Stand oder `objekte_unecht` und nie bloß für den fertigen Bericht. "
               "Ausnahme: Ist ein voller Lauf am eigenen Commit aus einem Grund der Umgebung rot (zum Beispiel sandbox_fehlt) und der Hauptzweig inzwischen "
               "weiter, arbeitet der Umsetzer ihn ohne Rückgabe ein und misst den neuen Commit voll.) oder "
               "geruest (`refs/geruest/kopf`, der Stand des Gerüsts in einem Produkt aus dem Gerüst). Nur mit gültigem Claim und Fence, vor dem fertigen "
               "Bericht, mit sauberem Arbeitsbaum (sonst erst commit_erstellen). Ergebnis: aktuell (nichts zu tun), vorgespult, eingearbeitet (Merge-Commit) oder "
               "konflikt: Dann stehen die Marken in den genannten Dateien, löse sie mit Write oder Edit und schließe mit `commit_erstellen` ab (zwei Eltern). "
               "In einem Produkt aus dem Gerüst laufen vor dem Merge-Commit die festen Prüfungen; pruefung_rot: kein Commit, der Merge bleibt offen, behebe die "
               "befunde und schließe mit `commit_erstellen` ab. "
               "Dritte Quelle buendel:<kopf> (voller Commit-Hash): ein Bündel, das der Gründer als refs/buendel/<kopf> übernommen hat, nur wenn deine Story "
               "genau diesen Ref in was, braucht oder eingang nennt; immer ein Merge-Commit, nie Fast-Forward. Verweigert buendel_kopf_ungueltig, "
               "buendel_nicht_genannt, buendel_nicht_uebernommen, buendel_ref_abweichend. "
               "Dateien von der Sperrliste des Takts (Workflows, Lockfiles, Regeln) kommen mit; das Fachreview nach Pfad prüft danach.")
@integration.meldet
def einarbeiten_anfordern(eintrag_id: str, fence: int, produkt: str, quelle: str):
    m = kern.modell()
    wer = kern.ich(m)
    buendel = isinstance(quelle, str) and quelle.startswith(BUENDEL_QUELLE)
    if not buendel and quelle not in QUELLEN:
        raise kern.Verweigert("quelle_ungueltig", erlaubt=sorted(QUELLEN) + [BUENDEL_QUELLE + "<kopf>"])
    kopf = quelle[len(BUENDEL_QUELLE):] if buendel else ""
    if buendel and not prueflauf.COMMIT.fullmatch(kopf):
        raise kern.Verweigert("buendel_kopf_ungueltig", ersatz="quelle ist buendel:<voller Commit-Hash des Kopfes>")
    produkt = produkt_waehlen(m, wer, produkt)
    if quelle == "geruest" and produkt not in integration.produkte_aus_geruest(m):
        raise kern.Verweigert("produkt_nicht_aus_geruest", erlaubt=sorted(integration.produkte_aus_geruest(m)))
    autor = _agent_identitaet(wer)
    with kern.lesen() as db:  # S-672: ohne gültigen Claim und Arbeitsbaum startet kein fsck
        _claim(db, eintrag_id, fence, wer)
    _arbeitsbaum(eintrag_id, produkt)
    befunde = integration.objekte_vorab([produkt])  # S-672: fsck außerhalb der Transaktion
    with kern.transaktion() as db:
        eintrag = _claim(db, eintrag_id, fence, wer)
        if buendel and not _buendel_genannt(eintrag, kopf):
            raise kern.Verweigert("buendel_nicht_genannt", ref=BUENDEL_REF + kopf,
                                  ersatz="Die Story nennt diesen Ref nicht in was, braucht oder eingang. Der T-PO trägt ihn ein, du nicht am eigenen Claim.")
        ordner, gitdir = _arbeitsbaum(eintrag_id, produkt)
        alt = _kopf(ordner, eintrag_id)
        _andere_vorgaenge(gitdir)
        if _offene_einarbeitung(gitdir):
            raise kern.Verweigert("einarbeitung_offen", ersatz="Löse die Konflikte und schließe mit `commit_erstellen` ab, bevor du neu einarbeitest.")
        integration.objekte_verlangen(produkt, befunde)
        if quelle == "main":
            zweig = integration.hauptzweig(produkt)
            if not zweig:
                raise kern.Verweigert("kein_hauptzweig", produkt=produkt, ersatz="In produkte/<produkt> ist kein Zweig ausgecheckt. Das richtet Gruender.")
            ref = f"refs/heads/{zweig}"
        else:
            ref = BUENDEL_REF + kopf if buendel else integration.GERUEST_REF
        ziel = _ref(ordner, ref)
        if buendel and not ziel:
            raise kern.Verweigert("buendel_nicht_uebernommen", ref=ref,
                                  ersatz=f"Der Gründer übernimmt es im eigenen Terminal: ./firma buendel uebernehmen <datei> {kopf} --produkt {produkt}")
        if buendel and ziel != kopf:
            raise kern.Verweigert("buendel_ref_abweichend", ref=ref, ersatz="Der Ref zeigt nicht auf den genannten Commit. Der Gründer prüft ihn.")
        if not ziel:
            raise kern.Verweigert("quelle_fehlt", ref=ref, **({"ersatz": f"Gruender holt den Stand des Gerüsts: ./firma produkt abgleichen {produkt}"}
                                                              if quelle == "geruest" else {}))
        if _git(ordner, "merge-base", "--is-ancestor", ziel, alt).returncode == 0:
            ergebnis, neu, konflikte, pruefung = "aktuell", alt, [], {}
        else:
            firma = integration.firmen_identitaet()
            ergebnis, neu, konflikte, pruefung = _einarbeiten(db, eintrag_id, produkt, ordner, alt, ziel, autor, firma, ref,
                                                              produkt in integration.produkte_aus_geruest(m), nie_vorspulen=buendel)
        kern.nachweis("backlog.einarbeiten_anfordern", {"story": eintrag_id, "produkt": produkt, "quelle": quelle, "ref": ref, "alt": alt, "ziel": ziel,
                                                        "ergebnis": ergebnis, **({"commit": neu} if neu and ergebnis != "aktuell" else {}),
                                                        **({"konflikte_zahl": len(konflikte)} if konflikte else {}), **pruefung}, db=db)
    antwort = {"ergebnis": ergebnis, "quelle": quelle, "ref": ref, "zweig": f"story/{eintrag_id}", "ordner": f"werkstatt/{eintrag_id}/{produkt}"}
    if neu and ergebnis != "aktuell":
        antwort["commit"] = neu
    if konflikte:
        antwort.update(konflikte=konflikte[:integration.DATEIEN_MAX], konflikte_zahl=len(konflikte),
                       hinweis="Löse die Marken (<<<<<<<, =======, >>>>>>>) in diesen Dateien mit Write oder Edit. Bei Dateien ohne Marken (gelöscht gegen "
                               "geändert, Datei gegen Ordner) entscheidest du, was bleibt. Dann commit_erstellen; der Commit hat zwei Eltern.")
    antwort.update(pruefung)
    if ergebnis == "pruefung_rot":
        antwort["hinweis"] = ("Die festen Prüfungen sind auf dem Merge rot, darum gibt es noch keinen Commit. Der Merge ist offen: Behebe die befunde mit Write "
                              "oder Edit, dann commit_erstellen; der Commit hat zwei Eltern.")
    return antwort


# --- S-654: Arbeitsbäume abgeschlossener Stories räumen ----------------------
# `git fsck` (`integration.objekte_pruefen`) liest die Daten jedes Arbeitsbaums; ohne Räumen wächst seine Laufzeit mit jeder Story (Befund vom 26.11.2026).
# Geräumt wird nur der Arbeitsbaum einer abgenommenen oder verworfenen Story, nur mit `git worktree remove` ohne `--force`; der Zweig bleibt. Beide Zustände
# sind Endzustände, kein Claim schreibt dort mehr. Alle Funktionen hier laufen ohne offene Transaktion.

RAEUM_MARKE = "arbeitsbaum:"  # `arbeitsbaum:<story>:<produkt>` in takt_versuche (gemeldet 0): zustand = Grund, je Story, Produkt und Grund eine Meldung
RAEUM_TAG_MARKE = "arbeitsbaum_tag:"  # eine Zeile, zustand = Tag (UTC), an dem der Takt zuletzt nachgeholt hat
# Mit `--ignored`: `worktree remove` ohne `--force` verweigert bei geänderten und unversionierten Dateien, löscht ignorierte aber ohne Rückfrage.
RAEUM_STATUS = ("-c", "core.fsmonitor=false", "status", "--porcelain", "-z", "--ignored", "--untracked-files=normal", "--ignore-submodules=all")


def _behalten(ordner, gitdir, story):
    """(grund, zahl), warum der Arbeitsbaum stehen bleibt, ("", 0), wenn er geräumt werden darf. `zahl` zählt betroffene Dateien oder Ordner."""
    if any(os.path.lexists(Path(gitdir) / name) for name in integration.VORGAENGE):
        return "vorgang_offen", 0
    zweig = _git(ordner, "symbolic-ref", "-q", "HEAD")
    if zweig.returncode != 0 or zweig.stdout.strip() != f"refs/heads/story/{story}":
        return "falscher_zweig", 0  # an einem losgelösten HEAD hingen Commits, die nach dem Räumen kein Zweig mehr hält
    # Vor `status`: `worktree remove` stiege in ein befülltes Untermodul ab, dessen Konfiguration niemand prüft (Prüfung zu 054, Befund 3).
    unter = _untermodule(ordner)
    if unter:
        return "untermodul", len(unter)
    index = _git(ordner, "ls-files", "-v", "-z")
    if index.returncode != 0:
        return "git_fehler", 0
    # Kleinbuchstabe: assume-unchanged, `S`: skip-worktree. Beides verbirgt Änderungen vor `status`.
    verborgen = [t for t in index.stdout.split("\0") if t and (t[0].islower() or t[0] == "S")]
    if verborgen:
        return "index_verborgen", len(verborgen)
    status = _git(ordner, *RAEUM_STATUS)
    if status.returncode != 0:
        return "git_fehler", 0
    eintraege = [t for t in status.stdout.split("\0") if t]
    return ("nicht_gesichert_oder_ignoriert", len(eintraege)) if eintraege else ("", 0)


def _baum_raeumen(story, produkt, ordner):
    """Ein Arbeitsbaum: (True, "", 0) geräumt, sonst (False, grund, zahl). Wirft nicht."""
    try:
        gitdir = prueflauf.arbeitsbaum_gitdir(ordner, produkt)
        grund, zahl = _behalten(ordner, gitdir, story)
        if grund:
            return False, grund, zahl
        lauf = integration._git(kern.home() / "produkte" / produkt, "-c", "core.fsmonitor=false", "worktree", "remove", "--", str(ordner))
        if lauf.returncode != 0 or os.path.lexists(ordner):
            return False, "git_verweigert", 0
        return True, "", 0
    except kern.Verweigert as fehler:
        integration.unsicher_melden(fehler)
        return False, fehler.grund, 0
    except subprocess.TimeoutExpired:
        return False, "zeitlimit", 0
    except Exception as fehler:  # bewusst breit: Räumen hält weder Abnahme noch Takt an
        return False, f"fehler_{type(fehler).__name__}", 0


def _arbeitsbaeume(story):
    """[(produkt, ordner)] der Arbeitsbäume `werkstatt/<story>/<produkt>`, nur aus Dateien bestimmt. Notizordner, Verweise und fremde Repos zählen nicht."""
    basis = kern.home() / "werkstatt" / story
    if not prueflauf.STORY.fullmatch(story or "") or basis.is_symlink() or not basis.is_dir():
        return []
    return [(o.name, o) for o in sorted(basis.iterdir())
            if prueflauf.NAME.fullmatch(o.name) and not o.is_symlink() and o.is_dir() and prueflauf.arbeitsbaum_gitdir(o, o.name) is not None]


def _liegen_lassen(m, story, produkt, grund, zahl, akteur):
    """Meldet einen stehen gebliebenen Arbeitsbaum dem T-PO des Teams (ohne T-PO dem Stab), je Story, Produkt und Grund einmal. Die Nachricht nennt keine
    Dateinamen: Sie stammen aus dem Arbeitsbaum eines Agenten."""
    schluessel = f"{RAEUM_MARKE}{story}:{produkt}"
    with kern.transaktion() as db:
        vorher = db.execute("SELECT zustand FROM takt_versuche WHERE schluessel = ?", (schluessel,)).fetchone()
        if vorher is not None and vorher["zustand"] == grund:
            return
        db.execute("INSERT OR REPLACE INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, ?, ?, 0)", (schluessel, grund, zahl))
        zeile = db.execute("SELECT team FROM eintraege WHERE id = ?", (story,)).fetchone()
        an = m["teams"].get((zeile["team"] if zeile else "") or "", {}).get("po_agent") or "stabs-agent"
        text = (f"Der Arbeitsbaum werkstatt/{story}/{produkt} der abgeschlossenen Story {story} bleibt stehen (Grund {grund}"
                + (f", betroffen: {zahl}" if zahl else "") + f"). Die Plattform entfernt nur saubere Arbeitsbäume, ohne --force; der Zweig story/{story} bleibt "
                f"in jedem Fall. Ansehen: `git -C werkstatt/{story}/{produkt} status --ignored`. Ist nichts mehr zu sichern, räumt der nächste Durchgang "
                "(`./firma werkstatt raeumen`, der Takt einmal am Tag), sobald der Baum sauber ist.")
        nachricht = bus.plattform_senden(db, "backlog", an, "info.system.notice", schluessel, text)
        kern.nachweis("werkstatt.arbeitsbaum_bleibt", {"story": story, "produkt": produkt, "grund": grund, "zahl": zahl, "nachricht": nachricht},
                      akteur=akteur, db=db)


def raeumen(stories, akteur=None):
    """Räumt die Arbeitsbäume dieser Einträge, aber nur von Stories, die in der Datenbank abgenommen oder verworfen sind; alle anderen bleiben unberührt.
    Liefert {"geraeumt": [{story, produkt}], "geblieben": [{story, produkt, grund}], "fehler": [{story, schritt, fehler}]}, nur mit Inhalt. Wirft nicht
    (`Exception`): Der Aufrufer hat seine Abnahme oder Verwerfung schon gespeichert."""
    ergebnis = {"geraeumt": [], "geblieben": [], "fehler": []}
    try:
        m = kern.modell()
        with kern.lesen() as db:
            fertig = [s for s in stories if db.execute("SELECT 1 FROM eintraege WHERE id = ? AND ebene = 'story' AND status IN (?, ?)",
                                                       (s, *planung.ENDE)).fetchone()]
    except Exception as fehler:
        ergebnis["fehler"].append({"story": "", "schritt": "lesen", "fehler": type(fehler).__name__})
        fertig = []
    for story in fertig:
        schritt = "suchen"
        try:
            with kern.lesen() as db:
                haelt = aussen.go_haelt_baum(db, story)  # S-442: Ein offener go-Schritt braucht die Quelle seines Pakets noch
            for produkt, ordner in _arbeitsbaeume(story):
                if haelt:
                    ergebnis["geblieben"].append({"story": story, "produkt": produkt, "grund": "go_offen"})
                    continue
                schritt = "raeumen"
                weg, grund, zahl = _baum_raeumen(story, produkt, ordner)
                schritt = "melden"
                if weg:
                    ergebnis["geraeumt"].append({"story": story, "produkt": produkt})
                    with kern.transaktion() as db:
                        db.execute("DELETE FROM takt_versuche WHERE schluessel = ?", (f"{RAEUM_MARKE}{story}:{produkt}",))
                        kern.nachweis("werkstatt.arbeitsbaum_geraeumt", {"story": story, "produkt": produkt}, akteur=akteur, db=db)
                else:
                    ergebnis["geblieben"].append({"story": story, "produkt": produkt, "grund": grund})
                    _liegen_lassen(m, story, produkt, grund, zahl, akteur)
        except Exception as fehler:
            ergebnis["fehler"].append({"story": story, "schritt": schritt, "fehler": type(fehler).__name__})
    return {k: v for k, v in ergebnis.items() if v}


def alle_raeumen(akteur=None):
    """Nachholen (`./firma werkstatt raeumen`, einmal am Tag der Takt): `raeumen` für jede abgeschlossene Story mit einem Ordner unter `werkstatt/`."""
    with kern.lesen() as db:
        stories = [z["id"] for z in db.execute("SELECT id FROM eintraege WHERE ebene = 'story' AND status IN (?, ?) ORDER BY rowid", planung.ENDE)]
    return raeumen([s for s in stories if (kern.home() / "werkstatt" / s).is_dir()], akteur=akteur)


@kern.antwortet
def nachholen():
    """`alle_raeumen` als Antwort für die CLI."""
    return alle_raeumen()


def taeglich_raeumen():
    """Für den Takt: `alle_raeumen` höchstens einmal je Kalendertag (UTC). Die Marke steht vor dem Räumen; scheitert es, kommt es am nächsten Tag wieder."""
    tag = kern.jetzt().date().isoformat()
    with kern.transaktion() as db:
        zeile = db.execute("SELECT zustand FROM takt_versuche WHERE schluessel = ?", (RAEUM_TAG_MARKE,)).fetchone()
        if zeile is not None and zeile["zustand"] == tag:
            return None
        db.execute("INSERT OR REPLACE INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, ?, 0, 0)", (RAEUM_TAG_MARKE, tag))
    return alle_raeumen(akteur="takt")


# --- BP2-S2.2 (S-1254, ADR 130): Leseverb `arbeitsbaum_lesen` -------------------
# Lesendes git im Arbeitsbaum ohne Bash. Die Bash-Form (`git -C werkstatt/... <lesebefehl>`) bleibt, wie sie ist; dieses Verb erweitert sie nicht und sperrt sie
# nicht. Feste Befehle, keine freien Optionen: Ref und Pfad werden hier geprüft und stehen nie als Option im git-Aufruf.
LESE_BEFEHLE = ("log", "show", "diff", "rev-parse", "ls-tree", "sha256")
LESE_ROLLEN = ("umsetzung_code", "umsetzung_text", "pruefung_team", "pruefung_aussen")
LESE_MAX = 20000  # Zeichen der Ausgabe; mehr wird gekürzt und `gekuerzt` nennt es
LESE_LOG_MAX = 50  # Commits je `log`
LESE_REF = re.compile(r"[A-Za-z0-9_@][A-Za-z0-9_./~^@{}+-]{0,199}")  # nie mit `-` beginnend, kein `:`, kein Leerraum
LESE_UMGEBUNG_AUS = ("GIT_EXTERNAL_DIFF", "GIT_PAGER", "PAGER", "GIT_DIFF_OPTS", "GIT_ASKPASS", "GIT_SSH", "GIT_SSH_COMMAND")


def _lese_bereiche():
    """Die verdeckten Bereiche der Firma, je als Tupel der Pfadteile."""
    import guard
    return (guard.ANKER, guard.INJEKTIONSREGISTER, guard.DETAIL, guard.UMZUG)


def _lese_geheim(teile):
    """Ist der Pfad (Teile) wie im Guard gesperrt? `.git`, `guard.GEHEIM` je Teil, `guard.GEHEIM_PFADE`, verdeckte Bereiche; ohne Groß/klein."""
    import guard
    klein = [t.casefold() for t in teile]
    if any(t == ".git" or any(fnmatch.fnmatchcase(t, muster) for muster in guard.GEHEIM) for t in klein):
        return True
    if guard.Pruefung._geheim_pfad(klein):
        return True
    return any(tuple(klein[:len(bereich)]) == bereich for bereich in _lese_bereiche())


def _lese_pfad(ordner, pfad):
    """Prüft `pfad` (relativ zur Produktwurzel) wie der Guard: `pfad_ausserhalb` (absolut, `..`, leerer Teil, Steuerzeichen, Joker, Symlink auf dem Weg
    oder Ziel außerhalb), `pfad_verdeckt` (`_lese_geheim`). Gibt den normalisierten Pfad zurück."""
    if not pfad:
        return ""
    if "\0" in pfad or "\\" in pfad or pfad.startswith(("/", "~", ":")) or re.match(r"[A-Za-z]:", pfad) or any(ord(z) < 32 for z in pfad):
        raise kern.Verweigert("pfad_ausserhalb", pfad=pfad)
    if any(z in pfad for z in "*?["):  # git läse den Pfad als Muster und träfe damit, was `_lese_geheim` als Text nicht erkennt
        raise kern.Verweigert("pfad_ausserhalb", pfad=pfad, ursache="joker")
    teile = pfad.split("/")
    if any(t in ("", "..") for t in teile[:-1]) or teile[-1] == ".." or (teile[-1] == "" and len(teile) > 1 and teile[-2] == ""):
        raise kern.Verweigert("pfad_ausserhalb", pfad=pfad)
    teile = [t for t in teile if t not in ("", ".")]
    if _lese_geheim(teile):
        raise kern.Verweigert("pfad_verdeckt", pfad=pfad)
    stufe = Path(ordner)
    for teil in teile:
        stufe = stufe / teil
        if stufe.is_symlink():
            raise kern.Verweigert("pfad_ausserhalb", pfad=pfad, ursache="symlink")
    return "/".join(teile)


def _lese_ausschluss():
    """Pathspecs, die Geheimes aus `log`, `diff` und `show` ohne Pfad ausnehmen (wie im Guard): je Muster der Name selbst und alles darunter, ohne
    Groß/klein."""
    import guard
    muster = [f"**/{m}" for m in guard.GEHEIM] + ["**/" + "/".join(m) for m in guard.GEHEIM_PFADE] + ["/".join(b) for b in _lese_bereiche()]
    return [f":(exclude,glob,icase){m}{rest}" for m in muster for rest in ("", "/**")] + [":(exclude).git"]


def _lese_git(ordner, *teile):
    """Wie `_git`, aber mit Pager aus, ohne externe Diff- und Textconv-Programme und ohne Umgebungsvariablen, die Programme nachladen."""
    prueflauf.git_konfiguration_pruefen(ordner)
    umgebung = {**sicherung.git_umgebung(), **prueflauf.git_orte(ordner), **OHNE_FREMDE_KONFIGURATION}
    for name in LESE_UMGEBUNG_AUS:
        umgebung.pop(name, None)
    umgebung["GIT_PAGER"] = "cat"
    umgebung["GIT_OPTIONAL_LOCKS"] = "0"
    return subprocess.run(["git", "-C", str(ordner), *integration.OHNE_HOOKS, "-c", "core.fsmonitor=false", "-c", "core.pager=cat", "-c", "diff.external=",
                           "--no-pager", *teile], capture_output=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, env=umgebung, timeout=60)


@kern.werkzeug("Lesendes git im Arbeitsbaum `werkstatt/<story>/<produkt>`, ohne Shell und ohne Claim (BP2-S2.2, ADR 130). `befehl` genau log, show, diff, "
               "rev-parse, ls-tree oder sha256, `ref` (Standard HEAD; bei sha256 leer: die Datei im Arbeitsbaum), `pfad` relativ zur Produktwurzel; keine freien "
               "Optionen. Rollen: umsetzung_code, umsetzung_text, pruefung_team, pruefung_aussen. Ausgabe höchstens 20000 Zeichen, eine Kürzung steht in "
               "`gekuerzt`. Die Bash-Form `git -C werkstatt/... ` bleibt wie sie ist. Verweigert befehl_nicht_erlaubt, ref_ungueltig (auch ein Wert mit "
               "führendem Minus), pfad_ausserhalb, pfad_verdeckt, arbeitsbaum_fehlt, pfad_fehlt.", liest=True)
def arbeitsbaum_lesen(story: str, produkt: str, befehl: str, ref: str = "", pfad: str = ""):
    m = kern.modell()
    wer = kern.ich(m)
    if kern.profil_von(wer, m) not in LESE_ROLLEN:
        raise kern.Verweigert("rolle_nicht_erlaubt", erlaubt=list(LESE_ROLLEN))
    kern.pflicht(story=story, befehl=befehl)
    if befehl not in LESE_BEFEHLE:
        raise kern.Verweigert("befehl_nicht_erlaubt", erlaubt=list(LESE_BEFEHLE))
    ref, pfad = ref or "", pfad or ""
    if ref and (not LESE_REF.fullmatch(ref) or ".." in ref or ref.endswith(".lock") or "@{" in ref and not ref.endswith("}")):
        raise kern.Verweigert("ref_ungueltig", ref=ref[:80])
    if not produkt or not prueflauf.NAME.fullmatch(produkt):
        raise kern.Verweigert("arbeitsbaum_fehlt", produkte=[produkt or ""], ersatz="Erst `arbeitsbaum_anlegen` für dieses Produkt.")
    ordner, _gitdir = _arbeitsbaum(story, produkt)
    pfad = _lese_pfad(ordner, pfad)
    if befehl == "sha256":
        if not pfad:
            raise kern.Verweigert("pfad_fehlt", ersatz="sha256 braucht einen Pfad.")
        if ref:
            if not _ref(ordner, ref):
                raise kern.Verweigert("ref_ungueltig", ref=ref[:80])
            lauf = subprocess.run(["git", "-C", str(ordner), *integration.OHNE_HOOKS, "cat-file", "blob", f"{ref}:{pfad}"], capture_output=True,
                                  stdin=subprocess.DEVNULL, env={**sicherung.git_umgebung(), **prueflauf.git_orte(ordner), **OHNE_FREMDE_KONFIGURATION}, timeout=60)
            if lauf.returncode != 0:
                raise kern.Verweigert("pfad_fehlt", pfad=pfad, ref=ref)
            inhalt = lauf.stdout
        else:
            datei = Path(ordner) / pfad
            if datei.is_symlink() or not datei.is_file():
                raise kern.Verweigert("pfad_fehlt", pfad=pfad)
            inhalt = datei.read_bytes()
        return {"befehl": befehl, "ref": ref, "pfad": pfad, "ausgabe": hashlib.sha256(inhalt).hexdigest(), "bytes": len(inhalt), "gekuerzt": False}
    ref = ref or "HEAD"
    if not _ref(ordner, ref):
        raise kern.Verweigert("ref_ungueltig", ref=ref[:80])
    # `--ignore-submodules=all`: sonst startet git in einem befüllten Untermodul `status` mit dessen ungeprüfter Konfiguration.
    ohne_programme = ("--no-ext-diff", "--no-textconv", "--no-color", "--ignore-submodules=all")
    if befehl == "rev-parse":
        lauf = _lese_git(ordner, "rev-parse", "--verify", "-q", f"{ref}^{{commit}}")
    elif befehl == "ls-tree":
        lauf = _lese_git(ordner, "ls-tree", "-l", "-z", ref, "--", *([pfad] if pfad else []))  # -z: Namen ungequotet
    elif befehl == "show" and pfad:
        if _git(ordner, "cat-file", "-t", f"{ref}:{pfad}").stdout.strip() != "blob":  # ein Ordner listete Namen ungefiltert
            raise kern.Verweigert("pfad_fehlt", pfad=pfad, ref=ref)
        lauf = _lese_git(ordner, "show", *ohne_programme, f"{ref}:{pfad}")
    elif befehl == "show":
        lauf = _lese_git(ordner, "show", *ohne_programme, "--no-show-signature", "--stat", ref, "--", ".", *_lese_ausschluss())
    elif befehl == "diff":
        lauf = _lese_git(ordner, "diff", *ohne_programme, ref, "--", *([pfad] if pfad else ["."]), *_lese_ausschluss())
    else:  # log
        lauf = _lese_git(ordner, "log", "-n", str(LESE_LOG_MAX), "--no-show-signature", "--no-mailmap", *ohne_programme, "--format=%H %an %s", ref, "--",
                         *([pfad] if pfad else ["."]), *_lese_ausschluss())
    if lauf.returncode != 0:
        if pfad:
            raise kern.Verweigert("pfad_fehlt", pfad=pfad, ref=ref)
        raise kern.Verweigert("ref_ungueltig", ref=ref[:80])
    text = lauf.stdout
    if befehl == "ls-tree":  # Geheimes steht nicht in der Liste
        zeilen = [z for z in text.split("\0") if z and not _lese_geheim(z.split("\t", 1)[-1].split("/"))]
        text = "\n".join(zeilen) + ("\n" if zeilen else "")
    gesamt = len(text)
    return {"befehl": befehl, "ref": ref, "pfad": pfad, "ausgabe": text[:LESE_MAX], "gekuerzt": gesamt > LESE_MAX, "zeichen_gesamt": gesamt}


WERKZEUGE = [commit_erstellen, einarbeiten_anfordern, arbeitsbaum_lesen]
