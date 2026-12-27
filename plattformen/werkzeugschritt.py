"""S-723 (Z-38 A-k5, Träger SV-14, k5-Werkzeug; R2b, Reststory aus S-445): drei Werkzeugschritte des Architekten ohne den Gründer, ausgeliefert aus.

Zielentwurf 20261122T1700 Z. 421 bis 424, je hinter einem eigenen Schalter des Gründers (Tabelle `werkzeugschritt_schalter`, Migration
`106_werkzeugschritt_schalter`):
- GIT_RICHTEN (a, Inventar 3.9, `./firma produkt richten <produkt> --anlass vorgang_offen|kein_hauptzweig [--zweig <name>]`): Entscheidung E1 des Gründers
  03.12. Nur die zwei Anlässe, kein Eingriff verliert Daten: bei `vorgang_offen` den offenen Vorgang in produkte/<produkt> abbrechen (merge, rebase,
  cherry-pick oder revert mit `--abort`, `bisect reset`); bei `kein_hauptzweig` einen vorhandenen lokalen Zweig auschecken, den der Architekt nennt, nur wenn
  er den HEAD enthält und der Arbeitsbaum sauber ist. Vorher fsck (`integration.objekte_vorab`, `objekte_verlangen`), jeder Eingriff schreibt einen Nachweis.
  Nie reset --hard, clean, Zweige löschen, Konfiguration, Remotes oder Hooks ändern, nie push.
  Nachbesserung: Der Abbruch nur, wenn Index und Arbeitsbaum nichts tragen, was nicht von git kommt (`_verlustfrei`, Befund 1); der Zweig nur, wenn er genau
  auf dem HEAD steht (`zweig_nicht_auf_head`, Befund 2); Schalter, Werkzeugschritt und Dauerauftrag aller drei Schritte noch einmal unter der Sperre der
  Transaktion, in der Wirkung und Nachweis stehen (`_unter_sperre`, Befund 3).
  Zweite Prüfung: rebase-, cherry-pick-, revert-Abbruch und bisect reset nur, wenn kein im Vorgang entstandener Commit verloren geht
  (`_ohne_commitverlust`, `vorgang_mit_commits`, Befund 3); scheitert nach dem Git-Befehl der Befehl selbst oder der Nachweis, nimmt der Schritt das
  Auschecken zurück, ein nicht umkehrbarer Abbruch steht REFUSED mit den Feldern aus k12 in der Kette (`_nach_fehlschlag`, Befund 4).
  Dritte Prüfung, Befund 1: Vor dem Abbruch steht die Absicht `werkzeugschritt.git_richten_absicht` mit den Feldern aus k12 in der Kette, in der
  Transaktion des Eingriffs; ohne geschriebene Absicht kein Abbruch, und scheitern danach Nachweis und Zeile REFUSED, bleibt die Absicht.
- INTEGRIEREN (b, Inventar 6.5, `./firma produkt integrieren <story>`): dieselbe Logik wie `integration.integrieren_mensch` (vorspulen nur Fast-Forward,
  fsck, `vorgaenger_offen`, `hauptzweig_reserviert`, Etappenlauf-Stopp, `produkt_nicht_sauber`), nur lokal, kein push.
- UEBERNAHME (c, Inventar 6.6, `./firma produkt uebernahme <ziel>`): dieselbe Logik wie `integration.uebernahme_mensch`; liest und schreibt nur nach
  laufzeit/uebernahme/<ziel>/. PR und Merge bleiben Zieltor A beim Gründer.

Wer handelt (A3): nur der Architekt, auf seinem Weg an der CLI (`--als architekt`) innerhalb eines Werkzeugschritts (A4): `--werkzeugschritt AS-n` nennt einen
Außenschritt der Art werkzeug, den der Architekt begonnen hat (Status in_arbeit, `bedient_von` der Architekt), und `--dauerauftrag DA-n` den Dauerauftrag, unter
dem er ihn begonnen hat (A5, Kettenzeile `aussen.beginnen`); der Dauerauftrag gilt noch und deckt `aussen.beginnen`. `dauerauftrag.HANDLUNGEN` bleibt, wie es
ist. Keine Chat-Klausel und keine Vollmacht (`grundlage_unzulaessig`), kein Agent der Firma, keine Sitzung der Firma. Der Weg C (`--als architekt` mit
Chat-Klausel, ohne `--werkzeugschritt`) bleibt unverändert (A6). Kein MCP-Werkzeug (A11). Die Kette trägt je Schritt Akteur Architekt für `mensch:gruender`,
Grundlage Dauerauftrag, Ziel (Bezug des Werkzeugschritts), Zeit und Weg D (`dauerauftrag`).

Schalten nur der Gründer im eigenen Terminal (`./firma werkzeugschritt schalten <Befugnis> an|aus --grund … --mensch gruender`,
`handlung_weg.nur_gruender_terminal`); kein Wert in laufzeit/konfiguration.json, keine Rolle, kein Dauerauftrag und keine Vollmacht setzt einen Schalter. Es
gilt die jüngste Zeile je Befugnis; ein Stand, der nicht genau `an` ist, gilt als aus. Checked by: tests/test_s723_werkzeugschritte.py.

S-724 (Z-38 A-k5, Träger SV-14, k5-Werkzeug; R2c, Reststory aus S-445): die Werkzeugschritte 4 bis 7 von 7 (Zielentwurf 20261122T1700 Z. 425 bis 428),
dieselbe Tabelle, derselbe Weg (`weg`, `_im_schritt`), je Teil ein eigener Schalter (`BEFUGNISSE_S724`), ausgeliefert aus:
- PRODUKT_ANLEGEN (a, `./firma produkt anlegen|regeln <name>`): dieselbe Logik wie `integration.produkt_anlegen_mensch` und `produkt_regeln_mensch`. Lesart eng:
  Regeln setzt der Architekt nur für ein Produkt, das er im selben Werkzeugschritt angelegt hat, und nur, solange sein Register leer ist
  (`produkt_nicht_im_werkzeugschritt`, `register_vorhanden`); leeren nie (`leeren_im_werkzeugschritt`), keine Kopie des Gerüsts (`aus_geruest_im_werkzeugschritt`).
- TEAM_ANLEGEN und AGENT_ANLEGEN (b, `./firma team anlegen|einstellen`): dieselbe Form der Angaben wie `hr.team_anlegen_mensch` und `hr.agent_anlegen_mensch`,
  aber mit dem Architekten als Erbauer (Nachbesserung, Befund 1): dieselben Grenzen wie sein Werkzeug `hr.team_anlegen`/`hr.agent_anlegen`, also Topf
  weiterentwicklung (`budget`), `teams_grenze`, Plattformen und Rechte des Erbauers. Nur Profile aus
  `hr.ANLEGBARE_PROFILE` (profile.py, ohne Änderung) und keine freien Rechte. Entscheidung E1 des Gründers 03.12. (Variante A): Der Agenten-Teil hat
  den eigenen Schalter `agent_anlegen`; die Zeile E16-10 bleibt und gilt für `team einstellen` auf jedem anderen Weg.
- PRUEFUMGEBUNG_BAUEN (c, `./firma pruefumgebung bauen`, 6.9 Teil 1): dieselbe Logik wie `pruefumgebung.bauen_mensch`. `austausch verbinden` (6.9 Teil 2) hat
  keinen Werkzeugschritt.
- KRITERIUM_ERGEBNIS (d, `./firma kriterium ergebnis`, 3.4): derselbe einzige Schreibweg `backlog.kriterium_ergebnis_mensch`, also unverändert die Weigerungen
  aus S-445 und S-721 (`auswertung_fehlt`, `auswertung_abweichend`).
Der Werkzeugschritt dieser Teile hat dazu die Wirkung `keine` (`werkzeugschritt_ungueltig` mit `feld`). Checked by: tests/test_werkzeugschritt_s724.py.
S-724, Nachbesserung (zweite Prüfung): Befund 2 wie S-723 Befund 3: Schalter, Werkzeugschritt und Dauerauftrag aller sechs Handlungen noch einmal unter der
Sperre der Transaktion, in der die Wirkung und ihr Nachweis stehen (`_unter_sperre` als `vorab`), und der Nachweis `werkzeugschritt.*` in derselben
Transaktion (`danach`); scheitert er, fällt die Wirkung weg. Befund 1: `team anlegen` legt mit dem Team immer T-PO und T-AM an (auch bei agent_anlegen aus),
die Kettenzeile nennt sie unter `agenten`."""
import hashlib
import os
import sys
import traceback

import aussen
import dauerauftrag
import handlung_weg
import integration
import kern
import kettenfelder
import prozesse
import prueflauf

GIT_RICHTEN = "git_richten"
INTEGRIEREN = "integrieren"
UEBERNAHME = "uebernahme"
BEFUGNISSE = (GIT_RICHTEN, INTEGRIEREN, UEBERNAHME)
HANDLUNGEN = {"produkt.richten": GIT_RICHTEN, "produkt.integrieren": INTEGRIEREN, "produkt.uebernahme": UEBERNAHME}  # Handlung der CLI -> Befugnis
# S-724: die Teile (a) bis (d), je ein eigener Schalter; BEFUGNISSE und HANDLUNGEN von S-723 bleiben, wie sie sind.
PRODUKT_ANLEGEN = "produkt_anlegen"
TEAM_ANLEGEN = "team_anlegen"
AGENT_ANLEGEN = "agent_anlegen"
PRUEFUMGEBUNG_BAUEN = "pruefumgebung_bauen"
KRITERIUM_ERGEBNIS = "kriterium_ergebnis"
BEFUGNISSE_S724 = (PRODUKT_ANLEGEN, TEAM_ANLEGEN, AGENT_ANLEGEN, PRUEFUMGEBUNG_BAUEN, KRITERIUM_ERGEBNIS)
HANDLUNGEN_S724 = {"produkt.anlegen": PRODUKT_ANLEGEN, "produkt.regeln": PRODUKT_ANLEGEN, "team.anlegen": TEAM_ANLEGEN, "team.einstellen": AGENT_ANLEGEN,
                   "pruefumgebung.bauen": PRUEFUMGEBUNG_BAUEN, "kriterium.ergebnis": KRITERIUM_ERGEBNIS}
ALLE_BEFUGNISSE = (*BEFUGNISSE, *BEFUGNISSE_S724)
WIRKUNG_KEINE = "keine"
AN, AUS = "an", "aus"
SCHALTER_PRAEFIX = "WSS"
GRUND_MAX = prozesse.GRUND_MAX
ARCHITEKT = "unternehmensarchitekt"
WERKZEUG = "werkzeug"
VORGANG_OFFEN, KEIN_HAUPTZWEIG = "vorgang_offen", "kein_hauptzweig"
ANLAESSE = (VORGANG_OFFEN, KEIN_HAUPTZWEIG)  # Inventar 3.9, Texte `integration.GRUENDE_EINARBEITEN`
# E1 (a): je offenem Vorgang im Git-Verzeichnis von produkte/<produkt> der Abbruch, der ihn ohne Datenverlust beendet. Was `integration.VORGAENGE` sonst
# kennt (REBASE_HEAD oder sequencer allein), bricht der Schritt nicht ab (`vorgang_unbekannt`).
ABBRUCH = (("rebase-merge", ("rebase", "--abort")), ("rebase-apply", ("rebase", "--abort")), ("MERGE_HEAD", ("merge", "--abort")),
           ("CHERRY_PICK_HEAD", ("cherry-pick", "--abort")), ("REVERT_HEAD", ("revert", "--abort")), ("BISECT_LOG", ("bisect", "reset")))
ZWEIG_MAX = 100
# S-723 (Nachbesserung, dritte Prüfung, Befund 1): Kettentyp der Absicht vor dem Abbruch eines offenen Vorgangs (`git_richten`). Sie bindet die nicht
# umkehrbare Wirkung an einen schon geschriebenen Nachweis mit den Feldern aus k12.
ABSICHT = "werkzeugschritt.git_richten_absicht"
# S-723 (Nachbesserung, Befund 1): Baum, den git (merge-ort) bei einem Konflikt als Ergebnis der automatischen Zusammenführung festhält (`_verlustfrei`)
AUTO_MERGE = "AUTO_MERGE"
VERLUST_ERSATZ = ("Der Abbruch verwürfe, was im Index oder Arbeitsbaum steht und nicht von git kommt (etwa eine schon vorgemerkte Auflösung). Den Vorgang "
                  "schließt Gruender im Produkt selbst ab oder bricht ihn ab.")
# S-723 (Nachbesserung, Befund 2): Bei kein_hauptzweig nur ein Zweig, der genau auf dem HEAD steht; ein weiterer trüge Commits ohne Abnahme in den Hauptzweig.
ZWEIG_ERSATZ = ("Den Hauptzweig bewegt nur die Abnahme. Der Werkzeugschritt checkt nur einen Zweig aus, der genau auf dem HEAD steht; einen anderen richtet "
                "Gruender im Produkt selbst.")
# S-723 (Nachbesserung, zweite Prüfung, Befund 3): rebase-, cherry-pick-, revert-Abbruch und bisect reset setzen HEAD (und beim angehängten HEAD den
# Zweig) auf den Stand vor dem Vorgang. Ein Commit, der im Vorgang entstand, hinge danach an keinem Zweig mehr (`_ohne_commitverlust`).
COMMITS_ERSATZ = ("Der Abbruch verlöre Commits, die im Vorgang entstanden sind (etwa schon angewandte Picks oder ein bei edit geänderter Commit). Den "
                  "Vorgang schließt Gruender im Produkt selbst ab oder sichert die Commits und bricht ihn dann ab.")
SCHALTER_ERSATZ = "Einschalten nur der Gründer im eigenen Terminal: ./firma werkzeugschritt schalten <Befugnis> an --grund … --mensch gruender."
NUR_ARCHITEKT_ERSATZ = ("Diesen Werkzeugschritt hat nur der Architekt mit --als architekt --dauerauftrag DA-n --werkzeugschritt AS-n, innerhalb eines "
                        "Außenschritts der Art werkzeug, den er unter diesem Dauerauftrag begonnen hat. Gruender handelt im eigenen Terminal selbst.")


def schalter(db, befugnis):
    """Die Kennung der jüngsten Entscheidung des Gründers zu dieser Befugnis, wenn ihr Stand genau `an` ist; sonst None (keine Zeile, ein anderer Stand oder
    eine unbekannte Befugnis: aus). Liest nur."""
    if befugnis not in ALLE_BEFUGNISSE:
        return None
    zeile = db.execute("SELECT id, stand FROM werkzeugschritt_schalter WHERE befugnis = ? ORDER BY rowid DESC LIMIT 1", (befugnis,)).fetchone()
    return zeile["id"] if zeile is not None and zeile["stand"] == AN else None


def _schalter_an(db, befugnis):
    kennung = schalter(db, befugnis)
    if kennung is None:
        raise kern.Verweigert("werkzeugschritt_aus", befugnis=befugnis, ersatz=SCHALTER_ERSATZ)
    return kennung


def _sha256(text):
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()


def _schritt(db, kennung, dauerauftrag_id, wirkung=False):
    """A4, A5: der Werkzeugschritt `kennung`, ein Außenschritt der Art werkzeug in Arbeit, vom Architekten unter genau dem Dauerauftrag begonnen. Liefert seine
    Zeile, sonst REFUSED. S-724: mit `wirkung` (die Teile aus BEFUGNISSE_S724) nur mit der Wirkung nach außen `keine`."""
    if not isinstance(kennung, str) or not aussen.KENNUNG.fullmatch(kennung):
        raise kern.Verweigert("werkzeugschritt_fehlt", ersatz=NUR_ARCHITEKT_ERSATZ)
    zeile = db.execute("SELECT id, art, status, bedient_von, bezug, wirkung FROM aussenschritte WHERE id = ?", (kennung,)).fetchone()
    if zeile is None:
        raise kern.Verweigert("werkzeugschritt_unbekannt", id=kennung)
    if zeile["art"] != WERKZEUG:
        raise kern.Verweigert("kein_werkzeugschritt", id=kennung, art=zeile["art"])
    if wirkung and zeile["wirkung"] != WIRKUNG_KEINE:
        raise kern.Verweigert("werkzeugschritt_ungueltig", id=kennung, feld="wirkung", wirkung=zeile["wirkung"] or "", erwartet=WIRKUNG_KEINE)
    if zeile["status"] != "in_arbeit":
        raise kern.Verweigert("werkzeugschritt_nicht_begonnen", id=kennung, status=zeile["status"])
    if zeile["bedient_von"] != ARCHITEKT:
        raise kern.Verweigert("werkzeugschritt_nicht_vom_architekten", id=kennung)
    beginn = kern.nachweis_zeile("aussen.beginnen", kennung)
    auftrag = beginn.get("auftrag") if isinstance(beginn.get("auftrag"), dict) else {}
    if beginn.get("agent") != ARCHITEKT or auftrag.get("art") != "dauerauftrag" or not auftrag.get("id"):
        raise kern.Verweigert("werkzeugschritt_ohne_dauerauftrag", id=kennung,
                              ersatz="Den Werkzeugschritt beginnt der Architekt unter einem Dauerauftrag: ./firma aussen beginnen <AS-n> --als architekt --dauerauftrag DA-n")
    if auftrag["id"] != dauerauftrag_id:
        raise kern.Verweigert("dauerauftrag_anderer", id=kennung, begonnen_unter=auftrag["id"])
    return dict(zeile)


def _ausserhalb_der_firma():
    """Wie `dauerauftrag.als_architekt`: nicht aus einem Lauf oder einer Sitzung der Firma, nur aus der Claude-Session des Architekten."""
    if kern.agent_umgebung_roh():
        raise kern.Verweigert("architekt_nur_ausserhalb_der_firma", umgebung="COASE_AGENT")
    for variable in dauerauftrag.FIRMA_VARIABLEN[1:]:
        if os.environ.get(variable):
            raise kern.Verweigert("architekt_nur_ausserhalb_der_firma", umgebung=variable)
    aus = dauerauftrag._firma_prozess()
    if aus:
        raise kern.Verweigert("architekt_nur_ausserhalb_der_firma", prozess=aus)
    if not os.environ.get("CLAUDECODE"):
        raise kern.Verweigert("architekt_nur_aus_claude_sitzung", ersatz="Im eigenen Terminal handelt Gruender selbst: --mensch gruender, ohne --als.")


@kern.antwortet
def weg(handlung, als="", werkzeugschritt="", dauerauftrag_id="", chat=False, vollmacht=False, fuer="gruender"):
    """Der Weg des Architekten in einen Werkzeugschritt: prüft und liefert `{kontext}`, die CLI setzt ihn für den Rest des Aufrufs. Schreibt bei Erfolg nichts.
    Reihenfolge: `werkzeugschritt_handlung_unbekannt`, `nur_architekt` (ohne `--als architekt`), `architekt_nur_ausserhalb_der_firma`,
    `architekt_nur_aus_claude_sitzung`, `architekt_nur_fuer_gruender`, `grundlage_unzulaessig` (Chat-Klausel oder Vollmacht), `grundlage_fehlt`,
    `werkzeugschritt_aus` (Schalter des Gründers, vor jeder Prüfung des Schritts), dann der Werkzeugschritt (`_schritt`) und der Dauerauftrag (gilt und deckt
    `aussen.beginnen`)."""
    befugnis = HANDLUNGEN.get(handlung) or HANDLUNGEN_S724.get(handlung)
    if befugnis is None:
        raise kern.Verweigert("werkzeugschritt_handlung_unbekannt", handlung=str(handlung)[:64], erlaubt=sorted({**HANDLUNGEN, **HANDLUNGEN_S724}))
    if als != "architekt":
        raise kern.Verweigert("nur_architekt", handlung=handlung, ersatz=NUR_ARCHITEKT_ERSATZ)
    _ausserhalb_der_firma()
    if fuer != "gruender":
        raise kern.Verweigert("architekt_nur_fuer_gruender")
    if chat or vollmacht:
        raise kern.Verweigert("grundlage_unzulaessig", handlung=handlung,
                              ersatz="Im Werkzeugschritt gilt nur der Dauerauftrag, unter dem der Architekt ihn begonnen hat (--dauerauftrag DA-n). "
                                     "Mit Gruenders Wort im Chat bleibt der Weg ohne --werkzeugschritt.")
    if not dauerauftrag_id:
        raise kern.Verweigert("grundlage_fehlt", ersatz=NUR_ARCHITEKT_ERSATZ)
    with kern.lesen() as db:
        kennung = _schalter_an(db, befugnis)
        zeile = _schritt(db, werkzeugschritt, dauerauftrag_id, wirkung=befugnis in BEFUGNISSE_S724)
    dauerauftrag._dauerauftrag_pruefen(dauerauftrag_id, "aussen.beginnen")
    auftrag = {"art": "dauerauftrag", "id": dauerauftrag_id, "werkzeugschritt": zeile["id"], "befugnis": befugnis, "schalter": kennung}
    return {"kontext": dauerauftrag._kontext(handlung, f"dauerauftrag:{dauerauftrag_id}", auftrag)}


def im_schritt():
    """Handelt der Aufruf in einem Werkzeugschritt (Kontext aus `weg`)?"""
    return bool((kern.architekt_auftrag() or {}).get("werkzeugschritt"))


def _im_schritt(befugnis, art):
    """Vor der Wirkung noch einmal: Kontext aus `weg` für genau diese Befugnis, Schalter an, Werkzeugschritt und Dauerauftrag gelten. S-720 (SV-06): dann die
    Pflichtfelder der Handlung `art` aus k12 (Grundlage der Dauerauftrag, Ziel der Bezug des Werkzeugschritts, Zeit, Weg dauerauftrag), vor jeder Wirkung.
    Liefert (Auftrag, Kennung des Schalters, Zeile des Werkzeugschritts)."""
    auftrag = kern.architekt_auftrag() or {}
    if auftrag.get("art") != "dauerauftrag" or not auftrag.get("werkzeugschritt") or auftrag.get("befugnis") != befugnis:
        raise kern.Verweigert("nur_architekt", befugnis=befugnis, ersatz=NUR_ARCHITEKT_ERSATZ)
    with kern.lesen() as db:
        kennung = _schalter_an(db, befugnis)
        zeile = _schritt(db, auftrag["werkzeugschritt"], auftrag.get("id"), wirkung=befugnis in BEFUGNISSE_S724)
    dauerauftrag._dauerauftrag_pruefen(auftrag["id"], "aussen.beginnen")
    kettenfelder.pruefen(art, ziel=zeile["bezug"])
    return auftrag, kennung, zeile


def _bindung(auftrag, kennung, zeile):
    """Die Felder aus k12 für die Kette: Grundlage (Dauerauftrag), Ziel (Bezug des Werkzeugschritts), Schalter; Akteur, Zeit und Weg trägt die Zeile selbst."""
    return {"werkzeugschritt": zeile["id"], "dauerauftrag": auftrag["id"], "ziel": zeile["bezug"], "schalter": kennung, "architekt": True}


def _unter_sperre(db, auftrag, befugnis):
    """S-723 (Nachbesserung, Befund 3): in der Schreibtransaktion `db`, in der Wirkung und Nachweis stehen, noch einmal Schalter, Werkzeugschritt und
    Dauerauftrag. Schaltet der Gründer zwischen `_im_schritt` und der Wirkung aus oder widerruft er den Dauerauftrag, verweigert der Schritt hier, vor der
    Wirkung. Liefert (Kennung des Schalters, Zeile des Werkzeugschritts)."""
    kennung = _schalter_an(db, befugnis)
    zeile = _schritt(db, auftrag["werkzeugschritt"], auftrag.get("id"), wirkung=befugnis in BEFUGNISSE_S724)
    dauerauftrag._dauerauftrag_pruefen(auftrag["id"], "aussen.beginnen")  # liest über eine eigene Verbindung; schreiben kann bis zum Ende niemand
    return kennung, zeile


# --- (a) Git-Zustand im Produkt richten -----------------------------------------

def _vorgang(gitdir):
    """(Name, Abbruch) des offenen Vorgangs im Git-Verzeichnis, (Name, None) bei einem Vorgang ohne Abbruch in ABBRUCH, sonst None."""
    for name, befehl in ABBRUCH:
        if os.path.lexists(gitdir / name):
            return name, befehl
    for name in integration.VORGAENGE:
        if os.path.lexists(gitdir / name):
            return name, None
    return None


def _kopf(repo):
    antwort = integration._git(repo, "rev-parse", "--verify", "-q", "HEAD")
    return antwort.stdout.strip() if antwort.returncode == 0 else ""


def _lesen(pfad):
    try:
        return pfad.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return ""


def _commit(repo, wert):
    """Der Commit zu `wert` (Name oder Kennung), sonst ""."""
    if not wert or wert.startswith("-"):
        return ""
    antwort = integration._git(repo, "rev-parse", "--verify", "-q", f"{wert}^{{commit}}")
    return antwort.stdout.strip() if antwort.returncode == 0 else ""


def _ziel_des_abbruchs(repo, gitdir, name, vorher):
    """Der Commit, auf den der Abbruch HEAD setzt, aus dem Zustand, den git für den Vorgang festhält: rebase `<dir>/orig-head`; cherry-pick und revert einer
    Folge `sequencer/head` (ein einzelner Pick oder Revert und merge lassen HEAD stehen); bisect `BISECT_START`. "" wenn er sich nicht lesen lässt."""
    if name in ("rebase-merge", "rebase-apply"):
        return _commit(repo, _lesen(gitdir / name / "orig-head"))
    if name in ("CHERRY_PICK_HEAD", "REVERT_HEAD"):
        folge = gitdir / "sequencer" / "head"
        return _commit(repo, _lesen(folge)) if os.path.lexists(folge) else vorher
    if name == "BISECT_LOG":
        start = _lesen(gitdir / "BISECT_START")
        return (_commit(repo, f"refs/heads/{start}") if start else "") or _commit(repo, start)
    return vorher


def _ohne_commitverlust(repo, gitdir, produkt, name, vorher):
    """S-723 (Nachbesserung, zweite Prüfung, Befund 3; E1 „keiner der beiden Eingriffe verliert Daten“): Der Abbruch geht nur, wenn der HEAD vor dem Abbruch
    (`vorher`) danach noch erreichbar ist: gleich dem Ziel des Abbruchs, Vorfahre davon, oder in einem Zweig oder Tag, den der Abbruch nicht bewegt (also nicht
    der Zweig, an dem HEAD gerade hängt). Sonst verweigert `vorgang_mit_commits` (ursache `commits_im_vorgang`, bei unlesbarem Ziel `ziel_unbekannt`).
    Liefert das Ziel (den HEAD nach dem Abbruch). Liest nur."""
    ziel = _ziel_des_abbruchs(repo, gitdir, name, vorher)
    if not vorher:
        return ziel
    if not ziel:
        raise kern.Verweigert("vorgang_mit_commits", produkt=produkt, vorgang=name, ursache="ziel_unbekannt", ersatz=COMMITS_ERSATZ)
    if vorher == ziel or integration._git(repo, "merge-base", "--is-ancestor", vorher, ziel).returncode == 0:
        return ziel
    eigen = integration._git(repo, "symbolic-ref", "-q", "HEAD").stdout.strip()
    refs = integration._git(repo, "for-each-ref", "--contains", vorher, "--format=%(refname)", "refs/heads", "refs/tags")
    if refs.returncode == 0 and any(r.strip() and r.strip() != eigen for r in refs.stdout.splitlines()):
        return ziel
    raise kern.Verweigert("vorgang_mit_commits", produkt=produkt, vorgang=name, ursache="commits_im_vorgang", kopf=vorher, ziel=ziel, ersatz=COMMITS_ERSATZ)


def _nach_fehlschlag(repo, gitdir, gewirkt):
    """S-723 (Nachbesserung, zweite Prüfung, Befund 4): Nach dem Git-Befehl ist der Befehl selbst, der Nachweis oder die Transaktion gescheitert. Das Auschecken
    nimmt der Schritt zurück (HEAD wieder losgelöst auf `kopf_vorher`; der Arbeitsbaum war sauber, der Zweig stand genau dort). Ein Abbruch lässt sich nicht
    zurücknehmen; dann hält die Kettenzeile REFUSED mit den Feldern aus k12 fest, was im Produkt geschah. Weitere Fehler hier gehen nur nach stderr, die
    ursprüngliche Weigerung geht unverändert weiter."""
    try:
        zurueck = False
        if gewirkt["anlass"] == KEIN_HAUPTZWEIG and integration.hauptzweig(gewirkt["produkt"]) is not None:
            zurueck = integration._git(repo, "-c", "core.fsmonitor=false", "switch", "--quiet", "--detach", gewirkt["kopf_vorher"]).returncode == 0
        offen = _vorgang(gitdir)
        with kern.transaktion() as db:
            kern.nachweis("werkzeugschritt.git_richten", {**gewirkt, "kopf_nachher": _kopf(repo), "vorgang_danach": offen[0] if offen else "",
                                                          "zurueckgenommen": zurueck}, "REFUSED", db=db)
    except Exception:
        traceback.print_exc(file=sys.stderr)


def _verweigert_verlust(produkt, vorgang, ursache):
    return kern.Verweigert("vorgang_mit_aenderungen", produkt=produkt, vorgang=vorgang, ursache=ursache, ersatz=VERLUST_ERSATZ)


def _verlustfrei(repo, produkt, vorgang):
    """S-723 (Nachbesserung, Befund 1; E1: „keiner der beiden Eingriffe verliert Daten“): Ein Abbruch setzt Index und Arbeitsbaum zurück (`merge --abort`
    wie `reset --merge`). Er geht nur, wenn dabei nichts verloren geht, was nicht git selbst geschrieben hat:
    - Index und Arbeitsbaum ohne jede Änderung und ohne unversionierte Datei: nichts zu verlieren.
    - Sonst nur mit dem Baum, den git beim Konflikt als Ergebnis der automatischen Zusammenführung festhält (AUTO_MERGE), und nur wenn der Index genau ihn
      trägt (jeder Pfad ohne Konflikt mit demselben Objekt, jeder Pfad mit Konflikt noch unaufgelöst), der Arbeitsbaum ihm gleicht und keine unversionierte
      Datei daliegt. Eine schon vorgemerkte Auflösung (`git add`), eine Änderung im Arbeitsbaum, eine Datei, die vor dem Vorgang geändert war, oder ein
      fehlendes AUTO_MERGE verweigern `vorgang_mit_aenderungen` (mit `ursache`): Dann richtet Gruender das Produkt selbst. Liest nur."""
    status = integration._git(repo, *integration.STATUS)
    if status.returncode != 0:
        raise _verweigert_verlust(produkt, vorgang, "git")
    teile, eintraege, i = status.stdout.split("\0"), [], 0
    while i < len(teile):
        if teile[i]:
            eintraege.append(teile[i])
            if teile[i][:1] in ("R", "C"):  # Umbenennung oder Kopie: danach steht der alte Pfad
                i += 1
        i += 1
    if not eintraege:
        return
    if any(e.startswith("?? ") for e in eintraege):
        raise _verweigert_verlust(produkt, vorgang, "unversioniert")
    baum = integration._git(repo, "rev-parse", "--verify", "-q", f"{AUTO_MERGE}^{{tree}}")
    if baum.returncode != 0 or not baum.stdout.strip():
        raise _verweigert_verlust(produkt, vorgang, "ohne_auto_merge")
    baum = baum.stdout.strip()
    index = integration._git(repo, "ls-files", "-s", "-z")
    soll = integration._git(repo, "ls-tree", "-r", "-z", "--full-tree", baum)
    if index.returncode != 0 or soll.returncode != 0:
        raise _verweigert_verlust(produkt, vorgang, "git")
    aufgeloest, konflikt = {}, set()
    for zeile in (z for z in index.stdout.split("\0") if z):
        kopf, _, pfad = zeile.partition("\t")
        modus, objekt, stufe = (kopf.split(" ") + ["", "", ""])[:3]
        if stufe == "0":
            aufgeloest[pfad] = (modus, objekt)
        else:
            konflikt.add(pfad)
    im_baum = {}
    for zeile in (z for z in soll.stdout.split("\0") if z):
        kopf, _, pfad = zeile.partition("\t")
        teil = kopf.split(" ")
        im_baum[pfad] = (teil[0], teil[2] if len(teil) > 2 else "")
    if (any(p not in im_baum for p in konflikt) or any(im_baum.get(p) != wert for p, wert in aufgeloest.items())
            or any(p not in aufgeloest and p not in konflikt for p in im_baum)):
        raise _verweigert_verlust(produkt, vorgang, "index")
    arbeitsbaum = integration._git(repo, "-c", "core.fsmonitor=false", "diff", "--quiet", "--no-ext-diff", "--no-textconv", "--ignore-submodules=all",
                                   baum, "--")
    if arbeitsbaum.returncode != 0:
        raise _verweigert_verlust(produkt, vorgang, "arbeitsbaum")


def _zweig_pruefen(zweig):
    if not isinstance(zweig, str) or not zweig.strip():
        raise kern.Verweigert("pflichtfeld_leer:zweig", ersatz="Bei kein_hauptzweig nennt der Architekt den lokalen Zweig: --zweig <name>.")
    if (len(zweig) > ZWEIG_MAX or zweig.startswith(("-", "/")) or zweig.endswith((".lock", "/", ".")) or ".." in zweig or "//" in zweig or "@{" in zweig
            or any(z in zweig for z in " ~^:?*[\\") or any(ord(z) < 32 or ord(z) == 127 for z in zweig)):
        raise kern.Verweigert("zweig_ungueltig")


@kern.antwortet
@integration.meldet
def git_richten(produkt, anlass="", zweig=""):
    """(a), 3.9, E1: den Git-Zustand von produkte/<produkt> richten, nur bei einem der zwei Anlässe und ohne Datenverlust. Weigert nur_architekt (ohne
    Werkzeugschritt), werkzeugschritt_aus, die Gründe von `_schritt` und des Dauerauftrags, produkt_ungueltig, produkt_unbekannt, anlass_unbekannt,
    pflichtfeld_leer:zweig, zweig_ungueltig, zweig_nur_bei_kein_hauptzweig, objekte_unecht, objekte_zeitlimit, objekte_ungeprueft, kein_anlass,
    vorgang_unbekannt, vorgang_mit_commits (Befund 3, zweite Prüfung), vorgang_mit_aenderungen (Befund 1), vorgang_offen (bei kein_hauptzweig), kein_commit,
    zweig_unbekannt, zweig_enthaelt_head_nicht, zweig_nicht_auf_head (Befund 2), produkt_nicht_sauber, richten_fehlgeschlagen. Befund 4 (zweite Prüfung): Der
    Nachweis steht als Letztes in der Transaktion des Eingriffs (`kern.nachweis` hängt sofort an die Kette, darum nicht davor). Scheitert danach der Befehl
    oder der Nachweis, nimmt der Schritt das Auschecken zurück; einen Abbruch kann er nicht zurücknehmen und hält ihn als Kettenzeile REFUSED mit den Feldern
    aus k12 fest (`_nach_fehlschlag`). Befund 1 (dritte Prüfung): Vor dem Abbruch steht die Absicht (`ABSICHT`) mit denselben Feldern in der Kette; ohne sie
    läuft kein Abbruch, und scheitern danach beide Zeilen, bleibt sie."""
    auftrag, kennung, schritt = _im_schritt(GIT_RICHTEN, "werkzeugschritt.git_richten")
    if not isinstance(produkt, str) or not prueflauf.NAME.fullmatch(produkt):
        raise kern.Verweigert("produkt_ungueltig")
    repo = integration._repo(produkt)
    gitdir = repo / ".git"
    if gitdir.is_symlink() or not gitdir.is_dir():
        raise kern.Verweigert("produkt_unbekannt", produkt=produkt)
    if anlass not in ANLAESSE:
        raise kern.Verweigert("anlass_unbekannt", erlaubt=list(ANLAESSE))
    if anlass == KEIN_HAUPTZWEIG:
        _zweig_pruefen(zweig)
    elif zweig:
        raise kern.Verweigert("zweig_nur_bei_kein_hauptzweig")
    befunde = integration.objekte_vorab([produkt], von=ARCHITEKT)  # S-672: fsck vor der Transaktion
    gewirkt = {}  # Befund 4 (zweite Prüfung): gesetzt, sobald der Git-Befehl laufen darf; scheitert die Transaktion danach, `_nach_fehlschlag`
    try:
        with kern.transaktion() as db:
            kennung, schritt = _unter_sperre(db, auftrag, GIT_RICHTEN)  # unter der Sperre noch einmal (Befund 3: auch Schritt und Dauerauftrag)
            integration.objekte_verlangen(produkt, befunde)
            vorher = _kopf(repo)
            offen = _vorgang(gitdir)
            if anlass == VORGANG_OFFEN:
                if offen is None:
                    raise kern.Verweigert("kein_anlass", anlass=anlass)
                name, befehl = offen
                if befehl is None:
                    raise kern.Verweigert("vorgang_unbekannt", vorgang=name, ersatz="Diesen Vorgang bricht der Werkzeugschritt nicht ab; Gruender prüft das Produkt.")
                ziel = _ohne_commitverlust(repo, gitdir, produkt, name, vorher)  # Befund 3 (zweite Prüfung): kein im Vorgang entstandener Commit geht verloren
                _verlustfrei(repo, produkt, name)  # Befund 1: nie eine Auflösung oder Änderung im Index oder Arbeitsbaum verwerfen
                daten, schritt_text = {"vorgang": name, "befehl": " ".join(befehl)}, " ".join(befehl)
            else:
                if integration.hauptzweig(produkt):
                    raise kern.Verweigert("kein_anlass", anlass=anlass, zweig=integration.hauptzweig(produkt))
                if offen is not None:
                    raise kern.Verweigert("vorgang_offen", vorgang=offen[0], ersatz=f"Erst den Vorgang abbrechen: ./firma produkt richten {produkt} --anlass vorgang_offen …")
                if not vorher:
                    raise kern.Verweigert("kein_commit", produkt=produkt)
                spitze = integration._git(repo, "rev-parse", "--verify", "-q", f"refs/heads/{zweig}^{{commit}}")
                if spitze.returncode != 0:
                    raise kern.Verweigert("zweig_unbekannt", zweig=zweig)
                if integration._git(repo, "merge-base", "--is-ancestor", vorher, f"refs/heads/{zweig}").returncode != 0:
                    raise kern.Verweigert("zweig_enthaelt_head_nicht", zweig=zweig)
                if spitze.stdout.strip() != vorher:  # Befund 2: den Hauptzweig bewegt nur die Abnahme, nie das Auschecken eines weiteren Zweigs
                    raise kern.Verweigert("zweig_nicht_auf_head", zweig=zweig, ersatz=ZWEIG_ERSATZ)
                sauber = integration._git(repo, *integration.STATUS)
                if sauber.returncode != 0 or sauber.stdout.strip("\0"):
                    raise kern.Verweigert("produkt_nicht_sauber", produkt=produkt)
                befehl, ziel = ("-c", "core.fsmonitor=false", "switch", "--quiet", "--no-guess", zweig), vorher
                daten, schritt_text = {"zweig": zweig}, "switch"
            eintrag = {"produkt": produkt, "anlass": anlass, **daten, "kopf_vorher": vorher, "kopf_nachher": ziel, **_bindung(auftrag, kennung, schritt)}
            if anlass == VORGANG_OFFEN:
                # Nachbesserung (dritte Prüfung, Befund 1): Den Abbruch kann der Schritt nicht zurücknehmen. Darum steht vor dem Git-Befehl die Absicht mit den
                # Feldern aus k12 in der Kette; lässt sie sich nicht schreiben (etwa volle Platte), läuft der Befehl nicht. Scheitern danach der Nachweis und
                # die Zeile REFUSED aus `_nach_fehlschlag`, bleibt diese Zeile.
                kern.nachweis(ABSICHT, eintrag, db=db)
            gewirkt.update(eintrag)  # Befund 4 (zweite Prüfung): ab hier kann der Befehl im Produkt gewirkt haben
            lauf = integration._git(repo, *befehl)
            if anlass == VORGANG_OFFEN:
                gerichtet = _vorgang(gitdir) is None and _kopf(repo) == ziel
            else:
                gerichtet = integration.hauptzweig(produkt) == zweig and _kopf(repo) == vorher
            if lauf.returncode != 0 or not gerichtet:
                raise kern.Verweigert("richten_fehlgeschlagen", produkt=produkt, schritt=schritt_text)
            # Als Letztes in der Transaktion (`kern.nachweis` hängt sofort an die Kette). Scheitert er, nimmt `_nach_fehlschlag` das Auschecken zurück bzw. hält
            # den nicht umkehrbaren Abbruch REFUSED fest.
            kern.nachweis("werkzeugschritt.git_richten", eintrag, db=db)
            gewirkt.clear()
    except BaseException:
        if gewirkt:
            _nach_fehlschlag(repo, gitdir, gewirkt)
        raise
    return {"produkt": produkt, "anlass": anlass, **daten, "kopf_vorher": vorher, "kopf_nachher": ziel, "werkzeugschritt": schritt["id"], "schalter": kennung}


# --- (b) Story integrieren und (c) Übernahme-Paket ------------------------------

@kern.antwortet
def integrieren(story):
    """(b), 6.5: wie `integration.integrieren_mensch`, im Werkzeugschritt des Architekten. Weigert nur_architekt, werkzeugschritt_aus, die Gründe von
    `_schritt` und des Dauerauftrags, dann jeden Grund von `integrieren_mensch`. Befund 3 (Nachbesserung): Schalter, Werkzeugschritt und Dauerauftrag gelten
    noch einmal unter der Sperre der Transaktion, in der vorgespult wird (`_unter_sperre`), und der Nachweis steht in derselben Transaktion; scheitert er,
    geht der Hauptzweig zurück."""
    auftrag, _, _ = _im_schritt(INTEGRIEREN, "werkzeugschritt.integrieren")
    gebunden = {}

    def vorab(db):
        gebunden["kennung"], gebunden["schritt"] = _unter_sperre(db, auftrag, INTEGRIEREN)

    def danach(db, daten):
        kern.nachweis("werkzeugschritt.integrieren", {"story": story, "vorgespult": [e["produkt"] for e in daten["vorgespult"]],
                                                      "schon_drin": daten["schon_drin"], **_bindung(auftrag, gebunden["kennung"], gebunden["schritt"])}, db=db)

    daten = integration.integrieren_mensch.__wrapped__("gruender", story, vorab=vorab, danach=danach)
    return {**daten, "werkzeugschritt": gebunden["schritt"]["id"], "schalter": gebunden["kennung"]}


@kern.antwortet
def uebernahme(ziel):
    """(c), 6.6: wie `integration.uebernahme_mensch`, im Werkzeugschritt des Architekten; PR und Merge bleiben beim Gründer. Weigert nur_architekt,
    werkzeugschritt_aus, die Gründe von `_schritt` und des Dauerauftrags, dann jeden Grund von `uebernahme_mensch`. Befund 3 (Nachbesserung): das Paket
    entsteht unter der Sperre einer Transaktion, die vorher Schalter, Werkzeugschritt und Dauerauftrag noch einmal prüft (`_unter_sperre`) und beide
    Nachweise trägt; scheitert einer, fällt das Paket weg."""
    auftrag, _, _ = _im_schritt(UEBERNAHME, "werkzeugschritt.uebernahme")
    gebunden = {}

    def vorab(db):
        gebunden["kennung"], gebunden["schritt"] = _unter_sperre(db, auftrag, UEBERNAHME)

    def danach(db, daten):
        kern.nachweis("werkzeugschritt.uebernahme", {"uebernahme_ziel": ziel, "ordner": daten["ordner"], "produkte": daten["produkte"],
                                                     **_bindung(auftrag, gebunden["kennung"], gebunden["schritt"])}, db=db)

    daten = integration.uebernahme_mensch.__wrapped__("gruender", ziel, vorab=vorab, danach=danach)
    return {**daten, "werkzeugschritt": gebunden["schritt"]["id"], "schalter": gebunden["kennung"]}


# --- S-724 (a) Produkt und Regeln anlegen ----------------------------------------

def _angelegt_im_schritt(produkt, schritt_id):
    """Hat der Architekt `produkt` in genau diesem Werkzeugschritt angelegt (Kettenzeile `werkzeugschritt.produkt_anlegen`)? Liest nur."""
    return any(e.get("art") == "werkzeugschritt.produkt_anlegen" and e.get("ergebnis") == "DECIDED" and isinstance(e.get("daten"), dict)
               and e["daten"].get("produkt") == produkt and e["daten"].get("werkzeugschritt") == schritt_id for e in kern.nachweise_lesen())


@kern.antwortet
def produkt_anlegen(produkt, aus_geruest=False):
    """(a), Z. 425: wie `integration.produkt_anlegen_mensch`, im Werkzeugschritt des Architekten. Weigert nur_architekt, werkzeugschritt_aus, die Gründe von
    `_schritt` und des Dauerauftrags, aus_geruest_im_werkzeugschritt, dann jeden Grund von `produkt_anlegen_mensch` (etwa produkt_im_modell, produkt_vorhanden).
    Nachbesserung, Befund 2: Schalter, Werkzeugschritt und Dauerauftrag noch einmal unter der Sperre der Transaktion, in der das Produkt entsteht
    (`_unter_sperre`), und der Nachweis in derselben Transaktion; scheitert er, fällt das Produkt weg (wie `integrieren`)."""
    auftrag, _, _ = _im_schritt(PRODUKT_ANLEGEN, "werkzeugschritt.produkt_anlegen")
    if aus_geruest:
        raise kern.Verweigert("aus_geruest_im_werkzeugschritt", ersatz="Eine Kopie des Gerüsts legt Gruender im eigenen Terminal an: "
                                                                       "./firma produkt anlegen <name> --aus-geruest --mensch gruender.")
    gebunden = {}

    def vorab(db):
        gebunden["kennung"], gebunden["schritt"] = _unter_sperre(db, auftrag, PRODUKT_ANLEGEN)

    def danach(db, daten):
        kern.nachweis("werkzeugschritt.produkt_anlegen", {"produkt": daten["produkt"], "commit": daten["commit"],
                                                          **_bindung(auftrag, gebunden["kennung"], gebunden["schritt"])}, db=db)

    daten = integration.produkt_anlegen_mensch.__wrapped__("gruender", produkt, vorab=vorab, danach=danach)
    return {**daten, "werkzeugschritt": gebunden["schritt"]["id"], "schalter": gebunden["kennung"]}


@kern.antwortet
def produkt_regeln(produkt, pruefungen=None, fachreviews=None):
    """(a), Z. 425, Lesart eng: Regeln nur für ein Produkt, das der Architekt in diesem Werkzeugschritt angelegt hat, nur solange sein Register leer ist, und nie
    leeren. Weigert nur_architekt, werkzeugschritt_aus, die Gründe von `_schritt` und des Dauerauftrags, leeren_im_werkzeugschritt,
    produkt_nicht_im_werkzeugschritt, register_vorhanden, dann jeden Grund von `integration.produkt_regeln_mensch`. Befund 2: wie `produkt_anlegen`."""
    auftrag, _, schritt = _im_schritt(PRODUKT_ANLEGEN, "werkzeugschritt.produkt_regeln")
    if pruefungen == [] or fachreviews == []:  # `--keine-pruefung`, `--kein-fachreview`
        raise kern.Verweigert("leeren_im_werkzeugschritt", ersatz="Regeln leeren nur Gruender im eigenen Terminal: ./firma produkt regeln <name> … --mensch gruender.")
    if not isinstance(produkt, str) or not _angelegt_im_schritt(produkt, schritt["id"]):
        raise kern.Verweigert("produkt_nicht_im_werkzeugschritt", produkt=str(produkt)[:64], werkzeugschritt=schritt["id"],
                              ersatz="Im Werkzeugschritt setzt der Architekt Regeln nur für ein Produkt, das er in diesem Schritt angelegt hat.")
    eintrag = integration.register(produkt)
    if eintrag is None or eintrag.get("pruefungen") or eintrag.get("fachreviews"):
        raise kern.Verweigert("register_vorhanden", produkt=produkt, ersatz="Ein gesetztes Register ändert Gruender im eigenen Terminal.")
    gebunden = {}

    def vorab(db):
        gebunden["kennung"], gebunden["schritt"] = _unter_sperre(db, auftrag, PRODUKT_ANLEGEN)

    def danach(db, daten):
        kern.nachweis("werkzeugschritt.produkt_regeln", {"produkt": produkt, "nachher": daten["nachher"],
                                                         **_bindung(auftrag, gebunden["kennung"], gebunden["schritt"])}, db=db)

    daten = integration.produkt_regeln_mensch.__wrapped__("gruender", produkt, pruefungen, fachreviews, vorab=vorab, danach=danach)
    return {**daten, "werkzeugschritt": gebunden["schritt"]["id"], "schalter": gebunden["kennung"]}


# --- S-724 (b) Team und Agent anlegen ----------------------------------------------

def _erbauer_architekt(m):
    """S-724, Befund 1: Im Werkzeugschritt baut der Architekt, nicht Gruender. Seine Zeile im Modell geht als Erbauer `wer` an hr, damit dieselben Grenzen gelten wie
    auf seinem Werkzeug `hr.team_anlegen` bzw. `hr.agent_anlegen`: Topf weiterentwicklung (`budget`), höchstens TEAMS_LAUFZEIT_MAX Teams aus dem Laufbetrieb
    je Einheit (`teams_grenze`), Plattformen und Rechte des Erbauers, `_auftrag_des_architekten` und `_produkte_aus_geruest_pruefen`."""
    daten = m["agents"].get(ARCHITEKT)
    if not isinstance(daten, dict) or daten.get("status") == "archiviert":
        raise kern.Verweigert("nur_architekt", ersatz=NUR_ARCHITEKT_ERSATZ)
    return {**daten, "id": ARCHITEKT}


@kern.antwortet
def team_anlegen(id, einheit, zweck, mandat_text, besetzung, am_faehigkeiten=None, produkte=None):
    """(b), Z. 426: wie `hr.team_anlegen` des Architekten, im Werkzeugschritt; T-PO und T-AM aus den Blueprints, keine freien Rechte. Befund 1: mit den
    Grenzen des Erbauers (`_erbauer_architekt`), nicht auf dem Weg des Menschen ohne Topf und Grenze. Weigert nur_architekt, werkzeugschritt_aus, die Gründe
    von `_schritt` und des Dauerauftrags, dann jeden Grund von `hr._team_gruenden` mit Erbauer (etwa budget, teams_grenze, mehr_plattformen_als_erbauer).
    Nachbesserung, Befund 1 (zweite Prüfung): Zum Team gehören immer die zwei Agenten T-PO (<id>-po) und T-AM (<id>-teamcoach) aus den Blueprints team-po
    und team-teamcoach; der Schalter team_anlegen legt sie an, auch wenn agent_anlegen aus ist (Teil (b) Team, Lesart). Umsetzer stellt nur
    `agent_anlegen` ein. Die Kettenzeile nennt die beiden unter `agenten`. Befund 2: Prüfung unter der Sperre und Nachweis in der Transaktion von hr."""
    import hr  # spät: hr braucht controlling
    auftrag, _, _ = _im_schritt(TEAM_ANLEGEN, "werkzeugschritt.team_anlegen")
    akteur = kern.mensch_pruefen("gruender")
    m = kern.modell()
    gebunden = {}

    def vorab(db):
        gebunden["kennung"], gebunden["schritt"] = _unter_sperre(db, auftrag, TEAM_ANLEGEN)

    def danach(db, daten):
        kern.nachweis("werkzeugschritt.team_anlegen", {"team": daten["id"], "einheit": einheit, "agenten": [daten["po"], daten["am"]],
                                                       **_bindung(auftrag, gebunden["kennung"], gebunden["schritt"])}, db=db)

    daten = hr._team_gruenden(m, akteur, _erbauer_architekt(m), id, einheit, zweck, mandat_text, besetzung, am_faehigkeiten, produkte, vorab=vorab,
                              danach=danach)
    return {**daten, "werkzeugschritt": gebunden["schritt"]["id"], "schalter": gebunden["kennung"]}


@kern.antwortet
def agent_anlegen(id, team, rolle, zweck, mandat_text, faehigkeiten=None, werkzeuge="", modell="claude-sonnet-5-6", erfahrung_jahre=0):
    """(b), Z. 426, E1 (Variante A): wie `hr.agent_anlegen_mensch` in der Form der Angaben, nur mit Profilen aus `hr.ANLEGBARE_PROFILE` (profile.py ohne
    Änderung), ohne freie Rechte, hinter dem eigenen Schalter `agent_anlegen`. Befund 1: mit den Grenzen des Erbauers wie `hr.agent_anlegen` des Architekten
    (`_erbauer_architekt`). Weigert nur_architekt, werkzeugschritt_aus, die Gründe von `_schritt` und des Dauerauftrags, dann jeden Grund von
    `hr._einstellen` mit Erbauer (etwa profil_nicht_anlegbar, budget, mehr_plattformen_als_erbauer). Befund 2: wie `team_anlegen`."""
    import hr
    auftrag, _, _ = _im_schritt(AGENT_ANLEGEN, "werkzeugschritt.agent_anlegen")
    akteur = kern.mensch_pruefen("gruender")
    m = kern.modell()
    gebunden = {}

    def vorab(db):
        gebunden["kennung"], gebunden["schritt"] = _unter_sperre(db, auftrag, AGENT_ANLEGEN)

    def danach(db, daten):
        kern.nachweis("werkzeugschritt.agent_anlegen", {"agent": daten["id"], "team": team, **_bindung(auftrag, gebunden["kennung"], gebunden["schritt"])},
                      db=db)

    daten = hr._einstellen_in_team(m, akteur, _erbauer_architekt(m), id, team, rolle, zweck, mandat_text, faehigkeiten, werkzeuge, modell, erfahrung_jahre,
                                   vorab=vorab, danach=danach)
    return {**daten, "werkzeugschritt": gebunden["schritt"]["id"], "schalter": gebunden["kennung"]}


# --- S-724 (c) Prüfumgebung bauen und (d) Kriterium-Ergebnis eintragen -------------

@kern.antwortet
def pruefumgebung_bauen(quelle="", python=""):
    """(c), Z. 427, 6.9 Teil 1: wie `pruefumgebung.bauen_mensch`, im Werkzeugschritt des Architekten. Weigert nur_architekt, werkzeugschritt_aus, die Gründe
    von `_schritt` und des Dauerauftrags, dann jeden Grund von `bauen_mensch`. Befund 2: Prüfung unter der Sperre vor dem Tausch der Umgebung, Nachweis in
    derselben Transaktion; scheitert er, bleibt die alte Umgebung."""
    import pruefumgebung
    auftrag, _, _ = _im_schritt(PRUEFUMGEBUNG_BAUEN, "werkzeugschritt.pruefumgebung_bauen")
    gebunden = {}

    def vorab(db):
        gebunden["kennung"], gebunden["schritt"] = _unter_sperre(db, auftrag, PRUEFUMGEBUNG_BAUEN)

    def danach(db, daten):
        kern.nachweis("werkzeugschritt.pruefumgebung_bauen", {"umgebung": daten["umgebung"], "sperre": daten["sperre"],
                                                              **_bindung(auftrag, gebunden["kennung"], gebunden["schritt"])}, db=db)

    daten = pruefumgebung.bauen_mensch.__wrapped__("gruender", quelle, python, vorab=vorab, danach=danach)
    return {**daten, "werkzeugschritt": gebunden["schritt"]["id"], "schalter": gebunden["kennung"]}


@kern.antwortet
def kriterium_ergebnis(eintrag, schluessel, status, beleg, wert="", notiz=""):
    """(d), Z. 428, 3.4: derselbe einzige Schreibweg `backlog.kriterium_ergebnis_mensch`, im Werkzeugschritt des Architekten; es gelten unverändert die
    Weigerungen aus S-445 und S-721. Weigert nur_architekt, werkzeugschritt_aus, die Gründe von `_schritt` und des Dauerauftrags, dann jeden Grund von
    `kriterium_ergebnis_mensch`. Befund 2: Prüfung unter der Sperre und Nachweis in der Transaktion, in der die Zeile entsteht."""
    import backlog  # spät: backlog ist groß und braucht aussen
    auftrag, _, _ = _im_schritt(KRITERIUM_ERGEBNIS, "werkzeugschritt.kriterium_ergebnis")
    gebunden = {}

    def vorab(db):
        gebunden["kennung"], gebunden["schritt"] = _unter_sperre(db, auftrag, KRITERIUM_ERGEBNIS)

    def danach(db, daten):
        kern.nachweis("werkzeugschritt.kriterium_ergebnis", {"eintrag": eintrag, "schluessel": schluessel, "status": status,
                                                             **_bindung(auftrag, gebunden["kennung"], gebunden["schritt"])}, db=db)

    daten = backlog.kriterium_ergebnis_mensch.__wrapped__("gruender", eintrag, schluessel, status, beleg, wert, notiz, vorab=vorab, danach=danach)
    return {**daten, "werkzeugschritt": gebunden["schritt"]["id"], "schalter": gebunden["kennung"]}


# --- Schalter des Gründers -----------------------------------------------------

def _schalten(mensch, befugnis, grund, stand, art):
    """Nur der Gründer im eigenen Terminal (`nur_gruender_terminal` vor jeder anderen Prüfung), mit Grund; der Grund steht nur in der Tabelle, die Kette
    trägt sha256. Weigert `schalter_unbekannt`, `pflichtfeld_leer:grund`, `text_zu_lang:grund`."""
    handlung_weg.nur_gruender_terminal(mensch, art)
    akteur = kern.mensch_pruefen(mensch)
    if befugnis not in ALLE_BEFUGNISSE:
        raise kern.Verweigert("schalter_unbekannt", erlaubt=list(ALLE_BEFUGNISSE))
    if not isinstance(grund, str) or not grund.strip():
        raise kern.Verweigert("pflichtfeld_leer:grund")
    if len(grund) > GRUND_MAX:
        raise kern.Verweigert("text_zu_lang:grund", hoechstens=GRUND_MAX)
    with kern.transaktion() as db:
        kennung = kern.neue_id(db, SCHALTER_PRAEFIX)
        db.execute("INSERT INTO werkzeugschritt_schalter (id, befugnis, stand, grund, mensch, ts) VALUES (?, ?, ?, ?, ?, ?)",
                   (kennung, befugnis, stand, grund, mensch, kern.jetzt_iso()))
        kern.nachweis(art, {"id": kennung, "befugnis": befugnis, "stand": stand, "grund_sha256": _sha256(grund)}, akteur=akteur, db=db)
    return {"id": kennung, "befugnis": befugnis, "stand": stand}


@kern.antwortet
def einschalten_mensch(mensch, befugnis, grund):
    """`./firma werkzeugschritt schalten <Befugnis> an --grund … --mensch gruender`, nur der Gründer im eigenen Terminal."""
    return _schalten(mensch, befugnis, grund, AN, "werkzeugschritt.einschalten")


@kern.antwortet
def ausschalten_mensch(mensch, befugnis, grund):
    """`./firma werkzeugschritt schalten <Befugnis> aus --grund … --mensch gruender`, auf demselben Weg: der Widerruf jeder Befugnis."""
    return _schalten(mensch, befugnis, grund, AUS, "werkzeugschritt.ausschalten")
