"""Messläufe (Eintrag 054, Teil A): Ein T-UT mit Claim oder der T-PO des Teams lässt die Testsuiten aus `vor_zustimmung` auf dem HEAD des Arbeitsbaums
seiner Story messen, in der echten Sandbox des Prüflaufs (`prueflauf.commit_pruefen`), ohne Zustimmung und ohne Gruender. Suitenläufe laufen gleichzeitig nach
Slots (Entscheidung 089, angeglichen an 054 Teil A und 052 Teil D): höchstens so viele wie `slots()`, Zustimmungs- und Messläufe teilen sich die Slots,
Zustimmungsläufe zuerst (Schritt `messlauf`). Jede Anforderung hat höchstens einen aktiven Lauf (`angefordert` oder `laeuft`; `_schon`, `_offen`).
S-743: Auf einem entfernten Rechner läuft er unter einer Pacht mit Frist und Herzschlag (`pacht_vergeben`); endet er dort ohne Ergebnis (etwa
`messrechner_weg`), läuft die Anforderung als neuer Lauf auf Main, dem eigenen Rechner (`_neu_auf_main`, Eintrag 121).
Das gilt auch mit Vergleichsläufen (S-741, S-770), je Produkt, Prüfung und Commit, gleich welche Story und Auswahl: Ein Vergleichslauf wird bei jedem offenen
Lauf dort verweigert, und ein normaler Lauf löst offene Vergleichsläufe dort ab (`_aktive`). Main und Container eines Paars laufen nacheinander.
Was als Sandbox zählt, legt Entscheidung 088 fest: Container mit Digest, --network none, Dateisystem nur lesbar; jeder Lauf ohne diese Eigenschaften wird abgewiesen.
U13a (Umzug WSL, Gruender 10.12., Frage 1): `org-mac-rest` läuft nur unter macos; sonst endet er als `fehler`/`mac_rest_nur_auf_dem_mac`, ohne Ergebnis, und ein
gekoppelter Container-Lauf bleibt ausstehend. U13ba (Gruender 10.12. nachmittags): Einen Mac-Prüfort gibt es nicht; unter linux und wsl entfällt die Kopplung an den Mac-Rest (`mac_rest_gekoppelt`, Eintrag 098).
U13bb (F3, Eintrag 115): Unter linux und wsl koppelt ein grüner Container- oder Fernlauf stattdessen an org-linux und org-linux-voll am selben Commit
(`kopplung`, die eine Weiche). F1: Die Pflicht-Suiten laufen dort nach der Linux-Einstufung (`prueflauf._einstufung`).
O170 (OPL-170, Gruender 16.12.: MR1 und MR2 laufen wie Main unter WSL/Ubuntu; keine Lockerung, nur der Ort ändert sich): Die Plattform misst org-linux und
org-linux-voll nativ in der Firma (lokal über `prueflauf.commit_pruefen`, im Prüflauf in der bwrap-Hülle wie jede Suite), nie im Container und nie über die
Fernvergabe; fehlen sie zu einem grünen Container- oder Fernlauf, fordert sie sie am selben Commit selbst an (`_partner_sichern`).

Was ein Messlauf nicht ist, durchgesetzt im Code: für den Zustimmungslauf zählt er nur als Übernahme nach S-702 (e) (grün, ohne Auswahl, identischer Commit,
dieselbe Prüfungsdefinition; `zustimmung._messlauf_uebernehmbar`), kein
Tor (Prüflauf, `team_pruefung`, `abnehmen`, Pflichtprüfung und `kriterium_setzen` kennen ihn nicht), kein Beleg im Sinne der Plattform. Den gemessenen Inhalt
bestimmt der T-UT (seit 0.15.0 über `commit_erstellen` und `einarbeiten_anfordern`, `werkstatt.py`); der Messlauf belegt also nicht, dass die Story den Stand gebaut hat.

Dieses Modul importiert `kern`, `bus` und `prueflauf`, nicht `backlog` und beim Laden nicht `zustimmung` (`backlog` importiert `messlauf`, `zustimmung`
importiert `backlog`; nur `messplan` holt den YAML-Leser spät). Zähl- und Zeitgrenzen gibt es nicht mehr (S-O4.1).

Patch 0.16.3, Teil 2 (OPL-53, Richtung Gruender 2026-11-16: „der messlauf muss entsprechend so bedient werden können, dass nur Teiltest ausgeführt werden“):
Teilmessung. `messlauf_anfordern` nimmt eine `auswahl` aus Testdateien oder Testknoten, für Suiten mit `python3 -m pytest` und seit S-431 (G-64, T-100)
auch mit `python3 -m unittest discover`; die Plattform prüft sie deterministisch (`prueflauf.auswahl_pruefen`, `prueflauf.auswahl_dateien_pruefen`) und
misst in derselben Sandbox `python3 -m pytest <auswahl> -q -rA`, bei unittest die Namen der Auswahl.
Je Commit, Prüfung und Auswahl ein Ergebnis; eine Teilmessung zählt als ein Lauf je Prüfung gegen dieselben Grenzen.

S-707, Nachmessen nach Wirkung: Pflicht-Suiten, deren Pfade (`suiten_pfade`) der Diff gegen den letzten ganz grünen Commit derselben Story nicht berührt,
misst die Plattform nicht neu, sondern übernimmt sie mit Verweis (`nachmess_vorlage`, `_uebernehmen`). Im Zweifel misst sie alles.

S-652, gestuft messen (Vorgabe „Messzeit senken“, Inhalt 2): Vor dem fertigen Bericht misst `messlauf_anfordern` ohne `auswahl` nur die Auswahl aus dem
Messplan der Story (`_wunsch`, `messplan_je_produkt`), auch in unittest-Suiten als Teilmessung. Den fertigen Bericht nimmt die Plattform nur an, wenn am
Commit jede Pflicht-Suite voll, selbst gemessen und grün ist (`vollmessung_plan`, `vollmessung_stand`); sie fordert die Vollmessung selbst an, merkt den
Bericht vor (`bericht_vormerken`) und nimmt ihn bei Grün ohne neue Abgabe an (`bericht_nach_vollmessung`). Zustimmungsläufe bleiben voll.

Patch 0.16.5 (OPL-53, Teil 3, Richtung Gruender 2026-11-16: „Wenn neue Tests benötigt werden, sollen die Teams das entsprechend vorschlagen können und die
Plattform prüft das entsprechend und nimmt die neuen Fälle mit auf.“): Vorschlagen heißt, der T-UT schreibt neue Tests im Arbeitsbaum, committet und fordert
einen Messlauf an. Bei pytest sammelt die Plattform danach die neuen Testfälle (`prueflauf.commit_pruefen` mit `neue_faelle`) und legt im Befund ab, ob sie in
der Pflichtsuite gesammelt werden und laufen (`neu`, `neu_aufgenommen`, `neu_befund`). Aufnehmen heißt: Ab dem Merge der Story gehört ein solcher Fall zur
Pflichtsuite und damit zum Prüflauf jeder späteren Story; zu registrieren ist nichts. Ein Befund ist ein Hinweis, kein Tor.
"""
import collections
import contextlib
import fnmatch
import functools
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

import bus
import container_lauf
import detail
import entscheidungspflicht
import fern_lauf
import handlung_weg
import kern
import kernbudget
import mergequeue
import prueflauf
import pruefumgebung
import sicherung
import spur
import weckregeln

# S-O4.1 (OPL-70, OPL-72): Keine Zähl- und Zeitgrenze für Messanforderungen; die Entdopplung je Story, Prüfung und Commit bleibt (`_schon`, `_offen`).
FENSTER = timedelta(hours=24)
LISTE_MAX = 50
OFFEN = ("angefordert", "laeuft")
ZUSTAENDE = ("angefordert", "laeuft", "gruen", "rot", "fehler")  # wie zustimmung.TESTLAUF_ZUSTAENDE
ENDE_STORY = ("abgenommen", "verworfen")  # wie planung.ENDE
CLAIM_STATUS = ("gezogen", "in_arbeit")
# Gründe, die kein Ergebnis über den Commit sind: Danach darf derselbe Commit neu gemessen werden.
ABGELOEST = "abgeloest"  # S-702 (d): ein veralteter, offener Lauf, den eine neue Anforderung ersetzt hat; nie rot, nie eine Messung
# S-535: Fehler der Plattform beim Lesen oder Ablegen der JUnit-XML. Der Lauf endet als `fehler` und wird begrenzt wiederholt.
JUNIT_INFRA = frozenset({"junit_fehlt", "junit_unlesbar", "junit_nicht_abgelegt", "auswertung_fehlt", "auswertung_probe_falsch", "junit_auswertung_abweichend",
                         "auswertung_ungeprueft", "fremdpruefung_ungueltig", "junit_abweichung"})  # S-535: kein Urteil über den Commit; S-929 (h): junit_abweichung
# Notfallpatch 0.19.0-2 (Entscheidung 087, F7 zur Hälfte): Eine Anforderung an einer verworfenen Story schließt `ausfuehren` ohne Sandbox; kein Urteil über den
# Commit, also hier, damit `_schon` sie für andere Stories am selben Commit nicht als Ergebnis zählt. Kein neuer Zustand, keine Nachricht.
STORY_VERWORFEN = "story_verworfen"
# S-748: Gründe eines Fernlaufs, der nicht oder noch nicht zählt
GEGENMESSUNG_OFFEN, STICHPROBE_ABWEICHEND, RECHNER_GESPERRT = "gegenmessung_offen", "stichprobe_abweichend", "rechner_gesperrt"
# U13bc (F2 = (a), Eintrag 116): Die Gegenmessung ohne Docker am Firmenrechner bekam keinen Messrechner ungleich dem Erstmessenden; kein Urteil über den Commit
GEGENMESSUNG_OHNE_RECHNER = "gegenmessung_ohne_rechner"
# U13be (Festlegung 1): Eine Gegenmessung auf einem Messrechner zählt nur als Gegenmessung zu ihrer gezogenen Erstmessung, nie selbst als Ergebnis ihres
# Rechners (den niemand gezogen hat): Die Zeile endet als `fehler`/NUR_GEGENMESSUNG, ihr Ergebnis steht nur im Befund unter GEGEN_BEFUND {ergebnis, grund}
NUR_GEGENMESSUNG, GEGEN_BEFUND = "nur_gegenmessung", "gegenmessung"
# U13be (Festlegung 2): Antwort von `ausfuehren`, wenn die Gegenmessung auf einen Platz wartet (ein schwererer Lauf wartet, alle Plätze belegt); die Zeile
# bleibt angefordert. Nie der Grund einer beendeten Zeile.
GEGENMESSUNG_WARTET = "gegenmessung_wartet"
WARTET_AUF_PLATZ = "wartet_auf_platz"  # S-1709: kein Messrechner frei und Main kann nicht sofort: bleibt angefordert, kein Ergebnis
FERNVERGABE_AUS = "fernvergabe_aus"  # S-782: Rückmeldung nach dem Ausschalten
MAC_REST_NICHT_HIER = "mac_rest_nur_auf_dem_mac"  # U13a (Umzug WSL): der Mac-Rest läuft nur unter macos (Gruender 10.12., Frage 1)
# U13bb (F3, Eintrag 115) bis O170: Grund, mit dem ein Lauf der Partner unter linux und wsl lokal endete. O170: stillgelegt, kein Lauf endet mehr so; der
# Wert bleibt in OHNE_ERGEBNIS, damit Zeilen aus dem Bestand weiter kein Ergebnis über den Commit sind.
LINUX_NICHT_HIER = "nur_auf_der_testinstanz"
OHNE_ERGEBNIS = (frozenset(prueflauf.SUITE_INFRA) | {ABGELOEST, STORY_VERWORFEN, GEGENMESSUNG_OFFEN, STICHPROBE_ABWEICHEND, RECHNER_GESPERRT} | JUNIT_INFRA
                 | {GEGENMESSUNG_OHNE_RECHNER}  # U13bc
                 | {NUR_GEGENMESSUNG}  # U13be: zählt nur als Gegenmessung, nie als Ergebnis ihres Rechners
                 | {FERNVERGABE_AUS, MAC_REST_NICHT_HIER, LINUX_NICHT_HIER}
                 | frozenset(container_lauf.ABGEWIESEN) | frozenset(container_lauf.ABGEWIESEN_RUECKMELDUNG)  # S-740: abgewiesen zählt nie als Ergebnis
                 | frozenset(fern_lauf.OHNE_ERGEBNIS))  # S-754
KENNUNG = re.compile(r"ML-[1-9][0-9]{0,8}")
STORY = re.compile(r"S-[0-9]{1,9}")
MAC_REST = "org-mac-rest"  # S-749: die Prüfung mit den Listentests, ohne die ein Container-Lauf nicht zählt
LINUX_PARTNER = ("org-linux", "org-linux-voll")  # U13bb (F3, Eintrag 115): „org-linux voll grün“ (U14a-F1) statt des weggefallenen Mac-Rests
ZAHLEN = ("tests", "fehlschlaege", "fehler", "uebersprungen")
# Patch 0.16.3, Teil 2: nur bei pytest, nur wenn gezählt. bestanden, xpass und teiltests_bestanden seit der Prüfung zu Teil 2 (Befunde 1 und 2): ein Kriterium
# wie „6 passed“ steht so direkt da; `tests` zählt die Ergebnis-Meldungen von pytest (`prueflauf.pytest_zahlen`).
ZAHLEN_PYTEST = ("bestanden", "xfail", "xpass", "abgewaehlt", "teiltests_bestanden")
AUSWAHL_TEXT_MAX = 3  # so viele Einträge der Auswahl nennen Hinweis und Nachricht, dann „…“
# S-652 (gestuft messen): Feld im Befund eines Laufs, der vor dem fertigen Bericht die ganze Suite misst, obwohl es eine Testkarte gibt, mit dem Grund
# (`modul_ohne_testkarte:<pfad>` oder `messplan_unlesbar:<ursache>`).
VOLL_GRUND = "voll_grund"
# Patch 0.16.5: neue Testfälle; in Liste, Nachweis und Text nur Zahlen und der Hinweis, die Knoten mit `messlauf_id`.
# Nachtrag (blinde Prüfung, M2, M3): `neu_entfernt` (Zahl) und `neu_nachmessung` („gemessen“ oder ein Grund).
ZAHLEN_NEU = ("neu", "neu_aufgenommen", "neu_gruende", "neu_entfernt", "neu_nachmessung", "neu_hinweis",
              "neu_in_umsetzung", "neu_mitgelaufen", "pruefung_aus_commit",  # Z-38 A-k24 Teil 4
              "voll_grund")  # S-652
# Z-38 A-k24 Teil 4 (PL-32 Nr. 4.2): Im Produkt der Organisation gelten für einen Messlauf die benannten Prüfungen des gemessenen Commits. Die Gründe unten sind
# Ausfälle der Plattform, kein Ergebnis über den Commit.
COMMIT_PRUEFUNGEN_DATEI = "model/platforms.yaml"
COMMIT_INFRA = frozenset({"pyyaml_fehlt", "yaml_leser_gescheitert", "commit_git_fehler"})
ZUSTIMMEN_HINWEIS = "Für zustimmen zählt nur ein grüner Lauf ohne Auswahl am identischen Commit mit derselben Prüfungsdefinition."  # S-702 (e)
HINWEIS_UT = ("Der Takt führt je Durchgang einen Lauf aus. Bis dahin weckt er dich an dieser Story nicht; das Ergebnis steht im nächsten Auftrag und in "
              "`messlaeufe`. " + ZUSTIMMEN_HINWEIS)
HINWEIS_PO = "Der Takt führt je Durchgang einen Lauf aus. Du bekommst eine Nachricht, das Ergebnis steht in `messlaeufe`. " + ZUSTIMMEN_HINWEIS
HINWEIS_ALLES_UEBERNOMMEN = ("Nichts neu zu messen: Alle Läufe sind mit Verweis übernommen (`uebernommen_von`), der Takt führt nichts aus und schickt keine "
                             "Nachricht. " + ZUSTIMMEN_HINWEIS)  # S-707


# --- Rechte ------------------------------------------------------------------

def _weigerung(art, daten):
    """Verweigert mit einem Feld `grund` in den Daten (Eintrag 054, 2.9), das als Schlüsselwort mit dem Grund der Weigerung zusammenfiele."""
    fehler = kern.Verweigert(art)
    fehler.daten = dict(daten)
    return fehler


def _eintrag(db, story):
    zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone() if isinstance(story, str) else None
    if zeile is None:
        raise kern.Verweigert("eintrag_unbekannt", id=story)
    return dict(zeile)


def _claim_gueltig(eintrag, kennung):
    return (eintrag["claim_agent"] == kennung and eintrag["status"] in CLAIM_STATUS and bool(eintrag["claim_ablauf"])
            and kern.zeit_lesen(eintrag["claim_ablauf"]) > kern.jetzt())


def wartet(eintrag, kennung, jetzt=None):
    """Prüfung zu 054, Befund 4: Wartet der Takt an dieser Story auf einen Messlauf, statt `kennung` zu wecken? Eine Bedingung für den Übersprung `messlauf`
    in `takt.faellige_arbeit`, die Nachricht am Ende (`_melden`) und den Hinweis in der Antwort von `messlauf_anfordern`: Status gezogen oder in_arbeit, Bericht
    nicht fertig, gültiger Claim von `kennung`. Nur dann erreicht das Ergebnis den Claim-Inhaber über den Hinweis im nächsten Auftrag; sonst bekommt er eine
    Nachricht. `jetzt`: der Zeitpunkt des Durchgangs im Takt, sonst `kern.jetzt()`."""
    return (bool(kennung) and eintrag["claim_agent"] == kennung and eintrag["status"] in CLAIM_STATUS and not eintrag["bericht_fertig"]
            and bool(eintrag["claim_ablauf"]) and kern.zeit_lesen(eintrag["claim_ablauf"]) > (jetzt or kern.jetzt()))


def _recht(eintrag, wer, m):
    """Nach dem Muster von `aussen._anlegerecht`, enger: nur Stories, die nicht am Ende sind. T-PO: Story des eigenen Teams. T-UT: nur die Story, deren
    gültigen Claim er hält. Sonst niemand (T-AM, Prüfzelle, E-PO, Stab, Architekt). Liefert die Rolle: po oder ut."""
    if eintrag["ebene"] != "story":
        raise kern.Verweigert("keine_story", ebene=eintrag["ebene"])
    if eintrag["status"] in ENDE_STORY:
        raise kern.Verweigert("status_falsch", status=eintrag["status"])
    kennung = wer["id"]
    teams = sorted(t for t, d in m["teams"].items() if d.get("po_agent") == kennung)
    if teams:
        if eintrag["team"] in teams:
            return "po"
        raise kern.Verweigert("ausserhalb_team")
    if any(kennung in (d.get("umsetzung") or []) for d in m["teams"].values()):
        if _claim_gueltig(eintrag, kennung):
            return "ut"
        raise kern.Verweigert("nur_mit_claim")
    raise kern.Verweigert("anfordern_nicht_erlaubt")


def _vergleich_recht(eintrag, wer):
    """S-751 (F-214:k8): Den Vergleichsweg lösen nur Plattform oder Architekt aus. Er umgeht `_schon`, deshalb kommt über ihn keine Teamrolle an einen
    zweiten Lauf je Commit: T-UT (auch mit Claim), T-PO, T-AM, Prüfzelle, E-PO und Stab werden abgewiesen. Die Plattform ruft nicht über dieses Werkzeug
    (sie hat keine Identität im Modell); an ihm besteht nur der Architekt. Wie bei `_recht` nur an Stories, die nicht am Ende sind."""
    if not kern.ist_architekt(wer["id"]):
        raise kern.Verweigert("vergleich_nur_plattform_oder_architekt")
    if eintrag["ebene"] != "story":
        raise kern.Verweigert("keine_story", ebene=eintrag["ebene"])
    if eintrag["status"] in ENDE_STORY:
        raise kern.Verweigert("status_falsch", status=eintrag["status"])


def _messpruefungen(eintrag, pruefung, m, auswahl=None):
    """{produkt: [Prüfung]} für die Produkte des Teams mit `vor_zustimmung`, bei einer genannten Prüfung nur die Produkte, die sie führen. Seit Patch 0.16.3
    (OPL-53) führt auch coaseAI eine solche Liste (seine Pflichtprüfungen mit pytest); für zustimmen zählt sie dort nicht (`zustimmung.ORG_PRODUKT`).
    S-676: Eine Prüfung aus `messlauf_nur_mit_auswahl` gilt nur genannt und mit `auswahl`, sonst `pruefung_nur_mit_auswahl`."""
    produkte = list((m["teams"].get(eintrag["team"] or "") or {}).get("produkte") or [])
    je_produkt = {p: liste for p, liste in prueflauf.vor_zustimmung(m).items() if p in produkte and liste}
    if not je_produkt:
        raise kern.Verweigert("ohne_messpruefungen", produkte=produkte)
    if not pruefung:
        return je_produkt
    passend = {p: [pruefung] for p, liste in je_produkt.items() if pruefung in liste}
    if not passend:
        teil = prueflauf.messlauf_nur_mit_auswahl(m)
        passend = {p: [pruefung] for p in je_produkt if pruefung in teil.get(p, [])}
        if passend and not auswahl:
            raise kern.Verweigert("pruefung_nur_mit_auswahl", pruefung=pruefung)
    if not passend:
        raise kern.Verweigert("pruefung_unbekannt", erlaubt=sorted({i for liste in je_produkt.values() for i in liste}))
    return passend


def modell_des_commits(produkt, commit, m):
    """Z-38 A-k24 Teil 4 (PL-32 Nr. 4.2): das Modell, mit dem ein Messlauf auf `commit` misst. Im Produkt der Organisation stammen `pruefungen` und
    `produkt_pruefungen` aus `model/platforms.yaml` des gemessenen Commits; was davon gilt, prüft wie immer `prueflauf.pruefungen` (Positivliste der Präfixe
    wie LR22, Zeitlimit, Umgebung), und gemessen wird in der Sandbox. Jedes andere Produkt, ein Commit ohne diese Datei und eine Datei ohne Liste
    `pruefungen` lassen das laufende Modell. Nicht lesbar verweigert (fail-closed): `commit_git_fehler`, `commit_pruefungen_unlesbar`, vom YAML-Leser
    `pyyaml_fehlt` oder `yaml_leser_gescheitert`. Nur der Messlauf: Prüflauf, Pflichtprüfungen und `zustimmen` lesen weiter das laufende Modell."""
    import zustimmung  # spät: `zustimmung` importiert `backlog` und damit `messlauf`
    if produkt != zustimmung.ORG_PRODUKT:
        return m
    repo = kern.home() / "produkte" / produkt
    liste = prueflauf._git(repo, "ls-tree", "--full-tree", commit, "--", COMMIT_PRUEFUNGEN_DATEI)
    if liste.returncode != 0:
        raise kern.Verweigert("commit_git_fehler", produkt=produkt)
    if not liste.stdout.strip():
        return m
    if liste.stdout.split(" ")[0] not in prueflauf.AUSWAHL_MODI:  # kein Link
        raise kern.Verweigert("commit_pruefungen_unlesbar", produkt=produkt)
    inhalt = prueflauf._git(repo, "show", f"{commit}:{COMMIT_PRUEFUNGEN_DATEI}")
    if inhalt.returncode != 0:
        raise kern.Verweigert("commit_git_fehler", produkt=produkt)
    geladen = zustimmung._yaml_lesen([inhalt.stdout])
    if geladen is None or not isinstance(geladen[0], dict):
        raise kern.Verweigert("commit_pruefungen_unlesbar", produkt=produkt)
    if not isinstance(geladen[0].get("pruefungen"), list):
        return m
    eigene = {k: geladen[0][k] for k in ("pruefungen", "produkt_pruefungen") if isinstance(geladen[0].get(k), list)}
    return {**m, "platforms": {**(m.get("platforms") or {}), **eigene}}


def _wahl(story, eintrag, pruefung, m, auswahl=None):
    """({produkt: [Prüfung]}, Modell für die Prüfung der Auswahl). Wie `_messpruefungen`; eine Prüfung, die das laufende Modell nicht in `vor_zustimmung`
    nennt, gilt auch, wenn der Kopf des Arbeitsbaums im Produkt der Organisation sie dort gültig führt (etwa eine neue Suite der Story)."""
    try:
        return _messpruefungen(eintrag, pruefung, m, auswahl), m
    except kern.Verweigert as fehler:
        if fehler.grund != "pruefung_unbekannt":
            raise
        import zustimmung  # spät, wie in `modell_des_commits`
        produkt = zustimmung.ORG_PRODUKT
        if produkt not in _messpruefungen(eintrag, "", m):
            raise
        commit = _koepfe(story, {produkt: []})[0][1]
        eigenes = modell_des_commits(produkt, commit, m)
        if pruefung not in prueflauf.vor_zustimmung(eigenes).get(produkt, []) or pruefung not in prueflauf.pruefungen(eigenes):
            raise
        return {produkt: [pruefung]}, eigenes


def _koepfe(story, je_produkt):
    """[(produkt, commit)] je Produkt mit Arbeitsbaum der Story. Gemessen wird der HEAD von `story/<story>` (`prueflauf.koepfe`)."""
    baeume = {b["produkt"]: b for b in prueflauf.koepfe(story)}
    da = [baeume[p] for p in sorted(je_produkt) if p in baeume]
    if not da:
        raise kern.Verweigert("kein_arbeitsbaum", produkt=", ".join(sorted(je_produkt)))
    for baum in da:
        if baum["grund"] or not baum["commit"]:
            raise _weigerung("arbeitsbaum_ungueltig", {"grund": baum["grund"] or "kein_commit", "produkt": baum["produkt"]})
    return [(b["produkt"], b["commit"]) for b in da]


# --- Grenzen -------------------------------------------------------------------

def _offene(db, story, produkt, pid):
    """Die offenen Läufe (angefordert oder läuft) der Story je Produkt und Prüfung, gleich welche Auswahl."""
    return [dict(z) for z in db.execute(f"SELECT * FROM messlaeufe WHERE story = ? AND produkt = ? AND pruefung = ? "
                                        f"AND vergleich = '' AND zustand IN ({', '.join('?' * len(OFFEN))}) ORDER BY rowid", (story, produkt, pid, *OFFEN))]


def _veraltete(story, koepfe):
    """S-702 (d): Die Kennungen offener Läufe an einem Commit, der nicht der gelesene Kopf und ein Vorfahre von ihm ist. Ruft git auf, also vor der
    Transaktion. Fail-closed: Was git nicht als Vorfahren bestätigt (auch ein Lauf am neueren Stand), ist nicht veraltet."""
    ordner = {b["produkt"]: b["ordner"] for b in prueflauf.koepfe(story)}
    kopf = dict(koepfe)
    with kern.lesen() as db:
        offen = [dict(z) for z in db.execute(f"SELECT id, produkt, commit_hash FROM messlaeufe WHERE story = ? AND vergleich = '' AND zustand IN ({', '.join('?' * len(OFFEN))})",
                                             (story, *OFFEN))]
    return {z["id"] for z in offen
            if z["produkt"] in kopf and z["commit_hash"] != kopf[z["produkt"]]
            and prueflauf._git(ordner[z["produkt"]], "merge-base", "--is-ancestor", z["commit_hash"], kopf[z["produkt"]]).returncode == 0}


def _aktive(db, produkt, commit, pid):
    """S-770: Die offenen Läufe (angefordert oder läuft) je Produkt, Prüfung und Commit, gleich welche Story und Auswahl, auch Vergleichsläufe."""
    return [dict(z) for z in db.execute(f"SELECT * FROM messlaeufe WHERE produkt = ? AND commit_hash = ? AND pruefung = ? "
                                        f"AND zustand IN ({', '.join('?' * len(OFFEN))}) ORDER BY rowid", (produkt, commit, pid, *OFFEN))]


def _abloesen(db, alt, neu):
    """Beendet den Lauf `alt` (veraltet, S-702 d, oder ein Vergleichslauf, dem ein normaler Lauf vorgeht, S-770) als fehler `abgeloest`, in der Transaktion,
    die `neu` anlegt, mit einem Ketteneintrag über beide. Ohne Nachricht: Das Ergebnis ist keines über den Commit."""
    db.execute("UPDATE messlaeufe SET zustand = 'fehler', grund = ?, beendet = ? WHERE id = ?", (ABGELOEST, kern.jetzt_iso(), alt["id"]))
    _ende_ablegen(db, alt, "fehler", ABGELOEST)
    kern.nachweis("messlauf.abgeloest", {"id": alt["id"], "neu": neu["id"], "story": alt["story"], "produkt": alt["produkt"], "pruefung": alt["pruefung"],
                                         "commit": alt["commit_hash"], "neuer_commit": neu["commit"], "zustand_vorher": alt["zustand"]}, db=db)


def _ende_ablegen(db, zeile, ergebnis, grund, ausgabe="", befund=None, voll=None):
    """S-814: Zentrale Ablage für jeden beendeten Lauf, gleich auf welchem Weg er endet (normal, abgelöst, abgebrochen, ohne Wirkung, Story verworfen):
    eine Zeile in `messlauf_junit` (echte JUnit-XML-Prüfsumme aus dem Befund, sonst Ersatzdatei) und die volle Ausgabe unter `laufzeit/detail/messlauf/`.
    Genau einmal je Lauf (BF-429): Hat der Lauf schon eine Zeile, bleibt die erste Ablage unverändert."""
    if db.execute("SELECT 1 FROM messlauf_junit WHERE messlauf = ?", (zeile["id"],)).fetchone() is not None:
        return
    befund = befund or {}
    sha = (befund.get("junit") or {}).get("sha256")
    if sha:  # S-532: an genau diesem Lauf und Commit
        db.execute("INSERT OR IGNORE INTO messlauf_junit (messlauf, commit_hash, sha256) VALUES (?, ?, ?)", (zeile["id"], zeile["commit_hash"], sha))
    else:
        # S-851: Container-, Fern- und Auswahlläufe haben nur `ausgabe`; auch sie liest derselbe Leser wie ein voller lokaler Lauf
        ersatz = ersatz_junit_ablegen(zeile["id"], zeile, {"ergebnis": ergebnis, "grund": grund}, befund, voll if voll is not None else ausgabe)
        if ersatz:
            db.execute("INSERT OR IGNORE INTO messlauf_junit (messlauf, commit_hash, sha256) VALUES (?, ?, ?)", (zeile["id"], zeile["commit_hash"], ersatz))
    # S-845: die ungekürzte Ausgabe des Laufs (`voll`), sonst die der Zeile; nie die gekürzte mit Präfix „…“, wenn die volle da ist
    ausgabe_ablegen(zeile["id"], voll if voll is not None else (ausgabe or ""))


def ist_abgeloest(kennung):
    """Die Frage des Arbeiters im Abfragetakt der Sandbox (`prueflauf.ABBRUCH`)."""
    with kern.lesen() as db:
        return db.execute("SELECT 1 FROM messlaeufe WHERE id = ? AND zustand = 'fehler' AND grund = ?", (kennung, ABGELOEST)).fetchone() is not None


def lastnachweis(zeile):
    """S-824 (F-231:k1): Die Kennung LS-n des ersten Eintrags des Lastschreibers im Fenster des Laufs (gestartet, sonst begonnen, bis beendet), der Überlast
    belegt: wartende Läufe im Kern-Budget oder eine 1-Minuten-Last über der Zahl der Kerne. Sonst "" (kein Nachweis, fail-closed). Nur lesend; ohne
    `laufzeit/last/last.db` kein Nachweis."""
    von, bis = zeile.get("gestartet") or zeile.get("begonnen"), zeile.get("beendet")
    if not von or not bis or not (kern.laufzeit() / "last" / "last.db").is_file():
        return ""
    import lastschreiber  # spät: nur für einen Lauf mit Zeitlimit
    kerne = os.cpu_count() or 1
    for eintrag in lastschreiber.eintraege(von, bis):
        if (eintrag["wartend"] > 0 or eintrag["last1"] > kerne) and lastschreiber.ls_gilt(eintrag["id"]):  # Z-44: nur über der Schwelle
            return eintrag["id"]
    return ""


def _last_neumessung(db, zeile, filter_sql, werte):
    """S-824: True, wenn `zeile` ein Zeitlimit mit Lastnachweis ist, für das am selben Commit noch eine Neumessung zusteht (`prueflauf.neumessung_erlaubt`).
    Den Zähler bestimmt die Plattform: frühere Läufe derselben Auswahl (`filter_sql`, `werte`) mit Zeitlimit und Lastnachweis. Dann ist der Lauf
    Infrastruktur und kein Ergebnis; die nächste Messung zählt, auch ein zweites Zeitlimit."""
    if zeile["zustand"] != "fehler" or zeile["grund"] not in prueflauf.LAST_GRUENDE:
        return False
    nachweis = lastnachweis(dict(zeile))
    if not nachweis:
        return False
    frueher = sum(1 for z in db.execute(f"SELECT * FROM messlaeufe WHERE {filter_sql} AND zustand = 'fehler' AND grund = ? AND rowid < "
                                        "(SELECT rowid FROM messlaeufe WHERE id = ?)", (*werte, zeile["grund"], zeile["id"]))
                  if lastnachweis(dict(z)))
    return prueflauf.neumessung_erlaubt(zeile["grund"], nachweis, frueher)


_ERGEBNIS_FELDER = ("id", "zustand", "grund", "image_digest")


def _schon(db, produkt, commit, pid, auswahl=""):
    """Das letzte Ergebnis für Commit, Prüfung und Auswahl (`auswahl` in fester Form als JSON, leer für die ganze Suite; Patch 0.16.3, Teil 2), gleich von
    welcher Story, außer Infrastruktur. Sonst None. Eine Teilmessung ersetzt also keinen Suitenlauf und umgekehrt. Ein Lauf zu einem Kriterium (S-530) zählt hier
    nie: Er lief ohne die neuen Testdateien der Story (S-528). S-824: Ein Zeitlimit mit Lastnachweis ist einmal Infrastruktur (`_last_neumessung`)."""
    filter_sql = ("produkt = ? AND commit_hash = ? AND pruefung = ? AND auswahl = ? AND vergleich = '' "
                  "AND id NOT IN (SELECT messlauf FROM messlauf_zwecke)")
    werte = (produkt, commit, pid, auswahl)
    for zeile in db.execute(f"SELECT * FROM messlaeufe WHERE {filter_sql} AND zustand IN ('gruen', 'rot', 'fehler') ORDER BY rowid DESC", werte):
        if zeile["zustand"] == "fehler" and zeile["grund"] in OHNE_ERGEBNIS | COMMIT_INFRA:
            continue
        if _last_neumessung(db, zeile, filter_sql, werte):
            continue
        return {k: zeile[k] for k in _ERGEBNIS_FELDER}
    return None


def _zeitlimit_ms(bekannt, pid):
    """Das Zeitlimit der Prüfung in ms; eine Prüfung, die das Modell nicht mehr kennt, mit `prueflauf.ZEITLIMIT_MAX` (vorsichtig)."""
    return int((bekannt.get(pid) or {}).get("zeitlimit_s") or prueflauf.ZEITLIMIT_MAX) * 1000


def _auswahl_json(auswahl):
    return json.dumps(auswahl, ensure_ascii=False) if auswahl else ""


def _auswahl_lesen(zeile):
    """Die Auswahl einer Zeile als Liste, [] für die ganze Suite (leer, auch im Bestand vor Schema 15). Fail-closed: Ein Wert, der keine Liste ist, wird nie
    zum Suitenlauf, sondern bleibt als ein Eintrag stehen, den `prueflauf.auswahl_pruefen` beim Lauf verweigert."""
    roh = zeile["auswahl"] if "auswahl" in zeile.keys() else ""
    if not roh:
        return []
    try:
        wert = json.loads(roh)
    except ValueError:
        return [roh]
    return wert if isinstance(wert, list) and wert else [roh]


def _auswahl_text(auswahl):
    if not auswahl:
        return ""
    return f" (Teilmessung: {', '.join(auswahl[:AUSWAHL_TEXT_MAX])}{', …' if len(auswahl) > AUSWAHL_TEXT_MAX else ''})"


def _auswahl(auswahl, je_produkt, m):
    """Patch 0.16.3, Teil 2: die Auswahl in fester Form, geprüft für jede gewählte Prüfung (`prueflauf.auswahl_pruefen`). Alles oder nichts: Ist eine der
    Prüfungen weder eine pytest-Suite noch `unittest discover` (S-431), verweigert der Aufruf mit `auswahl_nicht_moeglich`."""
    if auswahl is None or auswahl == []:
        return []
    bekannt = prueflauf.pruefungen(m)
    feste = [prueflauf.auswahl_pruefen(auswahl, bekannt.get(pid) or {"id": pid}) for produkt in sorted(je_produkt) for pid in je_produkt[produkt]]
    return feste[0]  # je Prüfung dieselbe feste Form


def _anlegen(db, eintrag, wer, produkt, commit, pid, auswahl, messplan=False, voll_grund="", zweck=None, vergleich=""):
    """Eine Zeile in `messlaeufe` mit Nachweis. `messplan`: Die Plattform hat den Lauf aus dem Messplan angestoßen; `angefordert_von` bleibt der Agent, dessen
    Bericht ihn ausgelöst hat (`wartet` und `_melden` brauchen ihn). `zweck` (S-530): die Zeile für `messlauf_zwecke`, wenn die Plattform zu einem
    Kriterium misst. `voll_grund` (S-652): warum ein Lauf vor dem Bericht die ganze Suite misst statt einer
    Auswahl; er steht im Befund der Zeile und bleibt dort bis zum Ende (`_beenden`). S-770: Ein Lauf ohne `vergleich` löst in derselben Transaktion die
    offenen Vergleichsläufe derselben Prüfung am selben Commit ab; so gilt das für jeden Weg, der hier anlegt."""
    kennung = kern.neue_id(db, "ML")
    db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert, auswahl, befund, rechner, vergleich, architektur) "
               "VALUES (?, ?, ?, ?, ?, ?, ?, 'angefordert', ?, ?, ?, ?, ?, ?, ?)",
               (kennung, produkt, eintrag["id"], eintrag["runde"], eintrag["team"], commit, pid, wer, kern.jetzt_iso(), _auswahl_json(auswahl),
                json.dumps({VOLL_GRUND: voll_grund}, ensure_ascii=False) if voll_grund else "", container_lauf.RECHNER, vergleich,
                container_lauf.RECHNER_ARCHITEKTUR))  # S-740: jeder Lauf trägt seinen Rechner; S-839: und dessen Architektur
    if not vergleich:  # S-741: ein Vergleichslauf verlangt keine Reaktion auf Rot
        entscheidungspflicht.messlauf_merken(db, kern.modell(), kennung)  # S-643 (D-411): nur Läufe bei eingeschalteter Pflicht verlangen eine Reaktion
    if zweck:
        zweck_festhalten(db, kennung, eintrag["id"], zweck)
    kern.nachweis("messlauf.angefordert", {"id": kennung,"produkt": produkt, "story": eintrag["id"], "runde": eintrag["runde"], "commit": commit,
                                           "pruefung": pid, "angefordert_von": wer, **({"auswahl": auswahl} if auswahl else {}),
                                           **({"messplan": True} if messplan else {}), **({"vergleich": vergleich} if vergleich else {}),
                                           **({"zweck": {k: zweck[k] for k in ("schluessel", "version", "misst")}} if zweck else {}), **({VOLL_GRUND: voll_grund} if voll_grund else {})}, db=db)
    if not vergleich:  # S-770: der Vergleichslauf zählt nie, also weicht er
        for alt in _aktive(db, produkt, commit, pid):
            if alt["vergleich"]:
                _abloesen(db, alt, {"id": kennung, "commit": commit})
    return {"id": kennung, "pruefung": pid, "produkt": produkt, "commit": commit, **({"auswahl": auswahl} if auswahl else {}),
            **({VOLL_GRUND: voll_grund} if voll_grund else {})}


def zweck_festhalten(db, kennung, story, k):
    """S-530 (RN-3, RN-5): Zu welcher Fassung welchen Kriteriums der Lauf misst und wer misst. Nur solange er nicht begonnen hat: Ein Zweck nach dem Ergebnis
    wäre keiner."""
    zeile = db.execute("SELECT zustand FROM messlaeufe WHERE id = ?", (kennung,)).fetchone()
    if zeile is None or zeile["zustand"] != "angefordert":
        raise kern.Verweigert("zweck_zu_spaet", id=kennung)
    db.execute("INSERT INTO messlauf_zwecke (messlauf, eintrag, schluessel, version, vorschrift, misst, angestossen_von, ts) VALUES (?, ?, ?, ?, ?, ?, 'takt', ?)",
               (kennung, story, k["schluessel"], k["version"], k["messung"], k["misst"], kern.jetzt_iso()))


def junit_ablegen(kennung, daten):
    """S-532 (MP-d): legt die JUnit-XML unter `laufzeit/messlauf_junit/<ML-n>.xml` ab, nur für den Nutzer lesbar, einmal je Versuch neu. Roh und unbereinigt,
    sonst passte sie nicht zur Prüfsumme; sie geht in keine Anzeige und keine Nachricht. Liefert, ob es gelang."""
    with kern.lesen() as db:  # S-836 (BF-429): Hat der Lauf schon eine Zeile (etwa abgelöst), bleibt die erste Ablage; ein spätes Ergebnis überschreibt sie nicht
        if db.execute("SELECT 1 FROM messlauf_junit WHERE messlauf = ?", (kennung,)).fetchone() is not None:
            return False
    return _datei_ablegen(kern.laufzeit() / "messlauf_junit", f"{kennung}.xml", daten)


def _datei_ablegen(ordner, name, daten):
    """Wie `junit_ablegen`: Ordner 0700, Datei 0600, kein Symlink, einmal je Versuch neu. Liefert, ob es gelang."""
    try:
        ordner.mkdir(mode=0o700, parents=True, exist_ok=True)
        ziel = ordner / name
        ziel.unlink(missing_ok=True)
        with open(os.open(ziel, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "wb") as datei:
            datei.write(daten)
    except OSError:
        return False
    return True


TESTFAELLE_MAX = 200000  # S-845: Obergrenze der Testfälle in einer Ersatzdatei


def _knoten_aus_voll(voll, grenze=TESTFAELLE_MAX):
    """BF-439: die Testknoten der letzten pytest-Kurzübersicht aus der ungekürzten Ausgabe, ohne die Kappung des Befundes (BEFUND_KNOTEN_MAX).
    FR-329 B4: höchstens `grenze` Knoten (der Text ist ungeprüfte Ausgabe von Testcode); eine überlange Zeile geht nicht an _pytest_knoten."""
    knoten, uebersicht = [], False
    for zeile in (voll or "").splitlines():
        zeile = zeile.rstrip()
        if prueflauf._PYTEST_UEBERSICHT.fullmatch(zeile):
            uebersicht, knoten = True, []  # nur die letzte Übersicht zählt
        elif prueflauf.pytest_summenzeile(zeile) is not None:
            uebersicht = False
        elif uebersicht and len(knoten) < grenze and len(zeile) <= prueflauf.BEFUND_ZEILE_MAX:
            eintrag = prueflauf._pytest_knoten(zeile, None)
            if eintrag is not None:
                knoten.append(eintrag)
    return knoten


_UT_ZEILE = re.compile(r"(?P<kopf>.*?) \.\.\. (?P<erg>ok|FAIL|ERROR|skipped\b.*|expected failure|unexpected success)")
_UT_KOPF = re.compile(r"\S+ \([\w.]+\)(?: \(.*\))?")
AUSGABE_FEHLT = "ausgabe_fehlt"  # S-851: der eine Testfall eines Laufs, dessen Testfälle sich aus keiner Ausgabe lesen lassen (nie ein erfundenes test_<n>)


def _unittest_faelle(voll, grenze=TESTFAELLE_MAX):
    """S-851: die Testfälle aus der `-v`-Ausgabe von unittest (`name (modul.Klasse.name) ... ok`, `FAIL`, `ERROR`, `skipped '…'`) als [(name, ergebnis)], höchstens
    `grenze`. Mit Docstring steht der Kopf auf der Zeile davor. Eine überlange Zeile (ungeprüfte Ausgabe von Testcode) wird übergangen."""
    faelle, davor = [], ""
    for zeile in (voll or "").splitlines():
        zeile = zeile.rstrip()
        if len(zeile) > prueflauf.BEFUND_ZEILE_MAX:
            davor = ""
            continue
        treffer = _UT_ZEILE.fullmatch(zeile)
        if treffer and len(faelle) < grenze:
            kopf = treffer.group("kopf").strip()
            if not _UT_KOPF.fullmatch(kopf) and _UT_KOPF.fullmatch(davor):
                kopf = davor
            if _UT_KOPF.fullmatch(kopf):
                erg = treffer.group("erg")
                faelle.append((kopf, {"FAIL": "failed", "ERROR": "error"}.get(erg, "skipped" if erg.startswith("skipped") else "passed")))
        davor = zeile
    return faelle


def _testfaelle(befund, voll=None):
    """S-845, S-851: die Testfälle eines Laufs als [(name, ergebnis)] mit genau `befund.tests` Einträgen (ergebnis passed, failed, error, skipped), sonst [].
    Namen nur aus dem, was der Lauf nennt, nie aufgefüllt: Testknoten (pytest; BF-439: sind es mehr als der gekappte Befund trägt, aus der ungekürzten Ausgabe
    `voll`), rote Namen des Befundes und die `-v`-Ausgabe von unittest (`_unittest_faelle`), mit demselben Leser für jeden Weg des Laufs. Stimmt die Zahl der
    benannten Fälle nicht, bleibt es bei []; dann schreibt `ersatz_junit_ablegen` den einen Testfall `ausgabe_fehlt`."""
    tests = befund.get("tests")
    if not isinstance(tests, int) or isinstance(tests, bool) or tests < 1 or tests > TESTFAELLE_MAX:
        return []
    faelle = []
    knoten_liste = befund.get("knoten") or []
    if voll and befund.get("knoten_gesamt", 0) > len(knoten_liste):
        aus_voll = _knoten_aus_voll(voll, min(tests, TESTFAELLE_MAX))
        if len(aus_voll) > len(knoten_liste):
            knoten_liste = aus_voll
    for knoten in knoten_liste:
        art = {"failed": "failed", "error": "error", "skipped": "skipped"}.get(knoten.get("ergebnis"), "passed")
        name = str(knoten.get("knoten") or "")
        if knoten.get("teiltest"):
            name = f"{name}[{knoten['teiltest']}]"
        faelle += [(name, art)] * max(1, int(knoten.get("anzahl") or 1)) if art == "skipped" else [(name, art)]
    if not faelle and voll:  # S-851: unittest nennt mit `-v` jeden Test mit Ergebnis; derselbe Leser für Auswahl, Container und Fern
        faelle = _unittest_faelle(voll, min(tests, TESTFAELLE_MAX))
    benannt = {n for n, _ in faelle}
    rot = {n for n, a in faelle if a in ("failed", "error")}
    for name in befund.get("namen") or []:
        if name not in rot and name not in benannt:
            faelle.append((str(name), "failed"))
    return faelle[:tests] if len(faelle[:tests]) == tests else []  # S-851: nie aufgefüllt; nicht alle benannt heißt `ausgabe_fehlt`


def ersatz_junit_ablegen(kennung, zeile, lauf, befund=None, voll=None):
    """S-814: Hat ein beendeter Lauf keine JUnit-XML (unittest, Container, Fehler), legt die Plattform eine Ersatzdatei an: ergebnis aus dem Lauf, ohne Ausgabe
    darin (die liegt unter `laufzeit/detail/messlauf/`). S-845, S-851: Nennt der Befund `tests` und lassen sich alle Testfälle aus der Ausgabe lesen, steht je
    Testfall ein testcase (Anzahl gleich `befund.tests`). Sonst steht genau ein testcase `ausgabe_fehlt`; erfunden wird kein Name. Liefert den sha256 oder ""."""
    import hashlib
    import xml.etree.ElementTree as ET
    ergebnis = lauf.get("ergebnis") or "fehler"
    faelle = _testfaelle(befund or {}, voll)
    if faelle:
        fehlt = sum(1 for _, a in faelle if a == "failed")
        fehler = sum(1 for _, a in faelle if a == "error")
        uebersprungen = sum(1 for _, a in faelle if a == "skipped")
        suite = ET.Element("testsuite", name=str(zeile["pruefung"]), tests=str(len(faelle)), failures=str(fehlt), errors=str(fehler), skipped=str(uebersprungen))
        for name, art in faelle:
            fall = ET.SubElement(suite, "testcase", classname=f"messlauf.{zeile['pruefung']}", name=name)
            if art in ("failed", "error"):
                ET.SubElement(fall, "failure" if art == "failed" else "error", message=str(lauf.get("grund") or "")[:200])
            elif art == "skipped":
                ET.SubElement(fall, "skipped")
    else:
        # S-851: genau ein Testfall `ausgabe_fehlt`, nie ein erfundenes test_<n>; fehlende Ausgabe ist ein Fehler, bei rotem Lauf ein failure
        suite = ET.Element("testsuite", name=str(zeile["pruefung"]), tests="1", failures="1" if ergebnis == "rot" else "0", errors="0" if ergebnis == "rot" else "1", skipped="0")
        fall = ET.SubElement(suite, "testcase", classname=f"messlauf.{zeile['pruefung']}", name=AUSGABE_FEHLT)
        ET.SubElement(fall, "failure" if ergebnis == "rot" else "error", message=(str(lauf.get("grund") or "") or AUSGABE_FEHLT)[:200])
    daten = ET.tostring(suite, encoding="utf-8", xml_declaration=True)
    return hashlib.sha256(daten).hexdigest() if _datei_ablegen(kern.laufzeit() / "messlauf_junit", f"{kennung}.xml", daten) else ""


def ausgabe_ablegen(kennung, ausgabe):
    """S-814: die volle Ausgabe eines beendeten Laufs unter `laufzeit/detail/messlauf/<ML-n>.txt` (Guard und Sandbox verdecken `laufzeit/detail`)."""
    return _datei_ablegen(kern.laufzeit() / "detail" / "messlauf", f"{kennung}.txt", (ausgabe or "").encode("utf-8", errors="replace"))


def zwecke(db, kennung):
    """{"zwecke": [...]} eines Messlaufs mit „wer misst“, {} ohne."""
    zeilen = db.execute("SELECT eintrag, schluessel, version, misst, angestossen_von FROM messlauf_zwecke WHERE messlauf = ? ORDER BY schluessel, version", (kennung,))
    liste = [dict(z) for z in zeilen]
    return {"zwecke": liste} if liste else {}


# --- Nachmessen nach Wirkung (S-707) -----------------------------------------
# Für einen neuen Commit einer Story misst die Plattform nur die Pflicht-Suiten (`vor_zustimmung`) neu, deren Pfade (`suiten_pfade` der Zeile in
# `produkt_pruefungen`, nur aus dem laufenden Modell) der Diff gegen den letzten ganz grünen Commit derselben Story berührt. Die übrigen bekommen eine grüne
# Zeile mit `ursprung`, dem ursprünglich gemessenen Lauf (D-278). Fail-closed: Jede Unklarheit heißt messen. Eine übernommene Zeile hat keine `definition`,
# `zustimmung._messlauf_uebernehmbar` nimmt sie also nie.

DIFF_MODI = ("000000", "100644", "100755")  # fehlt oder Datei: keine Links, keine Untermodule


def suiten_pfade(m, produkt):
    """{prüfung: [muster]} aus `suiten_pfade` der Zeile des Produkts. Leer bei fehlender oder falscher Form, dann misst die Plattform alles."""
    for zeile in ((m.get("platforms") or {}).get("produkt_pruefungen") or []):
        if isinstance(zeile, dict) and zeile.get("produkt") == produkt and "suiten_pfade" in zeile:
            wert = zeile["suiten_pfade"]
            if isinstance(wert, dict) and all(isinstance(v, list) and v and all(isinstance(x, str) for x in v) for v in wert.values()):
                return wert
            return {}
    return {}


def _immer_alles(pfad):
    """Pfade, die nie auf einzelne Suiten begrenzt werden, gleich was `suiten_pfade` sagt: das Modell (Suitendefinitionen, Testkarte, Prüfumgebung), jeder
    Python-Code außer Testdateien (Plattform, Messwerkzeuge, Linter) und in einem Ordner `tests` alles außer Testdateien (Testgerüst)."""
    teile = pfad.split("/")
    testdatei = teile[-1].startswith("test_") and teile[-1].endswith(".py")
    return teile[0] == "model" or (not testdatei and (pfad.endswith(".py") or "tests" in teile[:-1]))


def beruehrte_suiten(aenderungen, zuordnung, suiten):
    """Die Suiten, die neu zu messen sind, oder None für alle. `aenderungen`: [(pfad, (modus_alt, modus_neu))]. Eine Suite ohne Eintrag in `zuordnung` ist
    immer berührt; ein Pfad ohne Suite, ein Pfad aus `_immer_alles` oder ein anderer Dateityp als eine Datei berührt alle."""
    beruehrt = {s for s in suiten if s not in zuordnung}
    for pfad, modi in aenderungen:
        treffer = {s for s in suiten if any(_trifft(pfad, x) for x in zuordnung.get(s, []))}
        if _immer_alles(pfad) or not set(modi) <= set(DIFF_MODI) or not treffer:
            return None
        beruehrt |= treffer
    return beruehrt


def _diff(produkt, basis, commit):
    """Der Vergleich der beiden Stände (zwei Punkte: auch alles, was das Einarbeiten von main gebracht hat) als [(pfad, (modus_alt, modus_neu))], None, wenn
    git es nicht sicher sagt."""
    antwort = prueflauf._git(kern.home() / "produkte" / produkt, "diff", "--raw", "-z", "--no-renames", "--ignore-submodules=none", basis, commit, "--")
    if antwort.returncode != 0:
        return None
    teile = antwort.stdout.split("\0")
    if teile and not teile[-1]:
        teile.pop()
    if len(teile) % 2:
        return None
    ergebnis = []
    for kopf, pfad in zip(teile[::2], teile[1::2]):
        felder = kopf.split(" ")
        if not kopf.startswith(":") or len(felder) < 5 or not pfad:
            return None
        ergebnis.append((pfad, (felder[0][1:], felder[1])))
    return ergebnis


def _basis(db, story, produkt, commit, suiten):
    """(commit, {prüfung: zeile}) des letzten Commits derselben Story außer `commit`, an dem jede Pflicht-Suite grün ist, gemessen oder übernommen (D-278), sonst
    None. Je Commit und Suite zählt das jüngste Ergebnis ohne Auswahl, Infrastruktur ist keines."""
    je_commit = {}  # in der Reihenfolge des jüngsten Laufs
    for zeile in db.execute("SELECT * FROM messlaeufe WHERE story = ? AND produkt = ? AND auswahl = '' AND commit_hash != ? "
                            "AND vergleich = '' AND zustand IN ('gruen', 'rot', 'fehler') ORDER BY rowid DESC", (story, produkt, commit)):
        if zeile["zustand"] == "fehler" and zeile["grund"] in OHNE_ERGEBNIS | COMMIT_INFRA:
            continue
        je_commit.setdefault(zeile["commit_hash"], {}).setdefault(zeile["pruefung"], dict(zeile))
    for kandidat, je_suite in je_commit.items():
        if suiten and all(s in je_suite and (gekoppelt(db, produkt, kandidat, je_suite[s]) or {}).get("zustand") == "gruen" for s in suiten):  # S-749
            return kandidat, je_suite
    return None


def _ursprung(db, story, produkt, pid, zeile, umfeld):
    """Die Kennung des ursprünglich gemessenen Laufs hinter `zeile`, wenn er übernommen werden darf: grün, voll, selbst gemessen, dieselbe Story und dasselbe
    Umfeld (Definition, Prüfumgebung, Code der Plattform) wie jetzt. Sonst None. Ein Lauf ohne Umfeld (Bestand) wird nie übernommen.
    S-749: Ein Container-Lauf (`image_digest`) wird nie auf einen anderen Commit übernommen, sein Mac-Rest gilt nur für den eigenen."""
    if not umfeld:
        return None
    treffer = db.execute("SELECT id FROM messlaeufe WHERE id = ? AND story = ? AND produkt = ? AND pruefung = ? AND zustand = 'gruen' AND auswahl = '' "
                         "AND vergleich = '' AND ursprung = '' AND image_digest = '' AND umfeld = ?",
                         (zeile["ursprung"] or zeile["id"], story, produkt, pid, umfeld)).fetchone()
    return treffer["id"] if treffer else None


def container_aktiv(m, konfig=None):
    """S-740: Ein Messlauf läuft im Container, wenn die Konfiguration `messlauf_container` setzt (Standard aus) und das Modell einen gültigen Digest nennt.
    Sonst läuft er wie bisher auf Main (Fallback). S-860: Ohne Docker auf diesem Rechner (`container_lauf.docker_auf_diesem_rechner`: linux, wsl, unbekannte
    Betriebsart) nie, auch nicht bei Altbestand `messlauf_container` true. Checked by: tests/test_messlauf_herkunft.py (S860OhneDocker)."""
    wert = (konfig if konfig is not None else kern.konfiguration()).get("messlauf_container")
    return wert is True and container_bereit(m) and container_lauf.docker_auf_diesem_rechner()


def container_bereit(m):
    """Das Modell nennt in `messimage` einen gültigen Pin für Main. Ohne ihn läuft nie ein Container."""
    return bool(_pin(m))


def container_gewaehlt(m, vergleich="", konfig=None):
    """S-771: Der Vergleich `container` braucht nur den Digest, nicht den Schalter (er zählt nie, am Betrieb ändert er nichts). Jeder andere Lauf braucht wie
    bisher beides (`container_aktiv`)."""
    return container_bereit(m) if vergleich == "container" else container_aktiv(m, konfig)


def _pin(m, architektur=container_lauf.DOCKER_ARCHITEKTUR):
    """S-774: der Pin der `architektur` (ohne Angabe die von Main) aus `messimage` in `model/platforms.yaml` (im geladenen Modell unter `platforms`),
    sonst leer."""
    try:
        return container_lauf.messimage((m or {}).get("platforms"), architektur)["digest"]
    except container_lauf.Abgewiesen:
        return ""


def _fern_architektur(m, kennung):
    """S-839: die Architektur, die das Modell dem entfernten Rechner `kennung` in `messrechner[].architektur` gibt, sonst leer."""
    liste = ((m or {}).get("platforms") or {}).get("messrechner") or []
    return next((str(e.get("architektur") or "") for e in liste if isinstance(e, dict) and e.get("kennung") == kennung), "")


def _fern_pin(m, kennung):
    """S-774: der Pin der Architektur, die das Modell dem entfernten Rechner `kennung` gibt, sonst leer. Nie ersatzweise der von Main."""
    liste = ((m or {}).get("platforms") or {}).get("messrechner") or []
    return _pin(m, next((e.get("architektur") for e in liste if isinstance(e, dict) and e.get("kennung") == kennung), ""))


CONTAINER_SCHALTEN = "messlauf.container_schalten"  # Art der Kettenzeile
CONTAINER_STAENDE = ("an", "aus")


@kern.antwortet
def container_schalten_mensch(mensch, stand):
    """S-767: `./firma messlauf-container einschalten|ausschalten`, der einzige Befehl für `messlauf_container` (ohne ihn bleibt der Standard aus). Ausführen
    dürfen ihn Gruender im eigenen Terminal und der Architekt mit `--als architekt` und Gruenders Wort im Chat (`kern.mensch_pruefen`); jeder Agentenlauf und jede
    Stab-Sitzung wird abgewiesen (`handlung_weg.AUFRUFSTELLEN`: None). Kein Dauerauftrag und keine Vollmacht deckt ihn. Einschalten verlangt den gültigen Digest
    in `messimage` (`messimage_ohne_digest`), Ausschalten geht immer. Jeder Aufruf mit DECIDED steht in der Kette; scheitert die Kettenzeile, bleibt der
    Schalter, wie er war. Checked by: tests/test_messlauf_herkunft.py (ContainerSchalter)."""
    akteur = kern.mensch_pruefen(mensch)
    if mensch != "gruender":
        raise kern.Verweigert("nur_gruender")
    if stand not in CONTAINER_STAENDE:
        raise kern.Verweigert("schalter_stand_unbekannt", erlaubt=list(CONTAINER_STAENDE))
    digest = _pin(kern.modell())
    if stand == "an" and not container_lauf.docker_auf_diesem_rechner():  # S-860: vor jeder Wirkung
        raise kern.Verweigert("container_ohne_docker")
    if stand == "an" and not digest:
        raise kern.Verweigert("messimage_ohne_digest")
    vorher = kern.konfiguration().get("messlauf_container") is True
    daten = {"stand": stand, "vorher": "an" if vorher else "aus", "image_digest": digest}
    kern.konfiguration_setzen(messlauf_container=stand == "an")
    try:
        kern.nachweis(CONTAINER_SCHALTEN, daten, akteur=akteur)
    except BaseException:
        kern.konfiguration_setzen(messlauf_container=vorher)
        raise
    return daten


FERNVERGABE_SCHALTEN = "messlauf.fernvergabe_schalten"  # Art der Kettenzeile


def fernvergabe_aktiv(konfig=None):
    """S-782: Pacht, Stichprobe und Gegenmessung gibt es nur, wenn die Konfiguration `messlauf_fernvergabe` genau auf true steht (Standard aus). Einträge in
    `messrechner` allein vergeben nichts."""
    return (konfig if konfig is not None else kern.konfiguration()).get("messlauf_fernvergabe") is True


@kern.antwortet
def fernvergabe_schalten_mensch(mensch, stand):
    """S-782: `./firma messlauf-fernvergabe einschalten|ausschalten`, der einzige Befehl für `messlauf_fernvergabe`. Nur Gruender im eigenen Terminal
    (`handlung_weg.nur_gruender_terminal`): nicht der Weg des Architekten, keine Stab-Sitzung, kein Lauf. Jeder Aufruf mit DECIDED steht in der Kette; scheitert
    die Kettenzeile, bleibt der Schalter, wie er war. Checked by: tests/test_messpacht.py (FernvergabeSchalter)."""
    handlung_weg.nur_gruender_terminal(mensch, "messlauf-fernvergabe")
    akteur = kern.mensch_pruefen(mensch)
    if stand not in CONTAINER_STAENDE:
        raise kern.Verweigert("schalter_stand_unbekannt", erlaubt=list(CONTAINER_STAENDE))
    vorher = fernvergabe_aktiv()
    daten = {"stand": stand, "vorher": "an" if vorher else "aus"}
    kern.konfiguration_setzen(messlauf_fernvergabe=stand == "an")
    try:
        kern.nachweis(FERNVERGABE_SCHALTEN, daten, akteur=akteur)
    except BaseException:
        kern.konfiguration_setzen(messlauf_fernvergabe=vorher)
        raise
    return daten


def image_stand(m, konfig=None, vergleich=""):
    """S-740: Digest des Mess-Images und Fassung (Prüfsumme) des Messausführers, wenn der Lauf im Container läuft, sonst leer. Geht in `umfeld` ein: Eine Übernahme
    nach S-707 gilt nur bei gleichem Image und gleichem Messausführer. S-771: bei `vergleich` container auch ohne Schalter."""
    if not container_gewaehlt(m, vergleich, konfig):
        return ""
    return f"{_pin(m)}:{container_lauf.ausfuehrer_sha256()}"


def _umfeld(definition, image=""):
    """Prüfsumme dessen, was außer dem Commit das Ergebnis bestimmt: Prüfungsdefinition, Sperrdatei und Marke der Prüfumgebung, der laufende Code der
    Plattform (Gerüst) und `image` (S-740: im Container-Lauf Digest und Fassung des Messausführers aus `image_stand`, sonst leer). Leer ohne Definition."""
    if not definition:
        return ""
    teile = [prueflauf.definition_sha(definition), "image:" + image]
    name = definition.get("umgebung")
    if name:
        for pfad in (pruefumgebung.sperrdatei(name), pruefumgebung.ordner(name) / pruefumgebung.MARKE):
            teile.append(_sha(pfad.read_text(encoding="utf-8", errors="replace")) if pfad.is_file() else "")
    teile += [f"{p.name}:{_sha(p.read_text(encoding='utf-8', errors='replace'))}" for p in sorted(Path(__file__).resolve().parent.glob("*.py"))]
    return _sha("\n".join(teile))


def nachmess_vorlage(story, laeufe, m):
    """{(produkt, commit, prüfung): {basis, ursprung, umfeld}} für die Läufe [(produkt, commit, prüfung, auswahl)], die statt einer Messung übernommen werden
    dürfen. Nur volle Pflicht-Suiten. Ruft git auf, also außerhalb einer Transaktion; was nicht sicher ist, fehlt hier und wird gemessen."""
    gesucht = {}
    for produkt, commit, pid, auswahl in laeufe:
        if not auswahl:
            gesucht.setdefault((produkt, commit), []).append(pid)
    vorlage = {}
    for (produkt, commit), pids in gesucht.items():
        suiten, zuordnung = prueflauf.vor_zustimmung(m).get(produkt, []), suiten_pfade(m, produkt)
        if not zuordnung:
            continue
        with kern.lesen() as db:
            basis = _basis(db, story, produkt, commit, suiten)
        if basis is None:
            continue
        try:
            aenderungen = _diff(produkt, basis[0], commit)
            beruehrt = None if aenderungen is None else beruehrte_suiten(aenderungen, zuordnung, suiten)
            if beruehrt is None:
                continue
            bekannt = prueflauf.pruefungen(modell_des_commits(produkt, commit, m))
        except kern.Verweigert as fehler:
            if fehler.grund == "stop":
                raise
            continue
        for pid in pids:
            if pid not in suiten or pid in beruehrt:
                continue
            umfeld = _umfeld(bekannt.get(pid), image_stand(m))  # S-740: nur bei gleichem Image
            with kern.lesen() as db:
                ursprung = _ursprung(db, story, produkt, pid, basis[1][pid], umfeld)
            if ursprung:
                vorlage[(produkt, commit, pid)] = {"basis": basis[0], "ursprung": ursprung, "umfeld": umfeld}
    return vorlage


def _uebernehmen(db, m, eintrag, wer, produkt, commit, pid, eintrag_vorlage):
    """In der Transaktion: die übernommene grüne Zeile, wenn Basis und Ursprung noch gelten, sonst None (dann wird gemessen). Der Verweis `ursprung` zeigt
    immer auf den gemessenen Lauf; `definition` und `umfeld` bleiben leer."""
    if eintrag_vorlage is None:
        return None
    basis = _basis(db, eintrag["id"], produkt, commit, prueflauf.vor_zustimmung(m).get(produkt, []))
    if basis is None or basis[0] != eintrag_vorlage["basis"]:
        return None
    ursprung = _ursprung(db, eintrag["id"], produkt, pid, basis[1][pid], eintrag_vorlage["umfeld"])
    if ursprung != eintrag_vorlage["ursprung"]:
        return None
    kennung, jetzt = kern.neue_id(db, "ML"), kern.jetzt_iso()
    herkunft = db.execute("SELECT rechner, image_digest, architektur FROM messlaeufe WHERE id = ?", (ursprung,)).fetchone()  # S-740: Rechner und Image des gemessenen Laufs
    rechner_ml = (herkunft["rechner"] if herkunft else "") or container_lauf.RECHNER
    arch_ml = (herkunft["architektur"] if herkunft else "") or (container_lauf.RECHNER_ARCHITEKTUR if rechner_ml == container_lauf.RECHNER else "")  # S-839
    db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert, beendet, auswahl, ursprung, "
               "rechner, image_digest, architektur) VALUES (?, ?, ?, ?, ?, ?, ?, 'gruen', ?, ?, ?, '', ?, ?, ?, ?)",
               (kennung, produkt, eintrag["id"], eintrag["runde"], eintrag["team"], commit, pid, wer, jetzt, jetzt, ursprung,
                rechner_ml, herkunft["image_digest"] if herkunft else "", arch_ml))
    kern.nachweis("messlauf.uebernommen", {"id": kennung, "produkt": produkt, "story": eintrag["id"], "runde": eintrag["runde"], "commit": commit,
                                           "pruefung": pid, "angefordert_von": wer, "ursprung": ursprung, "basis": basis[0]}, db=db)
    return {"id": kennung, "pruefung": pid, "produkt": produkt, "commit": commit, "uebernommen_von": ursprung, "verglichen_mit": basis[0]}


# --- Messplan (Z-38 A-k24 Teil 3, T-97) --------------------------------------
# „Die Plattform leitet den Messplan je Story aus Testkarte und Kriterien ab und führt ihn am Commit vor dem Bericht selbst aus. Ist ein Lauf rot, geht die
# Story ohne Prüfrunde an den T-UT zurück. Prüfungen und Abnahme werden erst geweckt, wenn der ganze Messplan grün ist.“ Umgesetzt als Tor in
# `backlog.bericht_abgeben` (fertig): Fehlt ein Lauf, stößt die Plattform ihn an; ist einer nicht grün, bleibt die Story beim T-UT. Ohne fertigen Bericht
# gibt es keine Prüfung. Grenze: Arbeitet der Takt nach dem Bericht den Hauptzweig ein, misst der Messplan den neuen Commit nicht.
# S-652: Das Tor verlangt seither die Vollmessung (siehe „Vollmessung beim Bericht“); der Messplan ist die Auswahl des Messlaufs vor dem Bericht.

PLAN_TESTKARTE = "model/testkarte.yaml"
PLAN_TESTDATEI = re.compile(r"(?:[A-Za-z0-9_.-]+/)*test_[A-Za-z0-9_]+\.py")
PLAN_MODI = ("100644", "100755")
# Dateien mit Abdeckung je Suite (`prueflauf.SUITENWEIT`): In der Teilmessung laufen nur die dort genannten Knoten. Ändert die Story eine davon oder die Daten
# der Abdeckung (PLAN_ABDECKUNG_DATEN), oder nennt ein Kriterium eine, kommt die ganze unittest-Suite der Datei in den Plan.
PLAN_SUITENWEIT = prueflauf.SUITENWEIT
PLAN_ABDECKUNG_DATEN = {"plattformen/tests/abdeckung_suite.py", "plattformen/tests/abdeckung_zuordnung.json"}


def _unlesbar(ursache, produkt):
    return kern.Verweigert("messplan_unlesbar", ursache=ursache, produkt=produkt)


def _trifft(pfad, muster):
    """Glob wie in der Testkarte: `*` bleibt im Ordner."""
    teile, soll = pfad.split("/"), muster.split("/")
    return len(teile) == len(soll) and all(fnmatch.fnmatchcase(t, s) for t, s in zip(teile, soll))


def karte_auswahl(karte, geaendert):
    """Die Testmuster, die eine Testkarte für die geänderten Dateien verlangt: der ganze Querschnittssatz und die Tests jedes Bereichs, von dem ein Modul
    geändert ist. Eine Karte in falscher Form liefert None."""
    try:
        muster = {m for liste in karte["querschnitt"].values() for m in liste}
        for bereich in karte["bereiche"]:
            if any(_trifft(datei, modul) for datei in geaendert for modul in bereich["module"]):
                muster |= set(bereich["tests"])
    except (KeyError, TypeError, AttributeError):
        return None
    return muster if muster and all(isinstance(m, str) for m in muster) else None


def karte_module(karte):
    """S-652: die Modulmuster aller Bereiche einer Testkarte; eine Karte in falscher Form liefert None."""
    try:
        muster = {m for bereich in karte["bereiche"] for m in bereich["module"]}
    except (KeyError, TypeError, AttributeError):
        return None
    return muster if all(isinstance(m, str) for m in muster) else None


def _suite_fuer(datei, suiten, bekannt):
    """Die unittest-Suiten aus `suiten`, deren Ordner (`-s`) und Muster (`-p`) die Testdatei treffen."""
    treffer = []
    for pid in suiten:
        befehl = (bekannt.get(pid) or {}).get("befehl") or []
        if "unittest" not in befehl or "-s" not in befehl[:-1]:
            continue
        ordner = befehl[befehl.index("-s") + 1]
        muster = befehl[befehl.index("-p") + 1] if "-p" in befehl[:-1] else "test*.py"
        kopf, _, name = datei.rpartition("/")
        if kopf == ordner and fnmatch.fnmatchcase(name, muster):
            treffer.append(pid)
    return treffer


def _karten(baum, zweig):
    """Die Texte der Testkarte auf dem Hauptzweig und auf dem Commit, soweit vorhanden. Beide zählen: Eine Story verkleinert ihren Messplan nicht, indem sie
    die Karte ändert oder löscht."""
    texte = []
    for ref in (f"refs/heads/{zweig}", baum["commit"]):
        da = prueflauf._git(baum["ordner"], "ls-tree", "--full-tree", ref, "--", PLAN_TESTKARTE)
        if da.returncode != 0:
            raise _unlesbar("git_fehler", baum["produkt"])
        if not da.stdout.strip():
            continue
        inhalt = prueflauf._git(baum["ordner"], "show", f"{ref}:{PLAN_TESTKARTE}")
        if inhalt.returncode != 0:
            raise _unlesbar("git_fehler", baum["produkt"])
        texte.append(inhalt.stdout)
    return texte


def _blobs(baum):
    liste = prueflauf._git(baum["ordner"], "ls-tree", "-r", "-z", "--full-tree", baum["commit"])
    if liste.returncode != 0:
        raise _unlesbar("git_fehler", baum["produkt"])
    dateien = set()
    for zeile in liste.stdout.split("\0"):
        kopf, _, pfad = zeile.partition("\t")
        if pfad and kopf.split(" ")[0] in PLAN_MODI:
            dateien.add(pfad)
    return dateien


def plan_laeufe(produkt, commit, gewaehlt, ganze, suiten, bekannt, dateien=None):
    """Aus den gewählten Testdateien und den ganzen Suiten (Kriterien) die Läufe [(produkt, commit, prüfung, auswahl)]. Dateien im Testordner der ersten
    pytest-Suite laufen als Teilmessung in Blöcken zu AUSWAHL_MAX (Dateien aus PLAN_SUITENWEIT nur mit ihren Knoten); jede andere Datei zieht ihre ganze
    unittest-Suite. Eine Datei ohne Suite verweigert (fail-closed).
    S-652, mit `dateien` (alle Dateien des Commits): Auch eine unittest-Suite der Form `unittest discover` (`prueflauf.unittest_teile`) läuft als Teilmessung
    mit ihren gewählten Dateien, in Blöcken zu AUSWAHL_MAX und mit den Knoten aus PLAN_SUITENWEIT. Nennt die Auswahl jede Testdatei der Suite ganz, läuft
    die Suite voll (so bleibt eine Suite mit einer einzigen Testdatei ein voller Lauf). Ohne `dateien` wie bisher."""
    pytest_id = next((p for p in suiten if prueflauf.ist_pytest(bekannt.get(p))), None)
    ordner = prueflauf.testordner(bekannt[pytest_id]) if pytest_id else ""
    teil, ganz, je_suite = [], set(ganze), {}
    for datei in sorted(gewaehlt):
        if ordner and datei.startswith(ordner + "/"):
            teil.extend(PLAN_SUITENWEIT.get(datei, [datei]))
            continue
        passend = _suite_fuer(datei, suiten, bekannt)
        if not passend:
            raise kern.Verweigert("messplan_unlesbar", ursache="datei_ohne_suite", produkt=produkt, datei=datei)
        for pid in passend:
            if dateien is None or prueflauf.unittest_teile(bekannt.get(pid)) is None:
                ganz.add(pid)
            else:
                je_suite.setdefault(pid, []).extend(PLAN_SUITENWEIT.get(datei, [datei]))
    for pid in suiten:  # S-652: Eine Auswahl, die die Suite ganz nennt, ist die Suite.
        if pid in je_suite and pid not in ganz:
            start, muster = prueflauf.unittest_teile(bekannt[pid])
            if {d for d in dateien if prueflauf.unittest_testdatei(d, start, muster)} <= set(je_suite[pid]):
                ganz.add(pid)
    laeufe = []
    for pid in suiten:
        if pid in ganz:
            laeufe.append((produkt, commit, pid, []))
        elif je_suite.get(pid):
            eintraege = sorted(set(je_suite[pid]))
            for von in range(0, len(eintraege), prueflauf.AUSWAHL_MAX):
                laeufe.append((produkt, commit, pid, prueflauf.auswahl_pruefen(eintraege[von:von + prueflauf.AUSWAHL_MAX], bekannt[pid])))
    if pytest_id and pytest_id not in ganz:
        for von in range(0, len(teil), prueflauf.AUSWAHL_MAX):
            laeufe.append((produkt, commit, pytest_id, prueflauf.auswahl_pruefen(teil[von:von + prueflauf.AUSWAHL_MAX], bekannt[pytest_id])))
    return laeufe


def messplan(story, baeume, m):
    """Der Messplan der Story auf den Commits ihrer Arbeitsbäume: [(produkt, commit, prüfung, auswahl)]. Es gibt ihn für ein Produkt mit `vor_zustimmung`
    und Testkarte (auf dem Hauptzweig oder im Commit), in dem die Story Dateien ändert; sonst ist er leer. Inhalt: Querschnittssatz, die Tests der Bereiche
    mit geändertem Modul, geänderte Testdateien, die in einem Kriterium genannten Testdateien und die ganzen Suiten, die ein Kriterium als `pruefung` nennt
    (zur Abdeckung je Suite siehe PLAN_SUITENWEIT).
    S-652: Das ist die Auswahl, die ein Messlauf vor dem fertigen Bericht misst (`messlauf_anfordern`); der Bericht selbst verlangt die Vollmessung
    (`vollmessung_plan`), auch für ein Produkt ohne Messplan. Ändert die Story ein Python-Modul, das keine Testdatei ist und in keinem Bereich der
    Testkarte steht, misst der Plan jede Suite
    voll (`messplan_je_produkt` nennt den Grund).
    Ruft git auf, also außerhalb einer Transaktion. Was nicht lesbar ist, verweigert `messplan_unlesbar`."""
    return [lauf for plan in messplan_je_produkt(story, baeume, m) for lauf in plan["laeufe"]]


def messplan_je_produkt(story, baeume, m):
    """S-652: der Messplan je Produkt, [{produkt, commit, laeufe, voll_grund}], nur für Produkte mit Plan (siehe `messplan`). `voll_grund` ist leer oder
    `modul_ohne_testkarte:<pfad>`: Dann nennt `laeufe` jede Suite aus `vor_zustimmung` voll."""
    import integration  # spät: nur der Messplan braucht Hauptzweig und YAML-Leser; `zustimmung` importiert `backlog` und damit `messlauf`
    import zustimmung
    je_produkt, bekannt, plaene = prueflauf.vor_zustimmung(m), prueflauf.pruefungen(m), []
    kriterien = None
    for baum in baeume:
        produkt, suiten = baum["produkt"], je_produkt.get(baum["produkt"])
        if not suiten or not baum.get("commit"):
            continue
        zweig = integration.hauptzweig(produkt)
        if not zweig:
            continue  # `bericht_abgeben` verweigert davor schon `kein_hauptzweig`
        texte = _karten(baum, zweig)
        if not texte:
            continue
        geaendert = integration.geaenderte_dateien(baum)
        if geaendert is None:
            raise _unlesbar("git_fehler", produkt)
        if not geaendert:
            continue
        karten = zustimmung._yaml_lesen(texte)
        if karten is None:
            raise _unlesbar("kein_yaml", produkt)
        muster, module = set(), set()
        for karte in karten:
            verlangt, eigene = karte_auswahl(karte, geaendert), karte_module(karte)
            if verlangt is None or eigene is None:
                raise _unlesbar("testkarte_form", produkt)
            muster |= verlangt
            module |= eigene
        if kriterien is None:
            with kern.lesen() as db:
                kriterien = [dict(z) for z in db.execute(
                    "SELECT k.* FROM kriterien k JOIN (SELECT schluessel, MAX(version) AS v FROM kriterien WHERE eintrag = ? GROUP BY schluessel) n "
                    "ON k.schluessel = n.schluessel AND k.version = n.v WHERE k.eintrag = ? ORDER BY k.schluessel", (story, story))]
        dateien = _blobs(baum)
        gewaehlt = {d for d in dateien if any(_trifft(d, x) for x in muster)}
        genannt = {t for k in kriterien for t in PLAN_TESTDATEI.findall(k["messbar"] or "")}
        gewaehlt |= genannt & dateien
        # geänderte Testdateien, auch wenn die Karte sie nicht nennt, soweit eine Suite oder der pytest-Ordner sie führt
        ordner = {prueflauf.testordner(bekannt[p]) for p in suiten if prueflauf.ist_pytest(bekannt.get(p))} - {""}
        gewaehlt |= {d for d in set(geaendert) & dateien if PLAN_TESTDATEI.fullmatch(d)
                     and (_suite_fuer(d, suiten, bekannt) or any(d.startswith(o + "/") for o in ordner))}
        ganze = {k["pruefung"] for k in kriterien if k["pruefung"] in suiten}
        beruehrt = (set(geaendert) | genannt) & set(PLAN_SUITENWEIT)
        if set(geaendert) & PLAN_ABDECKUNG_DATEN:
            beruehrt = set(PLAN_SUITENWEIT)
        ganze |= {p for d in beruehrt & dateien for p in _suite_fuer(d, suiten, bekannt)}
        # S-652: „Fehlt für ein Modul ein Eintrag in der Testkarte, misst der Lauf die volle Suite und vermerkt den Grund im Messlauf.“
        ohne = sorted(d for d in geaendert if d.endswith(".py") and not PLAN_TESTDATEI.fullmatch(d) and not any(_trifft(d, x) for x in module))
        if ohne:
            ganze |= set(suiten)
        plaene.append({"produkt": produkt, "commit": baum["commit"], "voll_grund": f"modul_ohne_testkarte:{ohne[0]}" if ohne else "",
                       "laeufe": plan_laeufe(produkt, baum["commit"], gewaehlt, ganze, suiten, bekannt, dateien)})
    return plaene


def messplan_stand(db, plan):
    """{"fehlt": [Lauf ohne Ergebnis], "rot": [Ergebnis, das nicht grün ist]}. Ein Ergebnis gilt je Commit, Prüfung und Auswahl (`_schon`); Infrastruktur ist
    keines, der Lauf fehlt dann wieder. Offene Läufe prüft der Aufrufer vorher (`offen_an`). S-749: Container-Läufe zählen wie in `vollmessung_stand`."""
    fehlt, rot = [], []
    for produkt, commit, pid, auswahl in plan:
        gemessen = _schon(db, produkt, commit, pid, _auswahl_json(auswahl))
        schon = gekoppelt(db, produkt, commit, gemessen)
        if schon is None:
            for lauf in ([(produkt, commit, pid, auswahl)] if gemessen is None else _fehlende_partner(db, produkt, commit)):  # U13bb: je fehlender Partner
                if lauf not in fehlt:
                    fehlt.append(lauf)
        elif schon["zustand"] != "gruen":
            rot.append({"id": schon["id"], "pruefung": pid, "zustand": schon["zustand"], "ursache": schon["grund"]})
    return {"fehlt": fehlt, "rot": rot}


def messplan_anstossen(db, m, eintrag, wer, fehlt, vorlage=None):
    """Die Plattform fordert die fehlenden Läufe an. Wie bei `messlauf_anfordern` verlangt ein roter Lauf davor die Reaktion des Claim-Inhabers (S-402).
    S-707: Was `vorlage` (`nachmess_vorlage`) zur Übernahme nennt und noch gilt, bekommt eine grüne Zeile mit Verweis. Liefert nur die angeforderten Läufe;
    ist die Liste leer, ist der Messplan grün."""
    entscheidungspflicht.rot_verlangen(db, m, wer, eintrag["id"])
    laeufe = [_anlegen(db, eintrag, wer, produkt, commit, pid, auswahl, messplan=True) for produkt, commit, pid, auswahl in fehlt
              if auswahl or _uebernehmen(db, m, eintrag, wer, produkt, commit, pid, (vorlage or {}).get((produkt, commit, pid))) is None]
    mergequeue.fortschreiben(db, m)  # S-705: ein angeforderter Pflicht-Messlauf kann die Release-Reservierung auslösen
    return laeufe


def _wunsch(story, eintrag, pruefung, auswahl, je_produkt, koepfe, m):
    """S-652 (gestuft messen): die Läufe einer Anforderung, ([(produkt, commit, prüfung, auswahl, voll_grund)], [übersprungen]). Mit `auswahl` oder nach dem
    fertigen Bericht wie bisher: je gewählter Prüfung ein Lauf. Sonst, vor dem fertigen Bericht, misst ein Lauf nur die Auswahl aus dem Messplan der Story
    (`messplan_je_produkt`): eine genannte Prüfung nur ihren Teil, eine Prüfung ohne Teil in der Auswahl wird übersprungen (`nicht_in_auswahl`). Hat das
    Produkt keinen Messplan (keine Testkarte, keine Änderung), bleibt es bei den ganzen Suiten. Ist der Messplan nicht lesbar, misst der Lauf die ganzen
    Suiten und vermerkt den Grund (fail-closed: im Zweifel alles). Eine Prüfung, die nur der gemessene Commit führt (Z-38 A-k24 Teil 4, `_wahl`), kennt
    der Messplan des laufenden Modells nicht: Sie läuft ganz. Ruft git auf, also vor der Transaktion."""
    ganz = [(produkt, commit, pid, auswahl, "") for produkt, commit in koepfe for pid in je_produkt[produkt]]
    if auswahl or eintrag["bericht_fertig"]:
        return ganz, []
    try:
        plaene = {plan["produkt"]: plan for plan in messplan_je_produkt(story, [b for b in prueflauf.koepfe(story) if b["produkt"] in je_produkt], m)}
    except kern.Verweigert as fehler:
        if fehler.grund == "stop":
            raise
        grund = f"messplan_unlesbar:{fehler.daten.get('ursache') or fehler.grund}"
        return [(*lauf[:4], grund) for lauf in ganz], []
    wunsch, ausserhalb, laufend = [], [], prueflauf.vor_zustimmung(m)
    for produkt, commit in koepfe:
        plan = plaene.get(produkt)
        if plan is None or plan["commit"] != commit:
            wunsch += [lauf for lauf in ganz if lauf[0] == produkt]
            continue
        for pid in je_produkt[produkt]:
            if pid not in laufend.get(produkt, []):  # nur der Commit führt sie: nicht im Messplan, also die ganze Suite
                wunsch.append((produkt, commit, pid, auswahl, ""))
                continue
            teile = [lauf for lauf in plan["laeufe"] if lauf[2] == pid]
            wunsch += [(produkt, commit, pid, teil, "" if teil else plan["voll_grund"]) for _, _, _, teil in teile]
            if not teile:
                ausserhalb.append({"pruefung": pid, "produkt": produkt, "grund": "nicht_in_auswahl"})
    return wunsch, ausserhalb


# --- Vollmessung beim Bericht (S-652, gestuft messen) -------------------------
# Vorgabe „Messzeit senken“, Inhalt 2: Den fertigen Bericht nimmt die Plattform nur an, wenn am berichteten Commit alle Pflicht-Suiten voll gemessen und grün
# sind. Das gilt für jeden Arbeitsbaum in einem Produkt mit `vor_zustimmung`, mit oder ohne Testkarte, mit oder ohne Änderung (Nacharbeit zu S-652).
# Die Vollmessung fordert sie beim Bericht selbst an und merkt den Bericht vor (`bericht_vormerkungen`). Ist die Vollmessung grün, nimmt sie den Bericht
# ohne neue Abgabe an (`bericht_nach_vollmessung`); ist sie rot oder ohne Ergebnis, steht der Arbeitsbaum auf einem anderen Commit oder ist ein
# Arbeitsbaum mit Pflicht-Suiten dazugekommen, verwirft sie die
# Vormerkung, und die Story bleibt in Arbeit. Es zählt nur eine gemessene Zeile ohne Auswahl am Commit: keine Teilmessung, keine Übernahme nach S-707
# (`ursprung`), kein anderer Commit.

VERWORFEN_ROT, VERWORFEN_OHNE_ERGEBNIS, VERWORFEN_COMMIT, VERWORFEN_CLAIM = "vollmessung_rot", "vollmessung_ohne_ergebnis", "neuer_commit", "claim_geaendert"


def mac_rest_auf_diesem_rechner():
    """U13a (Umzug WSL, Gruender 10.12., Frage 1: der Mac bleibt Messort für `org-mac-rest`): wahr genau unter macos. Liest bei jedem Aufruf neu
    (`kern.betriebsart`), ohne Cache, Umgebungsvariable oder Schalter, wie `container_lauf.docker_auf_diesem_rechner`; eine unbekannte Betriebsart
    (`kern.Verweigert`) heißt nicht hier (fail-closed). Andere Ausnahmen gehen durch."""
    try:
        return kern.betriebsart() == "macos"
    except kern.Verweigert:
        return False


# U13bb (F3, Gruender 13.12. über den Architekten, Eintrag 115): die eine Weiche der Kopplung, ersetzt KOPPLUNG_OHNE_MAC_REST (U13ba, Eintrag 105). Je Betriebsart
# die Prüfungen, ohne deren grünes Ergebnis am selben Commit ein grüner Container- oder Fernlauf nicht zählt; jede andere Betriebsart, auch eine unbekannte,
# koppelt wie bisher an den Mac-Rest. Keine zweite Weiche: `gekoppelt`, `mac_rest_rot`, `_partner_sichern` (über ihn `_mac_rest_sichern`), `_nachmessen`
# (O170r, mit derselben Prüfstelle `_partner_da` wie `_partner_sichern`), `_kopplung`
# `mac_rest_gekoppelt` und `_partner_linux` (S-1333) lesen nur `kopplung()`, seit U13bd auch der Etappenlauf (`etappenlauf._messungen`, `etappenlauf.mac_rest_anfordern`)
# (Checked by: tests/test_u13bb_native_suiten.py, KeineZweiteWeiche, U13bdKeineFesteKopplung). O170: `partner_ohne_ort` fragt die Weiche nicht mehr, die
# Partner haben unter linux und wsl ihren Ort in der Firma (tests/test_o170_partner_nativ.py).
KOPPLUNG = {"linux": LINUX_PARTNER, "wsl": LINUX_PARTNER}
KOPPLUNG_ROT = {MAC_REST: "mac_rest_rot", "org-linux": "org_linux_rot", "org-linux-voll": "org_linux_voll_rot"}  # Grund der gekoppelten roten Messung
KOPPLUNG_ANZEIGE = {(MAC_REST,): "mac_rest", LINUX_PARTNER: "org_linux_voll"}  # Feld in Liste und Anzeige (`_kopplung`)


def kopplung():
    """U13bb (F3): die Partner der Kopplung auf diesem Rechner, aus KOPPLUNG nach `kern.betriebsart()`, sonst (MAC_REST,). Liest bei jedem Aufruf neu, ohne
    Cache, Umgebungsvariable oder Schalter; eine unbekannte Betriebsart (`kern.Verweigert`) koppelt an den Mac-Rest (fail-closed). Andere Ausnahmen gehen
    durch. Unter linux und wsl ist das „org-linux voll grün“ (U14a-F1): beide am selben Commit voll gemessen und grün."""
    try:
        return KOPPLUNG.get(kern.betriebsart(), (MAC_REST,))
    except kern.Verweigert:
        return (MAC_REST,)


def mac_rest_gekoppelt():
    """U13ba, seit U13bb aus `kopplung` abgeleitet (keine eigene Weiche): wahr, wenn ein grüner Container- oder Fernlauf nur zusammen mit dem Mac-Rest zählt,
    also außer unter linux und wsl. Dort koppelt er seit U13bb an org-linux und org-linux-voll (Eintrag 115 statt 105)."""
    return MAC_REST in kopplung()


def partner_ohne_ort(pid):
    """U13bd (Festlegung 3) bis O170: War `pid` ein Partner der Kopplung, den es auf diesem Rechner nicht zu messen gab? O170 (OPL-170): immer falsch. Die
    Partner org-linux und org-linux-voll misst die Plattform unter linux und wsl nativ in der Firma (`ausfuehren` über `prueflauf.commit_pruefen`), unter
    macos liefen sie ohnehin lokal. Kein Aufrufer in diesem Modul und im Etappenlauf fragt sie mehr; sie bleibt nur, damit ein älterer Aufrufer nicht bricht.
    Nichts ist gelockert: Ohne grünes Ergebnis der Partner zählt der gekoppelte Lauf weiter nicht."""
    return False


def _partner_lage(db, produkt, commit):
    """U13bb: [(Partner, jüngstes volles Ergebnis oder None)] je Partner aus `kopplung()` an diesem Commit."""
    return [(p, _voll_gemessen(db, produkt, commit, p)) for p in kopplung()]


def _partner_rot(lage):
    return next(((p, r) for p, r in lage if r is not None and r["zustand"] != "gruen"), None)


def gekoppelt(db, produkt, commit, ergebnis):
    """S-749 (F-214): Was ein Ergebnis für Bericht und Zustimmung zählt. Ein grüner Container-Lauf (`image_digest`) zählt nur zusammen mit dem Mac-Rest am
    selben Commit: ohne dessen Ergebnis None (ausstehend), ist der Mac-Rest nicht grün, rot mit `mac_rest_rot` und dessen Kennung. Alles andere zählt, wie es
    ist; ein roter Container-Lauf ist auch ohne Mac-Rest rot. U13bb (F3): Die Partner kommen aus `kopplung()`; unter linux und wsl sind es org-linux und
    org-linux-voll (ein roter macht ihn rot mit `org_linux_rot` oder `org_linux_voll_rot`, fehlt einer, ist er ausstehend)."""
    if ergebnis is None or ergebnis["zustand"] != "gruen" or not ergebnis["image_digest"]:
        return ergebnis
    lage = _partner_lage(db, produkt, commit)
    rot = _partner_rot(lage)
    if rot is not None:
        return {"id": rot[1]["id"], "zustand": "rot", "grund": KOPPLUNG_ROT[rot[0]], "image_digest": ""}
    return None if any(r is None for _, r in lage) else ergebnis


def _fehlende_partner(db, produkt, commit):
    """U13bb: die Läufe der Partner ohne Ergebnis an diesem Commit, in der Form der Pläne [(produkt, commit, prüfung, [])]."""
    return [(produkt, commit, p, []) for p, r in _partner_lage(db, produkt, commit) if r is None]


def mac_rest_rot(db, produkt, commit, pid, definition):
    """S-749: Die Kennung des roten Mac-Rests, wenn es an diesem Commit einen grünen Container-Lauf der Prüfung gibt, sonst None (`zustimmung`). U13bb: des
    ersten roten Partners aus `kopplung()`."""
    if db.execute("SELECT 1 FROM messlaeufe WHERE produkt = ? AND commit_hash = ? AND pruefung = ? AND zustand = 'gruen' AND auswahl = '' AND vergleich = '' "
                  "AND image_digest != '' AND definition = ?", (produkt, commit, pid, definition)).fetchone() is None:
        return None
    rot = _partner_rot(_partner_lage(db, produkt, commit))
    return rot[1]["id"] if rot else None


def _mac_rest_sichern(db, zeile):
    """S-749: Die Plattform fordert zum grünen Container-Lauf die Partner der Kopplung am selben Commit an (`_partner_sichern`). Liefert wie bisher die
    Kennung des ersten neuen Laufs (unter macos der Mac-Rest) oder None; alle neuen Läufe nennt `_partner_sichern`."""
    return next(iter(_partner_sichern(db, zeile).values()), None)


def _partner_sichern(db, zeile):
    """S-749: Die Plattform fordert zum grünen Container-Lauf die Partner der Kopplung (`kopplung()`, unter macos der Mac-Rest) am selben Commit an, für
    dieselbe Story und denselben Anfordernden: je Partner genau einen Lauf, außer es gibt schon ein volles Ergebnis (grün oder rot) oder einen offenen Lauf
    der Story an diesem Commit. Liefert {Partner: Kennung des neuen Laufs}, leer ohne neuen Lauf. O170 (OPL-170): auch unter linux und wsl, für org-linux
    und org-linux-voll; die Plattform misst sie nativ in der Firma (vorher U13bb: nicht angefordert). Gleichzeitig laufen davon nie mehr als die Slots
    (`slots`, `messlauf_slots`) und das Kern-Budget erlauben."""
    eintrag = {"id": zeile["story"], "runde": zeile["runde"], "team": zeile["team"]}
    neu = {}
    for pid in kopplung():
        if _partner_da(db, zeile["story"], zeile["produkt"], zeile["commit_hash"], pid):  # O170r: dieselbe Prüfstelle wie `_nachmessen`
            continue
        neu[pid] = _anlegen(db, eintrag, zeile["angefordert_von"], zeile["produkt"], zeile["commit_hash"], pid, [], messplan=True)["id"]
    return neu


def _partner_da(db, story, produkt, commit, pid):
    """O170r (k1, k2): die eine Prüfstelle für `_partner_sichern` und `_nachmessen`, ob für den Partner `pid` der Kopplung an diesem Commit schon etwas
    besteht: ein volles Ergebnis, grün oder rot (`_voll_gemessen`, gleich von welcher Story; ein Lauf mit `fehler` ohne Ergebnis zählt nicht), oder ein
    offener voller Lauf der Story (Zustand aus OFFEN, ohne Vergleich, ohne Auswahl). Dann legt die Plattform keinen Lauf an: Nach einem roten vollen
    Ergebnis entsteht am Commit kein neuer Lauf von selbst, ein Neulauf bleibt `fortsetzen` vorbehalten. Eine offene Teilmessung (Auswahl) ersetzt den
    vollen Lauf nie, ein offener Vergleichslauf auch nicht (S-770)."""
    if _voll_gemessen(db, produkt, commit, pid) is not None:
        return True
    return db.execute(f"SELECT 1 FROM messlaeufe WHERE story = ? AND produkt = ? AND commit_hash = ? AND pruefung = ? AND vergleich = '' AND auswahl = '' "
                      f"AND zustand IN ({', '.join('?' * len(OFFEN))})", (story, produkt, commit, pid, *OFFEN)).fetchone() is not None


def _kopplung(db, zeile):
    """S-749: {"mac_rest": {stand, id}} an einem grünen Container-Lauf, für die Anzeige; sonst {}. U13bb: unter linux und wsl
    {"org_linux_voll": {stand, laeufe: {Prüfung: ML-n oder ''}}}."""
    if not zeile["image_digest"] or zeile["zustand"] != "gruen" or zeile["vergleich"] or _auswahl_lesen(zeile):  # S-793: Teilmessung ohne Mac-Rest
        return {}
    lage = _partner_lage(db, zeile["produkt"], zeile["commit_hash"])
    rot = _partner_rot(lage)
    stand = "rot" if rot else "ausstehend" if any(r is None for _, r in lage) else "gruen"
    partner = tuple(p for p, _ in lage)
    if partner == (MAC_REST,):
        rest = lage[0][1]
        return {"mac_rest": {"stand": stand, "id": rest["id"] if rest else ""}}
    return {KOPPLUNG_ANZEIGE.get(partner, "kopplung"): {"stand": stand, "laeufe": {p: r["id"] if r else "" for p, r in lage}}}


def vollmessung_plan(story, baeume, m):
    """[(produkt, commit, prüfung, [])]: jede Pflicht-Suite (`vor_zustimmung`) voll, für jeden Arbeitsbaum der Story mit Commit in einem Produkt mit
    Pflicht-Suiten. Nacharbeit zu S-652 (blinde Prüfung): Das Tor hängt nicht an der Testkarte und nicht daran, ob die Story im Produkt Dateien ändert.
    Vorgabe „Messzeit senken“, Inhalt 2, und k1 (b) kennen keine Ausnahme: „am berichteten Commit alle Pflicht-Suiten voll gemessen und grün“, und
    berichtet ist der Commit jedes Arbeitsbaums (`integration.festhalten`). Die Testkarte bestimmt nur die Auswahl vor dem Bericht (`messplan`). Eine volle
    grüne Messung desselben Commits zählt, gleich welche Story sie angefordert hat (`_voll_gemessen`). S-824 (F-231:k1): Gemessen wird weiter alles; ein
    roter Lauf einer Suite außerhalb der Auswahl der Story blockiert den Bericht nicht (`vollmessung_plan_auswahl`, `bericht_rot`). Die Zustimmung
    verlangt unverändert jede Pflicht-Suite grün.
    Ruft git auf, also außerhalb einer Transaktion; ein unlesbarer Messplan verweigert wie bisher `messplan_unlesbar`."""
    return vollmessung_plan_auswahl(story, baeume, m)[0]


def vollmessung_plan_auswahl(story, baeume, m):
    """S-824 (F-231:k1, BF-435): (Plan wie `vollmessung_plan`, Auswahl der Story). Gemessen wird weiter jede Pflicht-Suite voll; die Auswahl sagt nur,
    welche roten Läufe den Bericht blockieren (`bericht_rot`). Auswahl je Arbeitsbaum: die Pflicht-Suiten mit mindestens einem Lauf im Messplan der Story
    (`messplan_je_produkt`, dieselbe Auswahl wie vor dem Bericht in `_wunsch`). Fail-closed: Hat das Produkt keinen Messplan, steht er auf einem anderen
    Commit oder nennt er keine Pflicht-Suite, gehört jede Pflicht-Suite des Produkts zur Auswahl. Ruft git auf, also außerhalb einer Transaktion."""
    suiten = prueflauf.vor_zustimmung(m)
    plaene = {p["produkt"]: p for p in messplan_je_produkt(story, baeume, m)}
    plan, auswahl = [], set()
    for baum in baeume:
        if not baum.get("commit"):
            continue
        alle = list(suiten.get(baum["produkt"]) or [])
        plan += [(baum["produkt"], baum["commit"], pid, []) for pid in alle]
        mp = plaene.get(baum["produkt"])
        teil = {lauf[2] for lauf in mp["laeufe"]} & set(alle) if mp and mp["commit"] == baum["commit"] else set()
        auswahl |= teil or set(alle)
    return plan, sorted(auswahl)


def _voll_gemessen(db, produkt, commit, pid):
    """Das jüngste Ergebnis einer vollen, selbst gemessenen Messung an genau diesem Commit (keine Auswahl, keine Übernahme), sonst None. Infrastruktur ist
    kein Ergebnis. S-824: ein Zeitlimit mit Lastnachweis einmal auch nicht (`_last_neumessung`), dann fehlt der Lauf und die Plattform misst neu."""
    filter_sql = "produkt = ? AND commit_hash = ? AND pruefung = ? AND auswahl = '' AND ursprung = '' AND vergleich = ''"
    werte = (produkt, commit, pid)
    for zeile in db.execute(f"SELECT * FROM messlaeufe WHERE {filter_sql} AND zustand IN ('gruen', 'rot', 'fehler') ORDER BY rowid DESC", werte):
        if zeile["zustand"] == "fehler" and zeile["grund"] in OHNE_ERGEBNIS | COMMIT_INFRA:
            continue
        if _last_neumessung(db, zeile, filter_sql, werte):
            continue
        return {k: zeile[k] for k in _ERGEBNIS_FELDER}
    return None


def bericht_rot(lage, plan, auswahl=None):
    """S-824 (F-231:k1): Die roten Läufe aus `vollmessung_stand`, die den Bericht blockieren (`prueflauf.bericht_blockiert`): nur Suiten aus der Auswahl der
    Story (`vollmessung_plan_auswahl`, aus dem Messplan). Ohne `auswahl` (None) gilt jede Prüfung des Plans (fail-closed). Eine Auswahl, die keine Prüfung
    des Plans trifft, gilt ebenso nicht (fail-closed). Ein Lauf mit Lastnachweis steht hier nur, wenn die Neumessung schon verbraucht ist; er blockiert."""
    im_plan = {pid for _, _, pid, _ in plan}
    gewaehlt = set(auswahl or ()) & im_plan
    if auswahl is None or not gewaehlt:
        gewaehlt = im_plan
    return [r for r in lage["rot"] if prueflauf.bericht_blockiert(r["pruefung"], r["zustand"], sorted(gewaehlt), r.get("ursache", ""))]


def _vormerkung_plan(merk):
    """S-824: Plan und Auswahl aus einer Vormerkung. Ein Eintrag ist [produkt, commit, prüfung] oder mit S-824 [produkt, commit, prüfung, in_auswahl].
    Ein Eintrag ohne Angabe (Bestand) gehört zur Auswahl (fail-closed)."""
    plan, auswahl = [], set()
    for lauf in json.loads(merk["plan"]):
        produkt, commit, pid = lauf[:3]
        plan.append((produkt, commit, pid, []))
        if len(lauf) < 4 or lauf[3] is not False:
            auswahl.add(pid)
    return plan, sorted(auswahl)


def vollmessung_stand(db, plan):
    """Wie `messplan_stand`, für die Vollmessung beim Bericht: {"fehlt": [...], "rot": [...], "gruen": [ML-n]}. Eine übernommene Zeile (S-707) zählt nicht.
    S-749: Fehlt zu einem grünen Container-Lauf der Mac-Rest, fehlt dieser (nicht die Suite); ist er rot, ist die Suite rot (`gekoppelt`).
    U13ba: Unter linux und wsl entfällt die Kopplung (`mac_rest_gekoppelt`)."""
    fehlt, rot, gruen = [], [], []
    for produkt, commit, pid, _ in plan:
        gemessen = _voll_gemessen(db, produkt, commit, pid)
        schon = gekoppelt(db, produkt, commit, gemessen)
        if schon is None:
            for lauf in ([(produkt, commit, pid, [])] if gemessen is None else _fehlende_partner(db, produkt, commit)):  # U13bb: je fehlender Partner
                if lauf not in fehlt:
                    fehlt.append(lauf)
        elif schon["zustand"] != "gruen":
            rot.append({"id": schon["id"], "pruefung": pid, "zustand": schon["zustand"], "ursache": schon["grund"]})
        else:
            gruen.append(schon["id"])
    return {"fehlt": fehlt, "rot": rot, "gruen": gruen}


def _partner_am_merge(suiten, produkt, commit):
    """S-1333 (F-322): Am Merge-Commit des Produkts organisation gehören unter linux und wsl beide Partner (org-linux, org-linux-voll) zum Plan, in der Form
    [(produkt, commit, prüfung, [])], auch wenn keine Suite im Container oder auf einem Messrechner läuft. Anderes Produkt, ohne Pflicht-Suiten oder an den
    Mac-Rest gekoppelt: nichts (dort gilt wie bisher nur `gekoppelt`)."""
    return [(produkt, commit, pid, []) for pid in _partner_linux(produkt)] if suiten.get(produkt) else []


def _partner_linux(produkt):
    """S-1333: die Partner, die das Messtor für dieses Produkt auch ohne Container-Lauf verlangt: im Produkt organisation unter linux und wsl beide, sonst ()."""
    import zustimmung  # spät, wie in `ausfuehren`
    return LINUX_PARTNER if produkt == zustimmung.ORG_PRODUKT and kopplung() == LINUX_PARTNER else ()


def pflicht_am_buendel(m, produkt):
    """S-1728 (k1): die Suiten, die am abgenommenen Commit eines Bündels grün sein müssen: `vor_zustimmung`, im Produkt organisation immer auch org-linux und
    org-linux-voll, auf jedem Rechner (fail-closed)."""
    import zustimmung  # spät, wie in `ausfuehren`
    suiten = list(prueflauf.vor_zustimmung(m).get(produkt) or [])
    if produkt == zustimmung.ORG_PRODUKT:
        suiten += [p for p in LINUX_PARTNER if p not in suiten]
    return suiten


def nach_einarbeiten(db, m, eintrag, staende):
    """S-471 (A-k23 Teil 3, T-92): Die Plattform hat den Hauptzweig eingearbeitet (`integration.einarbeiten`) und misst neu: je Produkt mit Pflicht-Suiten
    (`vor_zustimmung`) jede Suite voll am Merge-Commit, in derselben Transaktion. Angefordert für den T-PO des Teams, er nimmt ab; der Umsetzer hat nichts zu
    tun. Was an diesem Commit schon voll gemessen ist, misst sie nicht noch einmal. Liefert die angeforderten Läufe.
    S-1333: Die Partner der Kopplung fordert sie im selben Schritt an (`_partner_am_merge`), nicht erst nach einem grünen Container-Lauf."""
    suiten = prueflauf.vor_zustimmung(m)
    plan = [(s["produkt"], s["nach"], pid, []) for s in staende for pid in suiten.get(s["produkt"]) or []]
    plan += [lauf for s in staende for lauf in _partner_am_merge(suiten, s["produkt"], s["nach"])]
    return _nachmessen(db, m, eintrag, [lauf[:3] for lauf in vollmessung_stand(db, plan)["fehlt"]])


def _nachmessen(db, m, eintrag, fehlt):
    """Für den T-PO des Teams, ohne (aktiven) T-PO für den Stab. O170: auch die Partner der Kopplung (U13bd hatte org-linux und org-linux-voll unter linux
    und wsl über `partner_ohne_ort` ausgelassen); die Plattform misst sie nativ in der Firma. O170r (k1): Für einen Partner aus `kopplung()` legt sie
    keinen Lauf an, wenn die Prüfstelle `_partner_da` (dieselbe wie in `_partner_sichern`) am Commit schon einen offenen vollen Lauf der Story oder ein
    volles Ergebnis findet; so entsteht je Durchgang kein weiterer Lauf (vorher je Aufruf von `nach_einarbeiten` ein neuer, ML-4, ML-5, …)."""
    po = m["teams"].get(eintrag["team"], {}).get("po_agent")
    if not po or po not in m["agents"] or m["agents"][po].get("status") == "archiviert":
        po = kern.STAB_AGENT
    partner = kopplung()
    # der Reihe nach in derselben Transaktion: Ein Partner, der in `fehlt` zweimal steht, sieht den eben angelegten Lauf
    return [_anlegen(db, eintrag, po, produkt, commit, pid, [], messplan=True) for produkt, commit, pid in fehlt
            if pid not in partner or not _partner_da(db, eintrag["id"], produkt, commit, pid)]


def _ohne_ergebnis(db, story, produkt, commit, pid):
    """Die Enden der vollen Läufe der Story an diesem Commit, die ohne Ergebnis blieben, das älteste zuerst."""
    grund = sorted(OHNE_ERGEBNIS | COMMIT_INFRA)
    return [z["beendet"] for z in db.execute("SELECT beendet FROM messlaeufe WHERE story = ? AND produkt = ? AND commit_hash = ? AND pruefung = ? AND auswahl = '' AND vergleich = '' "
                                             f"AND zustand = 'fehler' AND grund IN ({', '.join('?' * len(grund))}) ORDER BY rowid",
                                             (story, produkt, commit, pid, *grund))]


def nachmessungen_nachholen(m):
    """S-471 (A-k23: kein Agent muss neu anstoßen): je Durchgang des Takts. Fehlt an einer berichteten Story nach dem Einarbeiten das Ergebnis einer
    Pflicht-Suite (ohne Ergebnis beendet, eine Suite kam hinzu, vor der Regel nur eine Suite gemessen) oder, S-1333, am berichteten Commit auch ohne
    Einarbeitung ein Partner der Kopplung, misst die Plattform das selbst: sofort bis zu
    `prueflauf.ROT_MAX` Läufe ohne Ergebnis am selben Commit, danach einmal je Kalendertag, wie der Etappenlauf. Unter STOP und unter Merge-Stopp nichts (dort
    wird nach Grün ohnehin neu eingearbeitet). Ohne Modell und ohne git. Liefert die Kennungen der angeforderten Läufe."""
    if kern.stop_aktiv():
        return []
    import etappenlauf  # spät: etappenlauf kennt diese Datei
    neu = []
    with kern.transaktion() as db:
        for zeile in db.execute("SELECT * FROM eintraege e WHERE ebene = 'story' AND bericht_fertig = 1 "
                                f"AND status IN ({', '.join('?' * len(mergequeue.STUFEN))}) ORDER BY rowid", mergequeue.STUFEN).fetchall():
            eintrag = dict(zeile)
            lage, fehlt = nachmessung_stand(db, m, eintrag) or ("", None)
            if lage != "fehlt":
                continue
            staende = {z["produkt"]: z["commit_hash"] for z in db.execute("SELECT produkt, commit_hash FROM berichtsstaende WHERE story = ? AND runde = ?",
                                                                          (eintrag["id"], eintrag["runde"]))}
            if etappenlauf.gestoppt(db, eintrag, staende):
                continue
            jetzt = []
            for f in fehlt:
                lauf = (f["produkt"], staende[f["produkt"]], f["pruefung"])
                enden = _ohne_ergebnis(db, eintrag["id"], *lauf)
                if len(enden) < prueflauf.ROT_MAX or (enden[-1] or "")[:10] < kern.jetzt_iso()[:10]:
                    jetzt.append(lauf)
            neu += [z["id"] for z in _nachmessen(db, m, eintrag, jetzt)]
    return neu


def nachmessung_wartet_seit(db, eintrag, fehlt):
    """Is-alive: Zeitpunkt, von dem an die fehlende Nachmessung auffallen darf (`nachmessungen_nachholen`): das letzte Ende ohne Ergebnis, nach ROT_MAX am selben Tag
    der Beginn des nächsten; ohne Lauf der berichtete Stand."""
    zeiten = []
    for f in fehlt:
        stand = db.execute("SELECT commit_hash, ts FROM berichtsstaende WHERE story = ? AND runde = ? AND produkt = ?",
                           (eintrag["id"], eintrag["runde"], f["produkt"])).fetchone()
        enden = [z for z in _ohne_ergebnis(db, eintrag["id"], f["produkt"], stand["commit_hash"], f["pruefung"]) if z]
        zeiten.append(kern.zeit_lesen(stand["ts"] if not enden else kern.naechster_tag(enden[-1]) if len(enden) >= prueflauf.ROT_MAX else enden[-1]))
    return min(zeiten)


def nachmessung_offen(db, eintrag):
    """S-471: Kennung eines offenen vollen Laufs am berichteten Commit einer Einarbeitung der laufenden Runde, sonst None. Der Takt weckt so lange weder
    Prüfungen noch Abnahme (sie verweigerten `messlauf_offen` und verbrauchten Versuche)."""
    zeile = db.execute("SELECT l.id FROM messlaeufe l JOIN berichtsstaende b ON b.story = l.story AND b.produkt = l.produkt AND b.commit_hash = l.commit_hash "
                       "JOIN einarbeitungen i ON i.story = b.story AND i.runde = b.runde AND i.nach_commit = b.commit_hash "
                       f"WHERE l.story = ? AND b.runde = ? AND l.auswahl = '' AND l.vergleich = '' AND l.zustand IN ({', '.join('?' * len(OFFEN))}) ORDER BY l.rowid LIMIT 1",
                       (eintrag["id"], eintrag["runde"], *OFFEN)).fetchone()
    if zeile:
        return zeile["id"]
    # S-1333: offene Partner zählen auch ohne Einarbeitung
    for z in db.execute("SELECT l.id, l.produkt, l.pruefung FROM messlaeufe l "
                        "JOIN berichtsstaende b ON b.story = l.story AND b.produkt = l.produkt AND b.commit_hash = l.commit_hash "
                        f"WHERE l.story = ? AND b.runde = ? AND l.auswahl = '' AND l.vergleich = '' AND l.zustand IN ({', '.join('?' * len(OFFEN))}) ORDER BY l.rowid",
                        (eintrag["id"], eintrag["runde"], *OFFEN)).fetchall():
        if z["pruefung"] in _partner_linux(z["produkt"]):
            return z["id"]
    return None


def nachmessung_stand(db, m, eintrag):
    """S-471: ("offen", ML-n), ("rot", [Läufe]), ("fehlt", [(Produkt, Prüfung)]) oder None. Für die Pflicht-Suiten zählen nur Commits einer Einarbeitung der
    laufenden Runde, an denen die Story einen vollen Lauf hat: Eine Einarbeitung von vor dieser Regel bleibt prüfbar und abnehmbar. S-1333: Die Partner der
    Kopplung (`_partner_am_merge`) gehören an jedem berichteten Commit der Runde mit vollem Lauf dazu, mit oder ohne Einarbeitung. Was fehlt, misst die
    Plattform selbst (`nachmessungen_nachholen`). Eine Übernahme (S-707) zählt, wie beim Messplan. Infrastruktur ist kein Ergebnis, der Lauf fehlt dann."""
    offen = nachmessung_offen(db, eintrag)
    if offen:
        return "offen", offen
    suiten, plan = prueflauf.vor_zustimmung(m), []
    for z in db.execute("SELECT b.produkt, b.commit_hash FROM berichtsstaende b WHERE b.story = ? AND b.runde = ? "
                        "AND EXISTS (SELECT 1 FROM einarbeitungen i WHERE i.story = b.story AND i.runde = b.runde AND i.nach_commit = b.commit_hash) "
                        "AND EXISTS (SELECT 1 FROM messlaeufe l WHERE l.story = b.story AND l.commit_hash = b.commit_hash AND l.produkt = b.produkt AND l.auswahl = '' AND l.vergleich = '') "
                        "ORDER BY b.produkt", (eintrag["id"], eintrag["runde"])).fetchall():
        plan += [(z["produkt"], z["commit_hash"], pid, []) for pid in suiten.get(z["produkt"]) or []]
    # S-1333 (BF-705): das Tor verlangt immer beide Partner, auch wenn main schon beim Bericht im Zweig war und nichts eingearbeitet wurde
    for z in db.execute("SELECT b.produkt, b.commit_hash FROM berichtsstaende b WHERE b.story = ? AND b.runde = ? "
                        "AND EXISTS (SELECT 1 FROM messlaeufe l WHERE l.commit_hash = b.commit_hash AND l.produkt = b.produkt AND l.auswahl = '' AND l.vergleich = '') "
                        "ORDER BY b.produkt", (eintrag["id"], eintrag["runde"])).fetchall():
        plan += _partner_am_merge(suiten, z["produkt"], z["commit_hash"])
    stand = messplan_stand(db, plan)
    if stand["rot"]:
        return "rot", stand["rot"]
    return ("fehlt", [{"produkt": p, "pruefung": pid} for p, _, pid, _ in stand["fehlt"]]) if stand["fehlt"] else None


def nachmessung_tor(db, m, eintrag):
    """S-471 (A-k24 Teil 3): Vor Teamprüfung, Außenprüfung und Abnahme ist jede Pflicht-Suite, die die Plattform nach dem Einarbeiten neu messen ließ, am
    berichteten Commit grün, und S-1333: ebenso jeder Partner der Kopplung, auch ohne Einarbeitung (`nachmessung_stand`); sonst `nachmessung_rot` oder, wenn der Lauf ohne Ergebnis endete (Infrastruktur), `nachmessung_fehlt`."""
    lage, was = nachmessung_stand(db, m, eintrag) or ("", None)
    if lage == "offen":
        raise kern.Verweigert("messlauf_offen", id=was, ersatz="Der Messlauf nach dem Einarbeiten läuft noch.")
    if lage == "rot":
        raise kern.Verweigert("nachmessung_rot", laeufe=was, ersatz="Am berichteten Stand ist eine Pflicht-Suite oder ein Partner der Kopplung rot (`messlaeufe`): Der Takt gibt zurück.")
    if lage == "fehlt":
        raise kern.Verweigert("nachmessung_fehlt", fehlt=was,
                              ersatz="Am berichteten Stand fehlt das Ergebnis einer Pflicht-Suite oder eines Partners der Kopplung. Die Plattform misst selbst neu.")


def vormerkung(db, story):
    zeile = db.execute("SELECT * FROM bericht_vormerkungen WHERE story = ?", (story,)).fetchone()
    return dict(zeile) if zeile else None


def bericht_vormerken(db, eintrag, wer, fence, zusammenfassung, belege, plan, laeufe, entscheidung=None, schritt="", auswahl=None):
    """In der Transaktion von `backlog.bericht_abgeben`: Der fertige Bericht wartet auf die Vollmessung, die die Plattform eben angefordert hat. Je Story
    eine Vormerkung; `plan` nennt, was am Commit voll und grün gemessen sein muss. S-824: `auswahl` (Auswahl der Story) steht je Eintrag als viertes
    Feld; ohne Auswahl (None) gehört jede Prüfung dazu (fail-closed)."""
    drin = None if auswahl is None else set(auswahl)
    db.execute("INSERT OR REPLACE INTO bericht_vormerkungen (story, runde, agent, instanz, fence, zusammenfassung, belege, plan, entscheidung, ts, schritt) "
               "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
               (eintrag["id"], eintrag["runde"], wer, eintrag["claim_instanz"], fence, zusammenfassung, json.dumps(belege or [], ensure_ascii=False),
                json.dumps([[*lauf[:3], drin is None or lauf[2] in drin] for lauf in plan]), entscheidung or "", kern.jetzt_iso(), schritt))
    kern.nachweis("messlauf.bericht_vorgemerkt", {"story": eintrag["id"], "runde": eintrag["runde"], "agent": wer, "fence": fence,
                                                  "stand": {produkt: commit for produkt, commit, _ in (lauf[:3] for lauf in plan)},
                                                  "laeufe": [lauf["id"] for lauf in laeufe], **({"entscheidung": entscheidung} if entscheidung else {})}, db=db)


def _vormerkung_passt(merk, eintrag):
    """S-717: Gehört die Vormerkung noch zum Claim der Story? Status gezogen oder in_arbeit, Bericht nicht fertig, Agent, Fence und Runde wie bei der Abgabe.
    Die Frist des Claims zählt hier nicht: Er war bei der Abgabe gültig (`bericht_abgeben`), und wer danach neu zieht, erhöht den Fence."""
    return (eintrag["status"] in CLAIM_STATUS and not eintrag["bericht_fertig"]
            and (eintrag["claim_agent"], eintrag["fence"], eintrag["runde"]) == (merk["agent"], merk["fence"], merk["runde"]))


def vormerkung_traegt(db, eintrag):
    """S-717: Kann die Vormerkung zum Claim dieser Story noch angenommen werden? Sie passt (`_vormerkung_passt`), kein Lauf ihres Plans ist rot, und jede
    noch fehlende Messung hat einen offenen vollen Lauf der Story. Auch wahr, solange alles grün ist und die Annahme noch aussteht. Dann vergibt der Takt
    die Story nicht neu, und das Ende eines Laufs weckt den Umsetzer nicht, auch wenn der Claim abgelaufen ist. Commit und Arbeitsbäume prüft erst die
    Annahme (sie ruft git auf)."""
    merk = vormerkung(db, eintrag["id"])
    if merk is None or not _vormerkung_passt(merk, eintrag):
        return False
    plan, auswahl = _vormerkung_plan(merk)
    lage = vollmessung_stand(db, plan)
    if bericht_rot(lage, plan, auswahl):  # S-824
        return False
    return all(db.execute("SELECT 1 FROM messlaeufe WHERE story = ? AND produkt = ? AND commit_hash = ? AND pruefung = ? AND auswahl = '' AND vergleich = '' "
                          f"AND zustand IN ({', '.join('?' * len(OFFEN))})", (eintrag["id"], produkt, commit, pid, *OFFEN)).fetchone()
               for produkt, commit, pid, _ in lage["fehlt"])


def vormerkungen_nachholen():
    """S-717, für den Takt: Jede Vormerkung ohne offenen Lauf ihrer Story wird angenommen oder verworfen (`bericht_nach_vollmessung`). Sie bleibt so stehen,
    wenn die Annahme nach dem letzten Lauf verweigert wurde oder ausblieb; weil der Takt die Story dann nicht neu vergibt, holt er die Annahme nach."""
    with kern.lesen() as db:
        stories = [z["story"] for z in db.execute("SELECT story FROM bericht_vormerkungen ORDER BY story")]
    for story in stories:
        try:
            bericht_nach_vollmessung(story)
        except kern.Verweigert:  # wie in `ausfuehren`: Die Vormerkung bleibt stehen, der nächste Durchgang versucht es wieder
            pass


def vormerkung_loeschen(db, story, grund="", akteur="takt"):
    """Entfernt die Vormerkung der Story. Mit `grund` ist sie verworfen und steht in der Kette; ohne Grund hat `backlog.bericht_abgeben` den Bericht dieser
    Vormerkung selbst gespeichert. `akteur`: der Takt nach dem Ende eines Messlaufs; None, wenn der Berichtende selbst handelt (`bericht_abgeben` an einer
    Vormerkung, die nicht zu seiner Abgabe passt). Liefert, ob es eine gab."""
    zeile = vormerkung(db, story)
    if zeile is None:
        return False
    db.execute("DELETE FROM bericht_vormerkungen WHERE story = ?", (story,))
    if grund:
        kern.nachweis("messlauf.bericht_vormerkung_verworfen", {"story": story, "runde": zeile["runde"], "agent": zeile["agent"], "fence": zeile["fence"],
                                                                "grund": grund}, akteur=akteur, db=db)
    return True


def vormerkung_bei_commit(db, story):
    """Für `werkstatt.commit_erstellen`, in dessen Transaktion: „Ein neuer Commit verwirft die laufende Vollmessung.“ Die Vormerkung fällt weg, und jeder
    offene Lauf ohne Auswahl der Story endet als fehler `abgeloest` (kein Ergebnis über den Commit; ein laufender Prozess bricht über `prueflauf.ABBRUCH`
    ab). Ohne Vormerkung ändert sich nichts."""
    if vormerkung(db, story) is None:
        return []
    offen = [dict(z) for z in db.execute(f"SELECT * FROM messlaeufe WHERE story = ? AND auswahl = '' AND vergleich = '' AND zustand IN ({', '.join('?' * len(OFFEN))}) "
                                         "ORDER BY rowid", (story, *OFFEN))]
    for zeile in offen:
        db.execute("UPDATE messlaeufe SET zustand = 'fehler', grund = ?, beendet = ? WHERE id = ?", (ABGELOEST, kern.jetzt_iso(), zeile["id"]))
        _ende_ablegen(db, zeile, "fehler", ABGELOEST)
    db.execute("DELETE FROM bericht_vormerkungen WHERE story = ?", (story,))
    kern.nachweis("messlauf.vollmessung_verworfen", {"story": story, "grund": VERWORFEN_COMMIT, "laeufe": [z["id"] for z in offen]}, db=db)
    return [z["id"] for z in offen]


def bericht_nach_vollmessung(story):
    """Nach dem Ende eines Messlaufs (`ausfuehren`), idempotent: Hat die Story eine Vormerkung und keinen offenen Lauf mehr, nimmt die Plattform den Bericht
    an oder verwirft die Vormerkung. Angenommen wird nur, wenn Status, Claim, Fence und Runde dieselben sind wie bei der Abgabe (S-717: auch wenn die Frist
    des Claims inzwischen um ist, solange niemand neu gezogen hat), jeder Arbeitsbaum gültig
    auf dem vorgemerkten Commit steht, kein Arbeitsbaum in einem Produkt mit Pflicht-Suiten dazugekommen ist (sonst `neuer_commit`) und dort jede
    Pflicht-Suite voll, selbst gemessen und grün ist. Der Bericht entsteht dann wie in
    `backlog.bericht_abgeben`: Zeile in `berichte`, `bericht_fertig`, berichteter Stand, Merge-Queue, Kettenzeile `backlog.bericht_abgeben` (mit
    `vollmessung`). Liefert {"bericht": R-n}, {"verworfen": grund} oder None (nichts zu tun). Ruft git auf, also außerhalb einer Transaktion."""
    import integration  # spät, wie in `messplan`
    import werkstatt  # spät: `werkstatt` importiert dieses Modul
    with kern.lesen() as db:
        if vormerkung(db, story) is None or offen_an(db, story):
            return None
    baeume = prueflauf.koepfe(story)
    kaputt = integration.ungueltig(baeume) or werkstatt.offen(story)  # wie vor der Abgabe: gültiger Arbeitsbaum, keine offene Einarbeitung
    ist = {b["produkt"]: b["commit"] for b in baeume if b.get("commit")}
    m = kern.modell()
    # Nacharbeit zu S-652 (Runde 2): Was `festhalten` gleich als berichteten Stand schreibt, muss der Plan gemessen haben. Ein Arbeitsbaum in einem weiteren
    # Produkt mit Pflicht-Suiten, der nach der Vormerkung entstand, steht nicht im Plan. Ohne `vollmessung_plan`: Das könnte hier `messplan_unlesbar` werfen.
    pflicht = prueflauf.vor_zustimmung(m)
    zu_messen = {(b["produkt"], b["commit"]) for b in baeume if b.get("commit") and pflicht.get(b["produkt"])}
    import eingriff  # spät: `eingriff` importiert planung
    abgleich = eingriff.vor_bericht(story, baeume)  # S-506 (H-6): wie in `bericht_abgeben`
    import einspielsperre  # spät, wie eingriff
    sperre_vorab = einspielsperre.vor_bericht(story, baeume)  # S-719 (E7-h): wie in `bericht_abgeben`, git außerhalb der Transaktion
    with kern.modell_einmal(m):  # S-1789: auch das Verwerfen nach Rot liest das Modell nicht in der Transaktion
        with kern.transaktion() as db:
            merk = vormerkung(db, story)
            if merk is None or offen_an(db, story):
                return None
            eintrag = _eintrag(db, story)
            plan, auswahl = _vormerkung_plan(merk)
            lage = vollmessung_stand(db, plan)
            if not _vormerkung_passt(merk, eintrag):
                grund = VERWORFEN_CLAIM
            elif kaputt or any(ist.get(produkt) != commit for produkt, commit, _, _ in plan):
                grund = VERWORFEN_COMMIT
            elif zu_messen != {(produkt, commit) for produkt, commit, _, _ in plan}:
                grund = VERWORFEN_COMMIT  # ein Arbeitsbaum mit Pflicht-Suiten, den der Plan nicht kennt: Sein Commit wäre ungemessen berichtet
            elif merk["schritt"] and json.loads(merk["schritt"])["stand"] != ist:
                grund = VERWORFEN_COMMIT  # S-445 (H2): Gebunden wird nur, wenn der festgehaltene Stand exakt der der Abgabe ist, auch ohne Pflicht-Suiten
            elif bericht_rot(lage, plan, auswahl):  # S-824
                grund = VERWORFEN_ROT
            elif lage["fehlt"]:
                grund = VERWORFEN_OHNE_ERGEBNIS
            else:
                grund = ""
            if grund:
                vormerkung_loeschen(db, story, grund)
                return {"verworfen": grund}
            kennung, jetzt = kern.neue_id(db, "R"), kern.jetzt_iso()
            db.execute("INSERT INTO berichte VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (kennung, story, eintrag["runde"], merk["agent"], merk["instanz"], merk["fence"], merk["zusammenfassung"], merk["belege"], 1, jetzt))
            db.execute("UPDATE eintraege SET status = 'in_arbeit', bericht_fertig = 1, geaendert = ? WHERE id = ?", (jetzt, story))
            weckregeln.bremse_loesen(db, story)  # S-461: der angenommene Bericht erlaubt das Wecken wieder
            integration.festhalten(db, eintrag, kennung, baeume)
            if merk["schritt"]:  # S-445: Bindung an die neue R-n mit den Daten der Abgabe; eine Vormerkung aus dem Bestand trägt keine und bekommt keine
                import backlog  # spät: `backlog` importiert dieses Modul
                backlog.schritt_binden(db, eintrag, "T-UT", merk["agent"], kennung, json.loads(merk["schritt"]))
            mergequeue.einreihen(db, story, eintrag["runde"])
            mergequeue.fortschreiben(db, m)
            db.execute("DELETE FROM bericht_vormerkungen WHERE story = ?", (story,))
            eingriff.festhalten(db, story, eintrag["runde"], kennung, abgleich, akteur="takt")
            einspielsperre.festhalten(db, story, sperre_vorab)  # S-719
            kern.nachweis("backlog.bericht_abgeben", {"id": story, "bericht": kennung, "fertig": True, "agent": merk["agent"], "vollmessung": lage["gruen"],
                                                      **({"entscheidung": merk["entscheidung"]} if merk["entscheidung"] else {}),
                                                      "stand": {b["produkt"]: b["commit"] for b in baeume if b["commit"]}}, akteur="takt", db=db)
            spur.uebergang(db, story, eintrag["status"], "in_arbeit", "bericht_abgeben")  # RS-12 (S-736): einziges Ereignis von gezogen/in_arbeit nach in_arbeit
    return {"bericht": kennung}


# --- Werkzeuge (Plattform backlog) -------------------------------------------

@kern.werkzeug(
    "Messlauf anfordern (nur T-UT mit gültigem Claim an der Story und T-PO des Teams, nur ein Team, das ein Produkt mit `vor_zustimmung` nennt): Der Takt "
    "misst die Testsuiten aus `vor_zustimmung` auf dem HEAD von `story/<story>` im Arbeitsbaum der Story, in der Sandbox des Prüflaufs, je Durchgang einen Lauf. "
    "pruefung: eine Kennung aus `vor_zustimmung`, leer für alle. Eine Prüfung aus `messlauf_nur_mit_auswahl` (bei organisation org-plattform-pytest) misst "
    "ein Messlauf nur genannt und mit auswahl, sonst pruefung_nur_mit_auswahl. Was nicht committet ist, zählt nicht. Je Commit, Prüfung und Auswahl ein Ergebnis, höchstens "
    "ohne Zähl- und Zeitgrenze. "
    # S-751 (F-214:k8)
    "vergleich (mac oder container): Vergleichslauf der ganzen Suite, auch ein zweiter am selben Commit; nur Architekt oder Plattform, jede andere Rolle "
    "vergleich_nur_plattform_oder_architekt; er zählt nie als Messung. container misst im frischen Container auch bei ausgeschaltetem Schalter "
    "messlauf_container (ohne gültigen Digest messimage_ohne_digest). commit (nur mit vergleich, gleiches Recht): voller Commit-Hash im Produkt statt des "
    "Kopfes der Story. Je Prüfung und Commit läuft dabei nur ein Lauf zugleich: Ist dort einer offen, "
    "verweigert der Vergleich messlauf_offen (Main und Container nacheinander); ein später angelegter normaler Lauf löst den offenen Vergleichslauf als "
    "fehler abgeloest ab. Zählt nie für Tor oder Abnahme; kein Beleg. Für zustimmen zählt nur ein grüner Lauf ohne Auswahl am identischen Commit mit derselben Prüfungsdefinition (Übernahme)."
    # S-749
    " Läuft ein voller Lauf im Container (Produkt organisation), laufen die Listentests (macos_tests, bleibt_auf_dem_mac) dort nicht; die Plattform fordert "
    "dazu den Mac-Rest org-mac-rest am selben Commit an. Ohne dessen Ergebnis ist der Container-Lauf ausstehend, ist er rot, ist die Messung rot. "
    "Unter linux und wsl (U13bb) zählt er stattdessen erst mit grünem org-linux und org-linux-voll am selben Commit; die Plattform misst beide nativ in der Firma. "
    # S-702 (d)
    "Ein offener Lauf an einem Vorfahren des aktuellen Kopfes ist veraltet und sperrt nicht: Er endet als fehler abgeloest, sobald der neue angelegt ist "
    "(zählt nie als Messung oder als rot). "
    # Patch 0.16.3, OPL-53 (Richtung Gruender 2026-11-16: „Ich folge dem Vorschlag“): der Weg für pytest, das es im Lauf nicht gibt.
    "Dies ist auch der Weg für eine Zwischenmessung mit pytest, das es nur in der Prüfumgebung gibt, nicht in deinem Lauf. "
    "Die Pflichtprüfungen laufen ohnehin im Prüflauf nach bericht_abgeben und gelten für die Abnahme; für einen reinen Testlauf keinen Außenschritt messung. "
    # Patch 0.16.3, Teil 2 (OPL-53): Teilmessung.
    f"auswahl (bei Suiten mit python3 -m pytest oder unittest discover, höchstens {prueflauf.AUSWAHL_MAX} Einträge): Testdateien oder Testknoten relativ zum Repo unter dem "
    "Testordner der Suite (bei coaseAI tests/), etwa tests/unit/test_<name>.py, tests/unit/test_<name>.py::test_y oder tests/unit/test_<name>.py::Klasse::test_y; "
    "keine Optionen (nichts mit -, kein -k, kein --deselect), kein absoluter Pfad, kein .., keine Shell-Zeichen; jede Datei muss im gemessenen Commit stehen. "
    "Gemessen wird python3 -m pytest <auswahl> -q -rA in derselben Sandbox und Prüfumgebung; das Ergebnis nennt Zahlen (tests zählt die Ergebnis-Meldungen "
    "von pytest, dazu bestanden, xfail, xpass, abgewaehlt und teiltests_bestanden; rote Unter-Tests zählen bei fehlschlaege) und die Testknoten mit Ergebnis "
    f"(übersprungene als Ort mit Anzahl, höchstens {prueflauf.BEFUND_KNOTEN_MAX}). Je Commit, Prüfung und Auswahl ein Ergebnis; eine Teilmessung zählt als "
    "ein Lauf je Prüfung. "
    # S-431 (G-64, T-100)
    "auswahl bei unittest: auch bei Suiten der Form python3 -m unittest discover -s <ordner> [-t <ordner>] [-p <muster>]; jede Datei liegt direkt im "
    "Startordner und passt zum Muster der Suite, Knoten sind <datei>::<Klasse> oder <datei>::<Klasse>::<test…>. Das Ergebnis nennt Zahlen und die Namen "
    "der roten Tests, keine Testknoten; wie bei der ganzen Suite ist ein Lauf ohne Test oder mit Übersprung rot. Auch hier laufen neue und geänderte "
    "Testdateien der Story mit, die zum Muster passen. "
    # Patch 0.16.5 (OPL-53, Teil 3): neue Testfälle.
    "Neue Tests: Schreib sie in deinem Arbeitsbaum, committe sie und fordere einen Messlauf an. Bei pytest sammelt die Plattform danach mit --collect-only "
    "die Testknoten der geänderten Testdateien auf dem Commit und auf dem merge-base mit dem Hauptzweig des Produkts und zeigt im Ergebnis, ob die neuen Fälle "
    "in der Pflichtsuite gesammelt werden und laufen: neu, neu_aufgenommen und neu_befund mit Grund nicht_gesammelt, uebersprungen, xfail, abgewaehlt oder "
    "nicht_gelaufen, je Datei nicht_sammelbar (pytest konnte sie nicht sammeln, etwa ein ImportError); neu_entfernt zählt Fälle, die der merge-base hat und "
    "der Commit nicht mehr. Bei einer Teilmessung zählt nur, was in der Auswahl liegt; neue Fälle außerhalb heißen nicht_gemessen. Im Suitenlauf misst die "
    "Plattform neue Fälle ohne Einzelergebnis im Rest des Zeitlimits nach (neu_nachmessung); was danach nicht_gemessen bleibt, nennt neu_auswahl mit den "
    "Dateien für eine Teilmessung. Ab dem Merge der Story gehören die aufgenommenen Fälle zum Prüflauf, zu "
    "registrieren ist nichts. Nur ein Hinweis, kein Tor; zählt nicht für Abnahme oder zustimmen. "
    # Z-38 A-k24 Teil 4 (T-98, PL-32 Nr. 4.2)
    "Neu in der Umsetzung: Bei einer Teilmessung mit pytest laufen die neuen und geänderten Testdateien deines Diffs immer mit, auch außerhalb der auswahl "
    "(neu_in_umsetzung, neu_mitgelaufen); ein roter macht den Messlauf rot. Lässt sich der Diff nicht bestimmen, endet die Teilmessung als fehler "
    "neu_unbestimmt. Im Produkt organisation gelten die Prüfungen aus model/platforms.yaml des gemessenen Commits (Positivliste der Präfixe, Sandbox), auch "
    "eine neue Suite aus dessen vor_zustimmung; weicht die Prüfung vom laufenden Modell ab, steht pruefung_aus_commit im Ergebnis, mit messlauf_id auch "
    "pruefung_befehl. "
    # S-707
    "Nachmessen nach Wirkung: Ohne auswahl misst die Plattform an einem neuen Commit nur die Suiten neu, deren Pfade (suiten_pfade) der Diff gegen den letzten "
    "ganz grünen Commit derselben Story berührt; die übrigen stehen sofort grün unter uebernommen mit uebernommen_von (dem gemessenen Lauf). Im Zweifel, etwa "
    "bei Modell, Plattform-Code, Testgerüst oder einem Pfad ohne Suite, wird alles gemessen. Für zustimmen zählt ein übernommener Lauf nie. "
    # S-652 (gestuft messen)
    "Gestuft messen: Ändert die Story ein Produkt mit Testkarte, misst ein Lauf ohne auswahl vor dem fertigen Bericht nur die Auswahl aus dem Messplan der "
    "Story (Testkarte, neue und geänderte Tests, Querschnittssatz), je Suite als Teilmessung; eine genannte pruefung misst nur ihren Teil, eine Prüfung "
    "ohne Teil steht unter uebersprungen mit nicht_in_auswahl. Fehlt für ein geändertes Python-Modul der Eintrag in der Testkarte oder ist der Messplan "
    "nicht lesbar, misst der Lauf die ganzen Suiten und nennt voll_grund. Die volle Messung aller Pflicht-Suiten fordert die Plattform beim fertigen "
    "Bericht selbst an; eine Teilmessung zählt dafür nicht. "
    # OPL-250 (S-1072)
    "wunsch_rechner (MR1, MR2, Main oder Container) mit frist_s (1 bis 3600): Der Lauf wird bis zum Fristablauf an diesem Ort versucht, danach gilt der feste "
    "Rückfall Main; der Stand steht in messlaeufe unter wunsch, die Gegenmessung zeigt anzeige_zustand gegenmessung. "
    # RS-02b
    "Nur mit Schalter geruest_pflicht (ausgeliefert aus): In einem Produkt aus dem Gerüst verweigert der normale Weg einen Kopf, der den Stand von geruest/ "
    "nicht enthält, mit zweig_ohne_geruest (erst einarbeiten_anfordern mit quelle geruest, dann erneut), geruest_nicht_abgeglichen (Gruender holt den Stand: "
    "./firma produkt abgleichen) oder geruest_unbestimmt; der Vergleichsweg bleibt frei.")
@detail.ohne_zitat
def messlauf_anfordern(story: str, pruefung: str = "", auswahl: list = None, vergleich: str = "", commit: str = "", wunsch_rechner: str = "", frist_s: int = 0):
    m = kern.modell()
    wer = kern.ich(m)
    if kern.stop_aktiv():
        raise kern.Verweigert("stop")
    ort_wunsch = ""
    if wunsch_rechner or frist_s:  # OPL-250: Wunsch und Frist gehören zusammen; vor jeder weiteren Arbeit geprüft
        if vergleich or commit:
            raise kern.Verweigert("wunsch_nicht_beim_vergleich")
        ort_wunsch = wunsch_pruefen(wunsch_rechner, frist_s)
    with kern.lesen() as db:  # Erst das Recht, dann der Arbeitsbaum: Wer nicht darf, lässt die Plattform kein Git lesen.
        eintrag = _eintrag(db, story)
    if vergleich or commit:  # S-741: der Vergleichsweg, ein eigener Zweig ohne Entdopplung, Ablösung, Übernahme und Messplan; S-751: eigenes Recht
        _vergleich_recht(eintrag, wer)  # S-771: auch für die Commit-Angabe
        if not vergleich:
            raise kern.Verweigert("commit_nur_mit_vergleich")  # ein normaler Lauf misst nie einen gewählten Commit
        return _vergleich_anfordern(story, eintrag, wer, m, pruefung, auswahl, vergleich, commit)
    _recht(eintrag, wer, m)
    je_produkt, m_wahl = _wahl(story, eintrag, pruefung, m, auswahl)  # Z-38 A-k24 Teil 4: auch eine Prüfung, die nur der Commit führt
    auswahl = _auswahl(auswahl, je_produkt, m_wahl)  # Patch 0.16.3, Teil 2: vor dem Arbeitsbaum, nur aus Werten und Modell
    koepfe = _koepfe(story, je_produkt)
    import integration  # spät (RS-02b): `integration` importiert `backlog` erst in der Prüfung; so lädt dieses Modul weiter ohne beide
    for produkt, commit in koepfe:  # RS-02b: nur mit Schalter geruest_pflicht; der gemessene Commit muss den HEAD von geruest/ enthalten
        integration.geruest_pflicht_pruefen(produkt, kern.home() / "produkte" / produkt, [commit], m=m)
    for produkt, commit in koepfe:  # dann die Dateien im gemessenen Commit
        prueflauf.auswahl_dateien_pruefen(produkt, commit, auswahl)
    wunsch, ausserhalb = _wunsch(story, eintrag, pruefung, auswahl, je_produkt, koepfe, m)  # S-652: vor dem fertigen Bericht nur die Auswahl
    veraltet = _veraltete(story, koepfe)  # S-702 (d)
    vorlage = nachmess_vorlage(story, [w[:4] for w in wunsch], m)  # S-707
    with kern.transaktion() as db:
        eintrag = _eintrag(db, story)  # noch einmal unter der Sperre: Status und Claim können sich geändert haben
        rolle = _recht(eintrag, wer, m)
        if eintrag["claim_agent"] == wer["id"]:
            entscheidungspflicht.rot_verlangen(db, m, wer["id"], story)  # S-402: Reaktion auf einen roten Messlauf
        neu, uebersprungen, alte = [], list(ausserhalb), {}
        for produkt, commit, pid, teil, voll_grund in wunsch:  # S-652: je Prüfung auch mehrere Blöcke einer Auswahl
            fest = _auswahl_json(teil)
            offene = _offene(db, story, produkt, pid)
            offen = next((z["id"] for z in offene if z["id"] not in veraltet), None)
            schon = None if offen else _schon(db, produkt, commit, pid, fest)
            if pruefung and offen:
                raise kern.Verweigert("messlauf_offen", id=offen)
            if pruefung and schon:
                raise _weigerung("schon_gemessen", {k: schon[k] for k in ("id", "zustand", "grund")})
            if offen or schon:
                uebersprungen.append({"pruefung": pid, "produkt": produkt, "grund": "messlauf_offen" if offen else "schon_gemessen", "id": offen or schon["id"]})
                continue
            neu.append((produkt, commit, pid, teil, voll_grund))
            alte[(produkt, pid)] = offene  # ohne `offen` sind das nur veraltete; abgelöst wird nur zusammen mit dem neuen Lauf
        if not neu:
            raise kern.Verweigert("nichts_anzufordern", uebersprungen=uebersprungen)
        angefordert, uebernommen = [], []
        for produkt, commit, pid, teil, voll_grund in neu:
            kopie = None if teil else _uebernehmen(db, m, eintrag, wer["id"], produkt, commit, pid, vorlage.get((produkt, commit, pid)))  # S-707
            lauf = kopie or _anlegen(db, eintrag, wer["id"], produkt, commit, pid, teil, voll_grund=voll_grund)
            abzuloesen = alte.pop((produkt, pid), [])  # mit dem ersten neuen Lauf der Prüfung
            for alt in abzuloesen:
                _abloesen(db, alt, lauf)
            if abzuloesen:
                lauf["abgeloest"] = [z["id"] for z in abzuloesen]
            if ort_wunsch and not kopie:
                lauf["wunsch"] = wunsch_setzen(db, lauf["id"], ort_wunsch, frist_s)
            (uebernommen if kopie else angefordert).append(lauf)
        mergequeue.fortschreiben(db, m)  # S-705: ein angeforderter Pflicht-Messlauf kann die Release-Reservierung auslösen
    # Prüfung zu 054, Befund 4: HINWEIS_UT nur, wenn der Takt auf ihn wartet (nicht nach dem fertigen Bericht); sonst kommt eine Nachricht wie beim T-PO.
    hinweis = HINWEIS_UT if rolle == "ut" and wartet(eintrag, wer["id"]) else HINWEIS_PO
    if not angefordert:
        hinweis = HINWEIS_ALLES_UEBERNOMMEN
    return {"id": (angefordert or uebernommen)[0]["id"], "angefordert": angefordert, "uebersprungen": uebersprungen, "hinweis": hinweis,
            **({"uebernommen": uebernommen} if uebernommen else {})}


VERGLEICH = ("mac", "container")


def _vergleich_commit(commit, je_produkt):
    """S-771: [(produkt, commit)] für einen genannten Commit statt des Kopfes der Story. Nur der volle Hash (`vergleich_commit_ungueltig`), nie ein Zweig oder
    eine Kurzform, und nur ein Commit, der im Repo eines Produkts der Prüfung steht (`vergleich_commit_unbekannt`)."""
    if not isinstance(commit, str) or not prueflauf.COMMIT.fullmatch(commit):
        raise kern.Verweigert("vergleich_commit_ungueltig")
    da = []
    for produkt in sorted(je_produkt):
        art = prueflauf._git(kern.home() / "produkte" / produkt, "cat-file", "-t", commit)
        if art.returncode == 0 and art.stdout.strip() == "commit":
            da.append((produkt, commit))
    if not da:
        raise kern.Verweigert("vergleich_commit_unbekannt", commit=commit)
    return da


def _vergleich_anfordern(story, eintrag, wer, m, pruefung, auswahl, vergleich, commit=""):
    """S-741: Ein Vergleichslauf misst die ganze Suite `pruefung` am Kopf der Story, oder am genannten `commit` (S-771, dann ohne Arbeitsbaum und nur mit einer
    Prüfung des laufenden Modells), entweder auf Main (`mac`) oder im Container (`container`). Er umgeht `_schon`
    ausdrücklich (derselbe Commit darf mehrfach gemessen werden) und steht im Nachweis (`messlauf.angefordert` mit `vergleich`). Er löst nie einen Lauf ab, wird nie
    übernommen und zählt für Bericht, Zustimmung, Messplan und Merge-Queue nie (Spalte `vergleich`, alle Zähl-Abfragen schließen ihn aus). Ein
    Vergleichslauf im Container fällt nie auf Main zurück: Ohne gültigen Digest verweigert die Anforderung. S-771: Den Schalter `messlauf_container`
    braucht er nicht und ändert ihn nicht.
    S-770 (089 Regel 3): Ist an einem Kopf ein Lauf derselben Prüfung offen, gleich welcher, verweigert er `messlauf_offen` und legt nichts an. Umgekehrt löst ihn
    ein normaler Lauf ab (`_anlegen`)."""
    if vergleich not in VERGLEICH:
        raise kern.Verweigert("vergleich_ungueltig", erlaubt=", ".join(VERGLEICH))
    if not pruefung:
        raise kern.Verweigert("vergleich_ohne_pruefung")
    if auswahl:
        raise kern.Verweigert("vergleich_ohne_auswahl")  # nur die ganze Suite lässt sich Mac gegen Container vergleichen
    if vergleich == "container" and not container_bereit(m):
        raise kern.Verweigert("messimage_ohne_digest")
    if commit:
        je_produkt = _messpruefungen(eintrag, pruefung, m)
        koepfe = _vergleich_commit(commit, je_produkt)
    else:
        je_produkt, _ = _wahl(story, eintrag, pruefung, m, None)
        koepfe = _koepfe(story, je_produkt)
    with kern.transaktion() as db:
        eintrag = _eintrag(db, story)
        _vergleich_recht(eintrag, wer)
        wunsch = [(produkt, commit, pid) for produkt, commit in koepfe for pid in je_produkt[produkt]]
        for lauf in wunsch:  # S-770: unter derselben Sperre wie die Anlage, alles oder nichts
            aktiv = _aktive(db, *lauf)
            if aktiv:
                raise kern.Verweigert("messlauf_offen", id=aktiv[0]["id"])
        angefordert = [_anlegen(db, eintrag, wer["id"], *lauf, [], vergleich=vergleich) for lauf in wunsch]
    return {"id": angefordert[0]["id"], "angefordert": [{**a, "vergleich": vergleich} for a in angefordert], "uebersprungen": [],
            "hinweis": "Vergleichslauf: zählt nicht für Bericht und Zustimmung."}


def _befund(zeile, mit_namen):
    try:
        befund = json.loads(zeile["befund"] or "{}")
    except ValueError:
        befund = {}
    return befund if mit_namen else _zahlen(befund)


def _zahlen(befund):
    """Die Zahlen eines Befunds ohne Namen und Knoten; die Zahlen aus ZAHLEN_PYTEST nur, wenn gezählt (pytest, Patch 0.16.3)."""
    return {k: befund[k] for k in ZAHLEN + ZAHLEN_PYTEST + ZAHLEN_NEU if k in befund}


def _kurz(zeile):
    """Eine Zeile ohne Ausgabe, mit Zahlen ohne Namen und mit der Auswahl als Liste."""
    return {**{k: zeile[k] for k in zeile.keys() if k not in ("ausgabe", "befund", *INTERN)}, "befund": _befund(zeile, False), "auswahl": _auswahl_lesen(zeile),
            **_verweis(zeile)}


INTERN = ("ursprung", "umfeld")  # S-707: nach außen nur als `uebernommen_von`


def _verweis(zeile):
    return {"uebernommen_von": zeile["ursprung"]} if zeile["ursprung"] else {}


def _liste(story="", kennung=""):
    with kern.lesen() as db:
        if kennung:
            zeile = db.execute("SELECT * FROM messlaeufe WHERE id = ?", (kennung,)).fetchone() if KENNUNG.fullmatch(kennung) else None
            if zeile is None:
                raise kern.Verweigert("messlauf_unbekannt", id=kennung)
            return {"messlauf": {**{k: zeile[k] for k in zeile.keys() if k not in INTERN}, "befund": _befund(zeile, True), "auswahl": _auswahl_lesen(zeile),
                                 **_verweis(zeile), **_schlussmessung(db, zeile), **_kopplung(db, zeile), **_stichprobe_anzeige(db, zeile), **zwecke(db, zeile["id"]),
                                 **_wunsch_anzeige(db, zeile)}}
        zeilen = db.execute("SELECT * FROM messlaeufe WHERE (? = '' OR story = ?) ORDER BY rowid DESC LIMIT ?", (story, story, LISTE_MAX)).fetchall()
        return {"messlaeufe": [{**_kurz(z), **_schlussmessung(db, z), **_kopplung(db, z), **_stichprobe_anzeige(db, z), **zwecke(db, z["id"]), **_wunsch_anzeige(db, z)} for z in zeilen]}


@kern.werkzeug("Messläufe lesen: ohne Kennung die letzten 50, neueste zuerst, ohne Ausgabe, mit Zahlen (tests, fehlschlaege, fehler, uebersprungen, bei "
               "pytest auch bestanden, xfail, xpass, abgewaehlt und teiltests_bestanden; tests zählt dort die Ergebnis-Meldungen) und der Auswahl (leer: ganze "
               "Suite); story: nur diese Story. messlauf_id: ein Lauf mit Ausgabe (gekürztes Ende), den Namen der roten Tests und bei pytest den Testknoten mit "
               "Ergebnis (knoten; übersprungene als Ort mit anzahl, ein Unter-Test mit teiltest, mehr als "
               f"{prueflauf.BEFUND_KNOTEN_MAX}: knoten_gesamt). Bei pytest seit 0.16.5 auch die neuen Testfälle der Story: in der Liste neu, neu_aufgenommen, "
               "neu_gruende, neu_entfernt und neu_nachmessung (oder neu_hinweis), mit messlauf_id dazu neu_befund (Knoten mit Grund, nicht sammelbare Dateien mit "
               "nicht_sammelbar), neu_nicht_gemessen, neu_auswahl, neu_entfernt_knoten und neu_basis (der merge-base). Für zustimmen zählt ein Messlauf nur als Übernahme (grün, ohne Auswahl, identischer Commit, "
               "dieselbe Prüfungsdefinition).", liest=True)
def messlaeufe(story: str = "", messlauf_id: str = ""):
    kern.ich()
    return _liste(story, messlauf_id)


WERKZEUGE = [messlauf_anfordern, messlaeufe]


# --- Für Backlog und Takt (kein MCP) -----------------------------------------

def an_story(db, story):
    """Für `backlog.lesen`: die Messläufe der Story, ohne Ausgabe und ohne Namen, mit der Auswahl."""
    return [{**_kurz(z), **_schlussmessung(db, z), **_kopplung(db, z), **_stichprobe_anzeige(db, z), **zwecke(db, z["id"])} for z in db.execute("SELECT * FROM messlaeufe WHERE story = ? ORDER BY rowid", (story,)).fetchall()]


def _schlussmessung(db, zeile):
    """S-704: {"nicht_schlussmessung": True}, außer der Lauf misst die ganze Suite am berichteten Stand seiner Runde (nach dem Einarbeiten durch die
    Plattform der Merge-Commit) und dieser enthält den Hauptzweig. Nach der Abnahme zählt nur der berichtete Stand. Ohne Antwort von git: nicht."""
    import integration  # spät: integration kennt über prueflauf diese Datei
    nein = {"nicht_schlussmessung": True}
    stand = db.execute("SELECT b.commit_hash, e.status FROM berichtsstaende b JOIN eintraege e ON e.id = b.story WHERE b.story = ? AND b.runde = ? "
                       "AND b.produkt = ?", (zeile["story"], zeile["runde"], zeile["produkt"])).fetchone()
    if stand is None or zeile["auswahl"] or stand["commit_hash"] != zeile["commit_hash"] or zeile["ursprung"]:  # S-707: übernommen ist nicht gemessen
        return nein
    if zeile["vergleich"]:  # S-741: ein Vergleichslauf ist nie die Schlussmessung
        return nein
    if any(v.get("stand", "gruen") != "gruen" for v in _kopplung(db, zeile).values()):  # S-749: Container-Lauf ohne grünen Partner (U13bb: auch org-linux*)
        return nein
    if stand["status"] == "abgenommen":
        return {}
    try:
        zweig = integration.hauptzweig(zeile["produkt"])
        return {} if zweig and integration._drauf(zeile["produkt"], zweig, zeile["commit_hash"]) else nein
    except kern.Verweigert:
        return nein


def offen_an(db, story):
    """S-406 (A-k23 Teil 1, T-90): Die Sequenz Bau, Bericht, Messung, Prüfung, Abnahme. Die Kennung des ältesten offenen Messlaufs der Story (angefordert oder
    läuft), sonst None. `backlog.bericht_abgeben` und `backlog.team_pruefung` verweigern damit `messlauf_offen`: Die Messung endet vor dem Bericht und vor der Prüfung."""
    zeile = db.execute(f"SELECT id FROM messlaeufe WHERE story = ? AND zustand IN ({', '.join('?' * len(OFFEN))}) ORDER BY rowid LIMIT 1", (story, *OFFEN)).fetchone()
    return zeile["id"] if zeile else None


def wartend(db):
    """{Story: ML-n} für jede offene Anforderung, die älteste je Story."""
    ergebnis = {}
    for zeile in db.execute(f"SELECT id, story FROM messlaeufe WHERE zustand IN ({', '.join('?' * len(OFFEN))}) ORDER BY rowid", OFFEN):
        ergebnis.setdefault(zeile["story"], zeile["id"])
    return ergebnis


def _zahlen_text(befund):
    if "tests" not in befund:  # Patch 0.16.5: ohne Summe kann der Befund die neuen Testfälle tragen
        return "ohne Summe"
    extra = "".join(f", {befund[k]} {k}" for k in ZAHLEN_PYTEST if k in befund)
    return f"{befund['tests']} Tests, {befund['fehlschlaege']} Fehlschläge, {befund['fehler']} Fehler, {befund['uebersprungen']} übersprungen{extra}"


def neu_text(befund):
    """Patch 0.16.5: die neuen Testfälle in einem Satzteil für Hinweis, Nachricht und `./firma messlaeufe`, leer ohne Feld (unittest, Messlauf vor 0.16.5).
    Ohne Knoten; mit `neu_auswahl` (nur im vollen Befund) der Vorschlag für eine Teilmessung der nicht gemessenen Fälle."""
    if befund.get("neu_hinweis"):
        return f"; neue Testfälle nicht geprüft ({befund['neu_hinweis']})"
    if "neu" not in befund:
        return ""
    gruende = "".join(f", {n} {g}" for g, n in (befund.get("neu_gruende") or {}).items())
    # Nachtrag (blinde Prüfung): entfernte Fälle (M3) und eine Nachmessung, die nicht gelang (M2)
    entfernt = f", entfernt {befund['neu_entfernt']}" if befund.get("neu_entfernt") else ""
    nach = befund.get("neu_nachmessung")
    nachmessung = f", Nachmessung {nach}" if nach and nach != "gemessen" else ""
    vorschlag = f"; für nicht_gemessen Teilmessung mit auswahl {', '.join(befund['neu_auswahl'])}" if befund.get("neu_auswahl") else ""
    return f"; neue Testfälle {befund['neu']}, aufgenommen {befund['neu_aufgenommen']}{gruende}{entfernt}{nachmessung}{vorschlag} (Hinweis, kein Tor)"


def umsetzung_text(befund):
    """Z-38 A-k24 Teil 4: Satzteil für Hinweis und Nachricht, leer ohne Felder."""
    teile = ""
    if befund.get("neu_in_umsetzung"):
        mit = f", {befund['neu_mitgelaufen']} zur Auswahl ergänzt" if befund.get("neu_mitgelaufen") else ""
        teile += f"; neu in der Umsetzung: {befund['neu_in_umsetzung']} Testdateien{mit}"
    if befund.get("pruefung_aus_commit"):
        teile += "; Prüfung aus dem gemessenen Commit, sie weicht vom laufenden Modell ab"
    return teile


def hinweis(db, story):
    """Satz für den Auftrag des Takts: die beendeten Messläufe der Story in der laufenden Runde, mit Ergebnis und Zahlen. Leer ohne solche, damit Aufträge ohne
    Messlauf wörtlich gleich bleiben."""
    eintrag = db.execute("SELECT runde FROM eintraege WHERE id = ?", (story,)).fetchone()
    if eintrag is None:
        return ""
    zeilen = db.execute("SELECT * FROM messlaeufe WHERE story = ? AND runde = ? AND vergleich = '' AND zustand IN ('gruen', 'rot', 'fehler') ORDER BY rowid",
                        (story, eintrag["runde"])).fetchall()
    if not zeilen:
        return ""
    teile = [f"{z['id']} {z['pruefung']}{_auswahl_text(_auswahl_lesen(z))} auf {z['commit_hash'][:12]}: {z['zustand']}{', ' + z['grund'] if z['grund'] else ''} "
             + (f"(nicht neu gemessen, übernommen von {z['ursprung']})" if z["ursprung"] else  # S-707
                f"({_zahlen_text(_befund(z, False))}{neu_text(_befund(z, True))}{umsetzung_text(_befund(z, False))})") for z in zeilen]
    return (f" Messläufe zu {story} sind beendet: {'; '.join(teile)}. Ausgabe und Namen der roten Tests liest du mit `messlaeufe` und `messlauf_id`. "
            f"{ZUSTIMMEN_HINWEIS} Ein Messlauf ist kein Beleg.")


def naechster(db):
    """Für den Takt: die älteste Anforderung, sonst None. Liest nur."""
    zeile = db.execute("SELECT * FROM messlaeufe WHERE zustand = 'angefordert' ORDER BY rowid LIMIT 1").fetchone()
    return dict(zeile) if zeile else None


def slots(konfig=None):
    """S-225 (S-O4.2): Sandbox-Slots für Messläufe, Standard die Zahl der CPU-Kerne; `messlauf_slots` in der Konfiguration (ganze Zahl ab 1) überschreibt."""
    wert = (konfig if konfig is not None else kern.konfiguration()).get("messlauf_slots")
    if isinstance(wert, int) and not isinstance(wert, bool) and wert >= 1:
        return wert
    return max(1, os.cpu_count() or 1)


def _main_laeufe(db, ohne=()):
    """S-1709: die Messläufe, die einen Platz auf Main belegen: in dieser Datenbank `laeuft` oder von diesem Prozess schon belegt (`LAUFEND` wird vor dem
    Thread-Start gesetzt, die Zeile erst in `ausfuehren` auf 'laeuft', BF-109), ohne die Läufe auf einem Messrechner; der zählt dessen Plätze (`laeufe`)."""
    laeuft = {z["id"]: z["rechner"] for z in db.execute("SELECT id, rechner FROM messlaeufe WHERE zustand = 'laeuft'")}
    fern = {k for k, rechner in laeuft.items() if rechner not in (None, "", container_lauf.RECHNER)}
    with LAUFEND_SCHLOSS:
        eigene = set(LAUFEND)
    return (set(laeuft) | eigene) - fern - set(ohne)


def freie_slots(db, konfig=None):
    """Freie Plätze auf Main: Slots minus `_main_laeufe`. S-1709: Ein Lauf auf einem Messrechner belegt keinen davon."""
    return max(0, slots(konfig) - len(_main_laeufe(db)))


# --- S-1714 (D-8044): Vorrang der Hauptzweig-Halterin ------------------------
# An jeder Wartestelle zuerst: Platzvergabe (`naechste`), Sperre `main_schwer`, Kern-Budget. Nur die Reihenfolge ändert sich; Budget, Reserve, Spurregeln,
# Slots und laufende Läufe bleiben. Zustimmungsläufe stehen im Takt weiter vor den Messläufen.


def _kopf(db, eintrag, produkt):
    """Der aktuelle Commit der Story im Produkt: mit fertigem Bericht der berichtete (auch der Merge-Commit der Schlussmessung), davor der Kopf des
    Arbeitsbaums. None, wenn er nicht sicher zu lesen ist."""
    if eintrag["bericht_fertig"]:
        return mergequeue._berichtet(db, eintrag["id"], eintrag["runde"]).get(produkt)
    return {b["produkt"]: b.get("commit") for b in prueflauf.koepfe(eintrag["id"])}.get(produkt)


def vorrang(db, zeile, m):
    """Hat der Messlauf `zeile` den Vorrang der Halterin? Nur ein voller Pflichtlauf (samt Partnern aus `_partner_lage`) am aktuellen Kopf der Story in der
    Runde, in der ihre Reservierung für dieses Produkt gilt; je Produkt gibt es höchstens eine. Teilmessung, Vergleich und alter Commit nie. Im Zweifel False.
    Liest nur."""
    try:
        if not _voll_lauf(zeile) or not mergequeue.haelt_hauptzweig(db, zeile["story"], zeile["runde"], zeile["produkt"]):
            return False
        eintrag = _eintrag(db, zeile["story"])
        if eintrag["runde"] != zeile["runde"]:
            return False
        if zeile["pruefung"] not in _messpruefungen(eintrag, "", m).get(zeile["produkt"], []) \
                and zeile["pruefung"] not in dict(_partner_lage(db, zeile["produkt"], zeile["commit_hash"])):
            return False
        return zeile["commit_hash"] == _kopf(db, eintrag, zeile["produkt"])
    except (kern.Verweigert, OSError, sqlite3.Error):
        return False


def vorrang_jetzt(zeile, m):
    """`vorrang` in eigener Verbindung, für die Arbeiter des Takts während des Wartens."""
    with kern.lesen() as db:
        return vorrang(db, zeile, m)


def vorrang_prueflauf(story):
    """Für den Takt: Hält die Story in ihrer Runde gerade einen Hauptzweig? Dann hat auch ihr Prüflauf im Kern-Budget den Vorrang. Im Zweifel False. Liest nur."""
    try:
        with kern.lesen() as db:
            runde = _eintrag(db, story)["runde"]
            produkte = [z["produkt"] for z in db.execute("SELECT produkt FROM merge_reservierungen WHERE story = ? AND runde = ?", (story, runde))]
            return any(mergequeue.haelt_hauptzweig(db, story, runde, produkt) for produkt in produkte)
    except (kern.Verweigert, OSError, sqlite3.Error):
        return False


def naechste(db, anzahl):
    """Für den Takt: die Anforderungen, die jetzt starten sollen, bei `anzahl` freien Plätzen auf Main. Liest nur (`kernbudget.sofort` belegt nichts).
    S-1312: Bei eingeschalteter Verteilung (`verteilung_ein`) stehen volle Prüfungen vor Teilmessungen, damit sie die Plätze der Messrechner zuerst
    bekommen; innerhalb jeder Art bleibt die Reihenfolge der Anforderung. Ohne Fernvergabe: die ältesten `anzahl`.
    S-1709 (OPL-511), mit Fernvergabe: Ein fernfähiger Lauf (`fern_faehig`) nimmt zuerst einen freien Platz eines Messrechners, auch wenn auf Main keiner
    frei ist. Gibt es dort keinen, weil jeder nutzbare Rechner voll ist, nimmt er einen Platz auf Main nur, wenn Main ihn sofort rechnen kann, sonst bleibt
    er angefordert. Ist kein Rechner nutzbar (keiner eingetragen, gesperrt, eben abgewiesen) und keiner voll, gilt er wie jeder andere Lauf: nach Alter auf
    Main, damit er nicht verhungert.
    S-1714: Die vollen Pflichtläufe einer Hauptzweig-Halterin (`vorrang`) stehen davor, auch vor `kernbudget.sofort`; die anderen behalten ihre Reihenfolge."""
    rang = "(auswahl != '' OR vergleich != ''), " if verteilung_ein() else ""
    abfrage = f"SELECT * FROM messlaeufe WHERE zustand = 'angefordert' ORDER BY {rang}rowid"
    fern = fernvergabe_aktiv()
    if not fern and anzahl <= 0:
        return []
    m = kern.modell()
    zeilen = [dict(z) for z in db.execute(abfrage)]
    vorne = {z["id"] for z in zeilen if vorrang(db, z, m)}
    zeilen.sort(key=lambda z: z["id"] not in vorne)  # stabil: Halterinnen zuerst, sonst wie bisher
    if not fern:
        return zeilen[:anzahl]
    fern_frei, voll = _fern_plaetze(db, m)
    if anzahl < 1 and fern_frei < 1:
        return []
    with LAUFEND_SCHLOSS:
        eigene = set(LAUFEND)
    with ZUSAGE_SCHLOSS:
        zugesagt = list(ZUGESAGT.values())
    liste = []
    for zeile in zeilen:
        if anzahl < 1 and fern_frei < 1:
            break
        if zeile["id"] in eigene:
            continue
        faehig = fern_faehig(db, m, zeile)
        if faehig and fern_frei > 0:
            fern_frei -= 1
        elif anzahl < 1:
            continue
        else:
            prozesse = _prozesse(m, zeile)
            if faehig and voll and not kernbudget.sofort(prozesse, zeile["angefordert"], zugesagt, vorrang=zeile["id"] in vorne):
                continue
            anzahl -= 1
            zugesagt.append(prozesse)
        liste.append(zeile)
    return liste


# --- S-1312 (F-304, OPL-209 bis 211): Verteilung der schweren Prüfläufe -------
# Schwer ist eine volle Prüfung (ohne Auswahl, kein Vergleich). Ausgeliefert aus: `verteilung_schwer` in `laufzeit/konfiguration.json`, nur `true` schaltet ein.
# 1. Volle Prüfungen bevorzugt auf MR1 und MR2: Der Takt startet sie zuerst (`naechste`), und eine Teilmessung nimmt keinen Messrechner, solange eine volle
#    Prüfung desselben Produkts noch angefordert ist oder auf einen Platz wartet (`_teil_weicht`); sie misst dann auf Main.
# 2. Gegenmessung nur als Stichprobe (S-748, unverändert), aber Pflicht vor der Release-Abnahme: Jeder Fernlauf mit Ergebnis einer Release-Story wird
#    gezogen (`gezogen_wird`). Den Ort der Gegenmessung bestimmt unverändert `gegenmessung_ort` (Eintrag 116: ohne Docker auf dem anderen Messrechner).
# 3. Schwere Läufe auf Main nacheinander (`main_schwer`): Die Sperre gilt in diesem Prozess, also für alle Arbeiter des Takts.
VERTEILUNG = "messlauf.verteilung"  # Art der Kettenzeile; `grund` ist einer der drei folgenden Codes
VOLL_VORRANG = "vorrang_volle_pruefung"
RELEASE_PFLICHT = "gegenmessung_release_pflicht"
MAIN_WARTET = "main_schwerlauf_wartet"
MAIN_SCHWER_SCHLOSS = threading.Lock()
VORRANG_SCHLOSS = threading.Lock()
VORRANG_WARTEN = set()  # S-1714: Läufe von Halterinnen, die auf die Sperre warten; solange einer da ist, nimmt sie kein anderer


def verteilung_ein():
    return kern.konfiguration().get("verteilung_schwer") is True


def _voll_lauf(zeile):
    return not zeile.get("auswahl") and not zeile.get("vergleich")


def _teil_weicht(kennung, zeile):
    """Regel 1: Soll diese Teilmessung den Messrechner einer vollen Prüfung lassen?"""
    if _voll_lauf(zeile) or not verteilung_ein():
        return False
    with kern.transaktion() as db:
        offen = db.execute("SELECT id FROM messlaeufe WHERE produkt = ? AND id != ? AND auswahl = '' AND vergleich = '' AND (zustand = 'angefordert' "
                           "OR (zustand = 'laeuft' AND id IN (SELECT value FROM json_each(?)))) ORDER BY rowid LIMIT 1",
                           (zeile["produkt"], kennung, json.dumps(_wartende()))).fetchone()
        if offen:
            kern.nachweis(VERTEILUNG, {"id": kennung, "story": zeile["story"], "grund": VOLL_VORRANG, "vorrang": offen["id"]}, akteur="takt", db=db)
    return offen is not None


def _wartende():
    with WARTEN_SCHLOSS:
        return list(WARTEND)


def gezogen_wird(db, zeile, pacht):
    """Regel 2: die Ziehung nach S-748, und bei eingeschalteter Verteilung immer für eine Release-Story (Kennzeichen an ihr oder ihrem Feature)."""
    faellig = stichprobe_ziehen(db, pacht)
    if faellig or not verteilung_ein():
        return faellig
    eintrag = db.execute("SELECT id, parent FROM eintraege WHERE id = ?", (zeile["story"],)).fetchone()
    if eintrag is None or not mergequeue.ist_release(db, eintrag):
        return False
    kern.nachweis(VERTEILUNG, {"id": zeile["id"], "story": zeile["story"], "grund": RELEASE_PFLICHT, "rechner": pacht["kennung"]}, akteur="takt", db=db)
    return True


def release_gegenmessung_nachholen(db, story, staende):
    """Regel 2 vor der Release-Abnahme (RK-1905): Kommt das Kennzeichen erst nach den Fernläufen, hat `gezogen_wird` sie nicht gezogen. Je Prüfung und
    Auswahl am berichteten Stand `staende` {produkt: commit}, deren grünes Fernergebnis weder gleich gegengemessen noch durch einen eigenen grünen Lauf
    ohne Ziehung belegt ist: die fehlende Gegenmessung anfordern. Liefert diese offenen als [{story, messlauf, gegen, stand}]; leer heißt nichts offen."""
    if not verteilung_ein():
        return []
    stichproben_abgleichen(db)
    offen = []
    for produkt, commit in sorted(staende.items()):
        zeilen = [dict(z) for z in db.execute(
            "SELECT l.*, p.ergebnis AS fern_ergebnis, p.stand AS stand, p.gegen AS gegen, p.rechner AS erster FROM messlaeufe l "
            "LEFT JOIN messlauf_stichproben p ON p.messlauf = l.id WHERE l.story = ? AND l.produkt = ? AND l.commit_hash = ? AND l.vergleich = '' "
            "ORDER BY l.rowid", (story, produkt, commit))]
        belegt = {(z["pruefung"], z["auswahl"]) for z in zeilen if z["zustand"] == "gruen" and not z["ursprung"] and z["stand"] in (None, "gleich")}
        fern = {(z["pruefung"], z["auswahl"]): z for z in zeilen if z["fern_ergebnis"] == "gruen"}  # je Schlüssel der jüngste Fernlauf
        for schluessel, z in fern.items():
            if schluessel in belegt:
                continue
            gegen, stand = z["gegen"], z["stand"]
            if stand in ("", "ohne_gegenmessung"):  # nie gezogen oder ohne Vergleich geblieben
                gegen = _anlegen(db, {"id": story, "runde": z["runde"], "team": z["team"]}, z["angefordert_von"], produkt, commit, z["pruefung"],
                                 _auswahl_lesen(z), voll_grund=_befund(z, True).get(VOLL_GRUND, ""))["id"]
                stand = "offen"
                db.execute("UPDATE messlauf_stichproben SET gezogen = 1, stand = ?, gegen = ? WHERE messlauf = ?", (stand, gegen, z["id"]))
                kern.nachweis(STICHPROBE, {"id": z["id"], "gegen": gegen, "rechner": z["erster"], "stand": stand}, akteur="takt", db=db)
                kern.nachweis(VERTEILUNG, {"id": z["id"], "story": story, "grund": RELEASE_PFLICHT, "rechner": z["erster"]}, akteur="takt", db=db)
            offen.append({"story": story, "messlauf": z["id"], "gegen": gegen, "stand": stand})
    return offen


def release_gegenmessung_am_commit(db, staende):
    """S-1741: die Gegenmessung (S-1312) an den Commits `staende` {produkt: commit} eines Bündels, gleich an welcher Story gemessen wurde. Liest nur: fordert
    nichts an und wertet keine Ziehung aus (eine beendete, noch nicht ausgewertete gilt als offen). Liefert [{story, messlauf, gegen, stand}]; leer heißt
    nichts offen. Offen ist je Prüfung und Auswahl ein Fernlauf, der grün war oder dessen Ziehung (auch rot) offen, abweichend oder ohne Gegenmessung ist,
    ohne gleiche Gegenmessung und ohne eigenen grünen Lauf ohne Ziehung; einen roten Fernlauf klärt nur ein späterer Lauf;
    die Gegenmessung einer offenen oder abweichenden Ziehung belegt nichts."""
    if not verteilung_ein():
        return []
    offen = []
    for produkt, commit in sorted(staende.items()):
        zeilen = db.execute(
            "SELECT l.id, l.story, l.pruefung, l.auswahl, l.zustand, l.ursprung, p.ergebnis AS fern_ergebnis, p.stand AS stand, p.gegen AS gegen "
            "FROM messlaeufe l LEFT JOIN messlauf_stichproben p ON p.messlauf = l.id WHERE l.produkt = ? AND l.commit_hash = ? AND l.vergleich = '' "
            "ORDER BY l.rowid", (produkt, commit)).fetchall()
        ungeklaert = {z["gegen"] for z in zeilen if z["stand"] in ("offen", "abweichend")}
        belegt = {(z["pruefung"], z["auswahl"]): nr for nr, z in enumerate(zeilen)  # je Schlüssel die Stelle des jüngsten Belegs
                  if z["zustand"] == "gruen" and not z["ursprung"] and z["stand"] in (None, "gleich") and z["id"] not in ungeklaert}
        fern = {(z["pruefung"], z["auswahl"], z["fern_ergebnis"] == "gruen"): (nr, z) for nr, z in enumerate(zeilen) if z["fern_ergebnis"] == "gruen"
                or z["stand"] in ("offen", "abweichend", "ohne_gegenmessung")}
        offen += [{"story": z["story"], "messlauf": z["id"], "gegen": z["gegen"], "stand": z["stand"]} for (*schluessel, gruen), (nr, z) in fern.items()
                  if tuple(schluessel) not in belegt or (not gruen and belegt[tuple(schluessel)] < nr)]
    return offen


def _main_nehmen(kennung, halterin):
    """S-1714: Die Sperre ohne Warten nehmen. Wartet eine Halterin, nimmt sie nur eine Halterin. Prüfen, Anmelden und Nehmen in einem Schritt."""
    with VORRANG_SCHLOSS:
        (VORRANG_WARTEN.add if halterin else VORRANG_WARTEN.discard)(kennung)
        if VORRANG_WARTEN and not halterin:
            return False
        if not MAIN_SCHWER_SCHLOSS.acquire(blocking=False):
            return False
        VORRANG_WARTEN.discard(kennung)
        return True


@contextlib.contextmanager
def main_schwer(kennung, zeile):
    """Regel 3: hält, solange eine volle Prüfung auf Main läuft. Eine zweite wartet; STOP beendet das Warten wie im Lauf selbst (`ausfuehren` setzt die
    Anforderung zurück). Teilmessungen und ausgeschaltete Verteilung: ohne Sperre. S-1714: Wartet die Halterin (`vorrang`, während des Wartens neu
    bestimmt), bekommt sie die Sperre als nächste; der laufende Lauf bleibt."""
    if not _voll_lauf(zeile) or not verteilung_ein():
        yield
        return
    m = kern.modell()
    try:
        if not _main_nehmen(kennung, vorrang_jetzt(zeile, m)):
            with kern.transaktion() as db:
                kern.nachweis(VERTEILUNG, {"id": kennung, "story": zeile["story"], "grund": MAIN_WARTET}, akteur="takt", db=db)
            while True:
                if kern.stop_aktiv():
                    raise kern.Verweigert("stop")
                time.sleep(WARTEN_TAKT_S)
                if _main_nehmen(kennung, vorrang_jetzt(zeile, m)):
                    break
    finally:
        with VORRANG_SCHLOSS:
            VORRANG_WARTEN.discard(kennung)
    try:
        yield
    finally:
        MAIN_SCHWER_SCHLOSS.release()


LAUFEND_SCHLOSS = threading.Lock()
LAUFEND = set()  # Messläufe, die dieser Prozess gerade ausführt; `abgebrochene_schliessen` lässt sie in Ruhe


GESPERRT_PAUSE_S = 5


def datenbank_gesperrt(fehler):
    """S-1788: Nur eine Sperre (SQLITE_BUSY, SQLITE_LOCKED). `OperationalError` meldet auch anderes; der Klassenname allein reicht nicht."""
    if not isinstance(fehler, sqlite3.OperationalError):
        return False
    code = getattr(fehler, "sqlite_errorcode", None)
    if code is not None:
        return code & 0xFF in (5, 6)
    return str(fehler).startswith(("database is locked", "database table is locked"))


@contextlib.contextmanager
def transaktion_wartend(kennung):
    """S-1788: wie `kern.transaktion`, wartet aber bei gesperrter Datenbank, bis die Transaktion beginnen kann. Wiederholt wird nur das Beginnen, nie der Block:
    So steht ein Ergebnis genau einmal am Lauf."""
    while True:
        transaktion = kern.transaktion()
        try:
            db = transaktion.__enter__()
            break
        except sqlite3.OperationalError as fehler:
            if not datenbank_gesperrt(fehler):
                raise
            print(f"{kern.jetzt_iso()} messlauf {kennung}: Datenbank gesperrt, wartet", file=sys.stderr, flush=True)
            threading.Event().wait(GESPERRT_PAUSE_S)  # Event statt time.sleep: Tests ersetzen time.sleep
    try:
        yield db
    except BaseException:
        if not transaktion.__exit__(*sys.exc_info()):
            raise
    else:
        transaktion.__exit__(None, None, None)


def arbeiter_beginnt(kennung):
    with LAUFEND_SCHLOSS:
        LAUFEND.add(kennung)


def arbeiter_endet(kennung):
    with LAUFEND_SCHLOSS:
        LAUFEND.discard(kennung)


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _ist_nachmessung(db, eintrag, zeile):
    """S-471: ein voller Lauf am berichteten Commit einer Einarbeitung der laufenden Runde oder, S-1333, eines Partners der Kopplung am berichteten Commit
    auch ohne Einarbeitung; endet er ohne Ergebnis, misst `nachmessungen_nachholen` neu."""
    if zeile["auswahl"] or zeile["vergleich"] or not eintrag["bericht_fertig"] or eintrag["status"] not in mergequeue.STUFEN:
        return False
    stand = (eintrag["id"], eintrag["runde"], zeile["produkt"], zeile["commit_hash"])
    if (zeile["pruefung"] in _partner_linux(zeile["produkt"])
            and db.execute("SELECT 1 FROM berichtsstaende WHERE story = ? AND runde = ? AND produkt = ? AND commit_hash = ?", stand).fetchone() is not None):
        return True
    return db.execute("SELECT 1 FROM berichtsstaende b JOIN einarbeitungen i ON i.story = b.story AND i.runde = b.runde AND i.produkt = b.produkt "
                      "AND i.nach_commit = b.commit_hash WHERE b.story = ? AND b.runde = ? AND b.produkt = ? AND b.commit_hash = ?", stand).fetchone() is not None


def _melden(db, zeile, ergebnis, grund, befund):
    """Decke auto, außer der Takt wartet an der Story auf den Anfordernden (`wartet`): Den erreicht das Ergebnis über den Hinweis im nächsten Auftrag, eine
    Nachricht mit Decke auto brächte ihm sonst einen zweiten Lauf `eingang` je Messlauf. Also an den T-PO und an einen T-UT nach dem fertigen Bericht oder
    ohne gültigen Claim (Prüfung zu 054, Befund 4: sonst erreichte ihn das Ergebnis auf keinem Weg). S-717: Auch ohne gültigen Claim keine Nachricht an den
    Umsetzer, dessen vorgemerkter Bericht noch angenommen werden kann (`vormerkung_traegt`): Sie kostete einen Lauf ohne Arbeit."""
    if zeile["angefordert_von"] == "takt":  # S-473: Den Etappenlauf liest die Plattform selbst (`etappenlauf.ANFORDERER`)
        return None
    if ergebnis == "fehler" and _ist_fern(db, zeile["id"]):  # S-743: Die Plattform misst selbst neu, das Ergebnis meldet der neue Lauf
        return None
    eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (zeile["story"],)).fetchone()
    if eintrag is not None and (wartet(eintrag, zeile["angefordert_von"])
                                or (zeile["angefordert_von"] == eintrag["claim_agent"] and vormerkung_traegt(db, eintrag))):
        return None
    zusatz = ""
    if ergebnis == "fehler" and grund in OHNE_ERGEBNIS | COMMIT_INFRA and eintrag is not None and _ist_nachmessung(db, eintrag, zeile):
        anzahl = len(_ohne_ergebnis(db, zeile["story"], zeile["produkt"], zeile["commit_hash"], zeile["pruefung"]))
        if anzahl != prueflauf.ROT_MAX:  # S-471: Die Plattform misst selbst neu; eine Nachricht je Commit und Suite, nicht je Wiederholung
            return None
        zusatz = (f" Das war der {anzahl}. Lauf am berichteten Stand ohne Ergebnis. Die Plattform misst weiter einmal am Tag; früher mit `messlauf_anfordern`, "
                  "wenn die Ursache behoben ist.")
    lauf = db.execute("SELECT * FROM messlaeufe WHERE id = ?", (zeile["id"],)).fetchone()
    kopplung_lage = _kopplung(db, lauf)
    if kopplung_lage.get("mac_rest", {}).get("stand") == "ausstehend":  # S-749
        zusatz += " Dieser Container-Lauf zählt erst mit einem grünen Mac-Rest (org-mac-rest) am selben Commit."
    if kopplung_lage.get("org_linux_voll", {}).get("stand") == "ausstehend":  # U13bb (F3)
        zusatz += (" Dieser Lauf zählt unter linux und wsl erst mit grünem org-linux und org-linux-voll am selben Commit („org-linux voll grün“, "
                   "die Plattform misst beide nativ in der Firma).")
    text = (f"Messlauf {zeile['id']} an {zeile['story']} ({zeile['pruefung']}{_auswahl_text(_auswahl_lesen(zeile))}, Commit {zeile['commit_hash'][:12]}): {ergebnis}{', ' + grund if grund else ''}, "
            f"{_zahlen_text(befund)}{neu_text(befund)}{umsetzung_text(befund)}. `messlaeufe` mit `messlauf_id` zeigt Ausgabe und Namen. {ZUSTIMMEN_HINWEIS}{zusatz}")
    # S-1314 (Punkt 1): Nur der Claim-Halter kann am Ergebnis weiterarbeiten. Jeder andere Anforderer bekommt es als Kenntnis, `info.*` weckt nicht (S-419).
    an = zeile["angefordert_von"]
    code = bus.meldung_code(an) if eintrag is not None and an == eintrag["claim_agent"] else "info.system.notice"
    return bus.systemnachricht(db, "takt", an, code, zeile["story"], text, decke="auto")


def _beenden(db, zeile, ergebnis, grund, ausgabe="", befund=None, dauer_ms=0, nur_laufend=False, voll=None):
    """Schreibt das Ende und den Nachweis `messlauf.ende` (ohne Ausgabe und ohne Namen). `nur_laufend` (normales Ende aus `ausfuehren`): nur, solange die
    Zeile noch `laeuft`; sonst steht `messlauf.verspaetet` in der Kette und die Zeile bleibt (wie `zustimmung._testlauf_beenden`). Liefert None, wenn verspätet."""
    befund = befund or {}
    # S-1358 (OPL-374): Hier laufen alle Wege zusammen (lokal, Container, Messrechner). Ohne Pfade und Secrets in Zeile, Ersatz-XML und Detail.
    ausgabe = sicherung.bereinigen(ausgabe or "")
    voll = None if voll is None else sicherung.bereinigen(voll)
    vermerk = _befund(zeile, True).get(VOLL_GRUND) if "befund" in zeile.keys() else None  # S-652: der Grund der vollen Messung bleibt am Lauf
    if vermerk and VOLL_GRUND not in befund:
        befund = {**befund, VOLL_GRUND: vermerk}
    beendet = kern.jetzt_iso()
    bedingung = " AND zustand = 'laeuft'" if nur_laufend else ""
    geaendert = db.execute(f"UPDATE messlaeufe SET zustand = ?, grund = ?, ausgabe = ?, befund = ?, dauer_ms = ?, beendet = ? WHERE id = ?{bedingung}",
                           (ergebnis, grund, ausgabe, json.dumps(befund, ensure_ascii=False) if befund else "", dauer_ms, beendet, zeile["id"])).rowcount
    zahlen = _zahlen(befund)
    auswahl = {"auswahl": _auswahl_lesen(zeile)} if _auswahl_lesen(zeile) else {}
    if nur_laufend and geaendert == 0:
        jetzt = db.execute("SELECT zustand, grund FROM messlaeufe WHERE id = ?", (zeile["id"],)).fetchone()
        kern.nachweis("messlauf.verspaetet", {"id": zeile["id"], "produkt": zeile["produkt"], "story": zeile["story"], "commit": zeile["commit_hash"],
                                              "pruefung": zeile["pruefung"], "ergebnis": ergebnis, "grund": grund, "zustand": jetzt["zustand"] if jetzt else "",
                                              "zustand_grund": jetzt["grund"] if jetzt else "", "beendet": beendet, "dauer_ms": dauer_ms,
                                              "ausgabe_sha256": _sha(ausgabe), **zahlen, **auswahl}, akteur="takt", db=db)
        return None
    _ende_ablegen(db, zeile, ergebnis, grund, ausgabe, befund, voll)  # S-814: auf jedem Weg, der hier endet
    nachricht = _melden(db, zeile, ergebnis, grund, befund)
    herkunft = db.execute("SELECT rechner, image_digest, gestartet, gewartet_ms FROM messlaeufe WHERE id = ?", (zeile["id"],)).fetchone()  # S-740
    herkunft = {"rechner": herkunft["rechner"] or container_lauf.RECHNER, "image_digest": herkunft["image_digest"], "gestartet": herkunft["gestartet"] or "",
                "gewartet_ms": herkunft["gewartet_ms"]} if herkunft else {"rechner": container_lauf.RECHNER, "image_digest": "", "gestartet": "", "gewartet_ms": 0}
    kern.nachweis("messlauf.ende", {"id": zeile["id"], "produkt": zeile["produkt"], "story": zeile["story"], "commit": zeile["commit_hash"],
                                    "pruefung": zeile["pruefung"], "ergebnis": ergebnis, "grund": grund, "angefordert_von": zeile["angefordert_von"],
                                    **herkunft,
                                    "angefordert": zeile["angefordert"], "beendet": beendet, "dauer_ms": dauer_ms, "ausgabe_sha256": _sha(ausgabe), **zahlen,
                                    **auswahl, **({"junit_sha256": befund["junit"]["sha256"]} if "sha256" in (befund.get("junit") or {}) else {}),
                                    "nachricht": nachricht}, akteur="takt", db=db)
    return beendet


def _queue_nach_rot(kennung, story, m):
    """S-705: Ein roter Pflicht-Messlauf am Kopf beendet die Reservierung, bevor ein neuer Commit kommt. S-1789: nach der Transaktion des Laufs, denn die
    Rechnung ruft git. Das Ergebnis des Laufs steht dann schon; scheitert das Fortschreiben, holt es der nächste Durchgang des Takts nach."""
    try:
        if mergequeue.fortschreiben_ohne_sperre(story, m):
            return
        grund = "story_geaendert"
    except kern.Verweigert as fehler:
        grund = fehler.grund
    except (OSError, subprocess.SubprocessError, sqlite3.OperationalError) as fehler:
        grund = type(fehler).__name__
    print(f"{kern.jetzt_iso()} messlauf {kennung}: Merge-Queue nicht fortgeschrieben ({grund}), der Takt holt es nach", file=sys.stderr, flush=True)


def _dauer_abgebrochen(zeile, m):
    """Blinde Prüfung zu 0.16.4, Befund 3: Die Dauer eines abgebrochenen Laufs für die Messzeit, `begonnen` bis jetzt, höchstens das Zeitlimit seiner Prüfung
    (der Takt kann Stunden stillgestanden haben); ohne `begonnen` das Zeitlimit (vorsichtig). Sonst belegte ein Absturz den Takt, ohne in der Summe zu stehen."""
    limit_ms = _zeitlimit_ms(prueflauf.pruefungen(m), zeile["pruefung"])
    if not zeile.get("begonnen"):
        return limit_ms
    try:
        verstrichen_ms = int((kern.jetzt() - kern.zeit_lesen(zeile["begonnen"])).total_seconds() * 1000)
    except kern.Verweigert:  # `zeit_lesen` verweigert einen ungültigen Zeitpunkt
        return limit_ms
    return max(1, min(verstrichen_ms, limit_ms))


def _definition_vom_commit(zeile, m):
    """S-1733: für einen Lauf, den die Plattform abbricht: die Prüfsumme der Definition, die der gemessene Commit führt, sonst "" (unlesbar, Zeitablauf; der
    Konsequenzautomat zählt dann). git und YAML-Leser hängen bis zu ihren Zeitlimits: nie in einer Schreibtransaktion rufen. Der Abbruch scheitert daran nie."""
    if zeile["auswahl"] or zeile["vergleich"]:  # belegen im Automaten nichts
        return ""
    try:
        return prueflauf.definition_sha(prueflauf.pruefungen(modell_des_commits(zeile["produkt"], zeile["commit_hash"], m)).get(zeile["pruefung"]))
    except Exception:
        return ""


def _definition_festhalten(db, kennung, definition):
    db.execute("UPDATE messlaeufe SET definition = ? WHERE id = ? AND zustand IN ('angefordert', 'laeuft')", (definition, kennung))


def abgebrochene_schliessen(m=None):
    """Für den Takt, unter seiner Sperre: Ein Messlauf in `laeuft` stammt dann aus einem abgebrochenen Takt und endet als `fehler`/`lauf_abgebrochen`, mit
    der Dauer aus `_dauer_abgebrochen` (seit der blinden Prüfung zu 0.16.4)."""
    m = m or kern.modell()
    with LAUFEND_SCHLOSS:
        eigene = set(LAUFEND)
    with kern.lesen() as db:  # S-1733: die Definitionen vor der Schreibtransaktion
        verwaist = [dict(z) for z in db.execute("SELECT * FROM messlaeufe WHERE zustand = 'laeuft' ORDER BY rowid")
                    if z["id"] not in eigene and not _ist_fern(db, z["id"])]
    definitionen = {z["id"]: _definition_vom_commit(z, m) for z in verwaist}
    with kern.transaktion() as db:
        with LAUFEND_SCHLOSS:
            eigene = set(LAUFEND)  # S-225: Läufe dieses Prozesses (abgekoppelte Arbeiter) sind nicht abgebrochen
        offen = [dict(z) for z in db.execute("SELECT * FROM messlaeufe WHERE zustand = 'laeuft' ORDER BY rowid") if z["id"] not in eigene]
        for zeile in offen:
            grund = "lauf_abgebrochen"
            if _ist_fern(db, zeile["id"]):  # S-743: ohne diesen Prozess hört niemand mehr den Herzschlag; die Anforderung läuft neu
                grund = fern_lauf.WEG
                _neu_auf_main(db, zeile)
            _definition_festhalten(db, zeile["id"], definitionen.get(zeile["id"], ""))
            _beenden(db, zeile, "fehler", grund, dauer_ms=_dauer_abgebrochen(zeile, m))
    for story in sorted({z["story"] for z in offen}):  # S-652: eine Vollmessung ohne Ergebnis hält keinen vorgemerkten Bericht fest
        bericht_nach_vollmessung(story)
    return [z["id"] for z in offen]


def aufgeben(kennung):
    """Für den Takt: Konnte er eine Anforderung MAX_VERSUCHE-mal nicht ausführen, endet sie als `fehler`/`lauf_ohne_wirkung`. Sonst hielte die älteste jede
    spätere an."""
    with kern.lesen() as db:
        vorab = db.execute("SELECT * FROM messlaeufe WHERE id = ? AND zustand = 'angefordert'", (kennung,)).fetchone()
    definition = "" if vorab is None else _definition_vom_commit(vorab, kern.modell())  # S-1733: vor der Schreibtransaktion
    with kern.transaktion() as db:
        zeile = db.execute("SELECT * FROM messlaeufe WHERE id = ? AND zustand = 'angefordert'", (kennung,)).fetchone()
        if zeile is not None:
            _definition_festhalten(db, kennung, definition)
            _beenden(db, dict(zeile), "fehler", "lauf_ohne_wirkung")
    if zeile is not None:
        bericht_nach_vollmessung(zeile["story"])  # S-652, wie in `abgebrochene_schliessen`
    return zeile is not None


def _story_verworfen(db, zeile):
    """Entscheidung 087: Die Anforderung gehört zu einer Story, die inzwischen verworfen ist. Nur Anforderungen von Agenten; ein Lauf des Takts (Etappenlauf,
    Zielmessung) trägt eine Trägerin als Story und misst den Hauptzweig, nicht die Story."""
    if not zeile["story"] or zeile["angefordert_von"] == "takt":
        return False
    eintrag = db.execute("SELECT ebene, status FROM eintraege WHERE id = ?", (zeile["story"],)).fetchone()
    return eintrag is not None and eintrag["ebene"] == "story" and eintrag["status"] == "verworfen"


def _verworfen_schliessen(db, zeile, vorher="angefordert", dauer_ms=0):
    """Entscheidung 087: in der Transaktion von `ausfuehren`, wie `_abloesen` ohne `_beenden`: kein `messlauf.ende`, keine Nachricht an den Anfordernden (die
    Story ist zu), keine Sandbox. Eigener Nachweis `messlauf.story_verworfen`. RS-03: auch für einen laufenden Lauf (`vorher` laeuft), den die Abbruch-Naht
    beendet hat; dann mit der verbrauchten Dauer. Kein neuer Zustand: laeuft endet wie angefordert als `fehler`."""
    beendet = kern.jetzt_iso()
    db.execute("UPDATE messlaeufe SET zustand = 'fehler', grund = ?, beendet = ?, dauer_ms = ? WHERE id = ? AND zustand = ?",
               (STORY_VERWORFEN, beendet, dauer_ms, zeile["id"], vorher))
    _ende_ablegen(db, zeile, "fehler", STORY_VERWORFEN)
    kern.nachweis("messlauf.story_verworfen", {"id": zeile["id"], "story": zeile["story"], "produkt": zeile["produkt"], "pruefung": zeile["pruefung"],
                                               "commit": zeile["commit_hash"], "angefordert_von": zeile["angefordert_von"], "beendet": beendet,
                                               "zustand_vorher": vorher, "dauer_ms": dauer_ms},
                  akteur="takt", db=db)
    return {"id": zeile["id"], "story": zeile["story"], "pruefung": zeile["pruefung"], "commit": zeile["commit_hash"], "zustand": "fehler", "ergebnis": "fehler",
            "grund": STORY_VERWORFEN, "dauer_ms": dauer_ms}


def abbruch_pruefen(kennung, zeile):
    """Die Frage des Arbeiters im Abfragetakt der Sandbox (`prueflauf.ABBRUCH.pruefen`): abgelöst (S-702 d) oder, seit RS-03, die Story inzwischen verworfen
    (`_story_verworfen`, also nie ein Lauf des Takts). Den Abschluss als `story_verworfen` schreibt danach `ausfuehren`."""
    if ist_abgeloest(kennung):
        return True
    with kern.lesen() as db:
        return _story_verworfen(db, zeile)


def nachgewartet_festhalten(kennung, gewartet_ms):
    """S-1718: Wartezeit auf Plätze mitten im Lauf, zur Wartezeit vor dem Start; nur solange die Zeile `laeuft`."""
    with transaktion_wartend(kennung) as db:
        db.execute("UPDATE messlaeufe SET gewartet_ms = gewartet_ms + ? WHERE id = ? AND zustand = 'laeuft'", (int(gewartet_ms), kennung))


def gestartet_festhalten(kennung, gewartet_ms, gestartet=None):
    """S-740: Der Lauf hat sein Kern-Budget und beginnt jetzt. `gestartet` und `gewartet_ms` werden nur gesetzt, solange die Zeile `laeuft` (nach einer Ablösung
    oder einem Abschluss bleiben sie leer). False, wenn nichts gesetzt wurde: Der Lauf startet dann nicht."""
    with transaktion_wartend(kennung) as db:
        return db.execute("UPDATE messlaeufe SET gestartet = ?, gewartet_ms = ? WHERE id = ? AND zustand = 'laeuft'",
                          (gestartet or kern.jetzt_iso(), int(gewartet_ms), kennung)).rowcount == 1


def im_etappenlauf(db, kennung):
    """S-793 k1: Gehört der Lauf zu einem Etappenlauf (`etappenlauf_messungen`)? Nur dessen Läufe des Takts dürfen in den Container oder auf einen
    Messrechner; der Etappenlauf koppelt ihr Grün selbst an den Mac-Rest am selben Commit (`etappenlauf._messungen`)."""
    return db.execute("SELECT 1 FROM etappenlauf_messungen WHERE messlauf = ?", (kennung,)).fetchone() is not None


def _mac_liste(m):
    """Die Dateien der Mac-Liste (`macos_tests`, behandlung bleibt_auf_dem_mac), relativ zum Produkt."""
    liste = ((m or {}).get("platforms") or {}).get("macos_tests") or []
    return {str(e.get("datei")) for e in liste if isinstance(e, dict) and e.get("behandlung") == "bleibt_auf_dem_mac" and e.get("datei")}


def container_teil(definition, eigenes, auswahl, repo, commit):
    """S-793 k2: Kann eine Teilmessung im Container oder auf einem Messrechner laufen? {art: unittest|pytest, auswahl: was wirklich läuft, umsetzung} oder
    None (dann läuft sie wie bisher auf Main, das auch jede Weigerung meldet). Was läuft, ist wie auf Main die geprüfte Auswahl samt den neuen und
    geänderten Testdateien der Story (`prueflauf.neu_in_umsetzung`, `mit_neuen`); lässt sich das nicht bestimmen, bleibt die Messung auf Main
    (`neu_unbestimmt`). Nennt die Auswahl eine Datei der Mac-Liste, misst Main: Diese Tests laufen nur dort. Eine Teilmessung zählt nie als volle Messung,
    gleich wo sie läuft (`_voll_gemessen` liest nur `auswahl = ''`)."""
    if not auswahl or definition is None:
        return None
    art = "pytest" if prueflauf.ist_pytest(definition) else "unittest" if prueflauf.unittest_teile(definition) is not None else None
    if art is None:
        return None
    try:
        geprueft = prueflauf.auswahl_pruefen(auswahl, definition)
        umsetzung = prueflauf.neu_in_umsetzung(definition, repo, commit)
    except (kern.Verweigert, prueflauf._Fehler, OSError, subprocess.SubprocessError):
        return None
    gelaufen = prueflauf.mit_neuen(list(geprueft), umsetzung) if umsetzung else list(geprueft)
    if (_mac_liste(eigenes) | _referenzort_dateien(eigenes)) & {e.split("::")[0] for e in gelaufen}:  # O169: Referenzort-Tests messen nur am Referenzort
        return None
    return {"art": art, "auswahl": gelaufen, "umsetzung": list(umsetzung)}


def _referenzort_dateien(m):
    """O169 (OPL-169, Eintrag 119): die Dateien der Einträge mit `nur_referenzort` in `macos_tests`, relativ zum Produkt. Eine Teilmessung, die eine davon
    nennt, läuft nicht im Container und nicht auf einem Messrechner, sondern am Referenzort (`container_teil`); dort zählen diese Tests."""
    liste = ((m or {}).get("platforms") or {}).get("macos_tests") or []
    return {str(e.get("datei")) for e in liste if isinstance(e, dict) and "nur_referenzort" in e and e.get("datei")}


_RAN_SUMME = re.compile(r"Ran (\d+) tests? in ")


# S-1669: Abbrüche außerhalb eines Tests. Die aus setUp/tearDown zählt unittest nicht in `Ran N` mit. Beim Modulimport (und bei `load_tests`) läuft ein Ersatztest,
# der in N zählt; er ist kein gelaufener Test, sondern ein Abbruch.
_ABBRUCH_NAME = re.compile(r"(?:setUp|tearDown)(?:Class|Module) \([^()\s]+\)")
_IMPORT_NAME = re.compile(r"unittest\.loader\.(?:_FailedTest|LoadTestsFailure)\.[^()\s]+")
_IMPORT_ZEILE = re.compile(r"^ERROR: (?P<modul>[^()\s]+) \(unittest\.loader\.(?P<klasse>_FailedTest|LoadTestsFailure)(?:\.(?P=modul))?\)[ \t\r]*$", re.MULTILINE)
_ABBRUCH_ZEILE = re.compile(rf"^(?:(ERROR): ({_ABBRUCH_NAME.pattern})|(?:übersprungen|uebersprungen): ({_ABBRUCH_NAME.pattern}):.*)$", re.MULTILINE)
_NAMENSTEIL = re.compile(r"^== zusammengef(?:ü|ue)hrt aus den JUnit-Berichten$", re.MULTILINE)
_ENDE_SUMME = re.compile(r"^(?:OK|FAILED)(?: \(([^)\n]*)\))?[ \t\r]*$", re.MULTILINE)


def _abbrueche_ausgabe(ausgabe):
    """{(art, name): Zahl} der Abbrüche, die die Ausgabe nennt. Gibt es den Namensteil der Plattform (verteilter Lauf, Messrechner), gilt nur er: Davor stehen die
    Ausgaben der Prozesse noch einmal."""
    teil = _NAMENSTEIL.split(ausgabe)[-1]
    genannt = collections.Counter(("error", t[2]) if t[1] else ("skipped", t[3]) for t in _ABBRUCH_ZEILE.finditer(teil))
    genannt.update(("error", f"unittest.loader.{t['klasse']}.{t['modul']}") for t in _IMPORT_ZEILE.finditer(teil))
    return genannt


def _abbrueche_junit(daten):
    """{(art, name): Zahl} der testcases der JUnit, die ein Abbruch sind; art 'ok' ohne error und skipped. Der Name ist die Kennung: im Feld `id`
    (serieller Sammler des Containers) oder von `parallel_suite.junit_zusammenfuehren` am letzten Punkt in classname und name geteilt."""
    gefunden = collections.Counter()
    if not daten:
        return gefunden
    for fall in ET.fromstring(daten).iter("testcase"):
        geteilt = re.sub(r" \[Lauf \d+\]$", "", ".".join(t for t in (fall.get("classname"), fall.get("name")) if t))
        name = next((n for n in (fall.get("id") or "", geteilt) if _ABBRUCH_NAME.fullmatch(n) or _IMPORT_NAME.fullmatch(n)), None)
        if name:
            gefunden[(next((kind.tag for kind in fall), "ok"), name)] += 1
    return gefunden


def _junit_traegt_rot(junit, daten):
    """Trägt die XML einen Abbruch, failure oder error, auch wenn `zaehlung.junit_zahlen` ihr keine Zahlen gibt (etwa `junit_doppelt`)? Eine unlesbare wird hier
    nicht gelesen."""
    if not daten or junit.get("grund") == "junit_unlesbar":
        return False
    return bool(_abbrueche_junit(daten)) or any(teil.tag in ("failure", "error") for teil in ET.fromstring(daten).iter())


def junit_gegen_summe(junit, ausgabe, daten=b"", gruen=False, voll=None):
    """S-929 (h): Nennt die Ausgabe eine Summe `Ran N tests in` (unittest, die letzte gilt) und weicht die Zahl der testcases der JUnit davon ab, ist das Ergebnis
    `{"grund": "junit_abweichung"}`: Der Lauf endet als `fehler`, ist kein Urteil über den Commit und wird nie gezählt. Ohne Summe (pytest) oder ohne Zahlen bleibt
    `junit` wie es ist.
    S-1669: `daten` ist die XML zu den Zahlen. Ein Abbruch in setUpClass, setUpModule, tearDownClass oder tearDownModule steht als testcase mehr darin, der
    Ersatztest eines Importabbruchs zählt in N. Dann müssen die testcases ohne die Abbrüche aus setUp/tearDown genau N sein, alle Abbrüche nach Art und Name
    genau die der Ausgabe und errors, failures und skipped genau die der Summe. Die Zahlen nennen dann auch `abbrueche` (alle, auch die Importabbrüche):
    gelaufen sind tests minus abbrueche. `gruen`: Eine grüne Rückmeldung mit failure, error oder Abbruch in der JUnit zählt nie, auch
    nicht ohne Zahlen. `voll`: die ungekürzte Ausgabe eines roten lokalen Laufs; `ausgabe` ist nur ihr Ende, daraus fehlen bei vielen Namen die ersten Abbrüche.
    Die Summe steht immer in `ausgabe`."""
    abweichung = {"grund": "junit_abweichung"}
    if gruen and isinstance(junit, dict) and (junit.get("fehler") or junit.get("fehlschlaege") or _junit_traegt_rot(junit, daten)):
        return abweichung
    if not isinstance(junit, dict) or "tests" not in junit or not isinstance(ausgabe, str):
        return junit
    in_junit = _abbrueche_junit(daten)
    summen = list(_RAN_SUMME.finditer(ausgabe))
    if not summen:
        return junit
    n = int(summen[-1].group(1))
    genannt = _abbrueche_ausgabe(ausgabe if gruen else voll or ausgabe)
    if not in_junit and not genannt:
        return junit if junit["tests"] == n else abweichung
    ende = _ENDE_SUMME.search(ausgabe, summen[-1].end())
    zusaetzlich = sum(zahl for (_, name), zahl in in_junit.items() if not _IMPORT_NAME.fullmatch(name))  # nur sie stehen neben N
    if ende is None or in_junit != genannt or junit["tests"] - zusaetzlich != n:
        return abweichung
    zahlen = dict(t.split("=", 1) for t in (ende.group(1) or "").split(", ") if "=" in t)
    for art, feld in (("errors", "fehler"), ("failures", "fehlschlaege"), ("skipped", "uebersprungen")):
        if zahlen.get(art, "0") != str(junit.get(feld)):
            return abweichung
    return {**junit, "abbrueche": sum(in_junit.values())}


def befehl_im_container(platforms, definition, teil, rechner=None):
    """Der Befehl im Container von Main (`rechner` None) oder eines Messrechners: der volle Lauf mit `parallel` (S-789) oder die Teilmessung (S-793)."""
    if not teil:
        return container_lauf.befehl_fuer(platforms, definition["befehl"], definition, rechner)
    if teil["art"] == "unittest":
        return container_lauf.teil_befehl(definition["befehl"], prueflauf.unittest_namen(teil["auswahl"]), junit=container_lauf.JUNIT_ZIEL)
    return container_lauf.pytest_teil_befehl(definition["befehl"], teil["auswahl"])


def teil_befund(teil, lauf):
    """S-793 k2: Zahlen und Namen einer Teilmessung aus der Ausgabe des Containers, wie auf Main (`unittest_befund`, `pytest_befund`)."""
    if not teil or lauf.get("ergebnis") not in ("gruen", "rot") or not lauf.get("ausgabe"):
        return lauf
    with tempfile.TemporaryDirectory(prefix="coase-teil-") as ordner:
        datei = Path(ordner) / "lauf.ausgabe"
        datei.write_text(lauf["ausgabe"], encoding="utf-8")
        zahlen = prueflauf.unittest_befund(datei) if teil["art"] == "unittest" else prueflauf.pytest_befund(datei)
    befund = {**(lauf.get("befund") or {}), **zahlen}
    if teil["umsetzung"]:
        befund.update({"neu_in_umsetzung": len(teil["umsetzung"]), "neu_in_umsetzung_dateien": teil["umsetzung"]})
    return {**lauf, "befund": befund}


def uebersprungen_belegt(res):
    """S-1728: {uebersprungen: 0} für den Befund eines grünen Container- oder Fernlaufs, sonst {}. Belegt ist es nur, wenn die geprüfte Meldung 0 nennt und die
    Ausgabe eine Summe mit `OK` ohne Klammer trägt: Der Messausführer meldet 0 auch, wenn er keine Summe findet."""
    zahl = res.get("uebersprungen")
    belegt = res.get("ergebnis") == "gruen" and type(zahl) is int and zahl == 0 and not prueflauf.unittest_summe(res.get("ausgabe") or "")
    return {"uebersprungen": 0} if belegt else {}


def container_messen(kennung, zeile, definition, modell):
    """S-740: der Messlauf im frischen Container (`container_lauf.messen`), angebunden an `ausfuehren`: Export des Commits in den Messraum, seriell im Kern-Budget,
    Rückmeldung gegen Commit und Digest geprüft (`container_lauf.rueckmeldung_pruefen`). Eine abgewiesene Rückmeldung (oder ein abgewiesener Lauf) endet als
    `fehler` mit dem Grund, nie als Ergebnis; Grund aus `OHNE_ERGEBNIS`, die Plattform misst neu. Liefert die Form von `prueflauf.commit_pruefen` und `image_digest`."""
    beginn = time.monotonic()
    repo = kern.home() / "produkte" / zeile["produkt"]
    commit = zeile["commit_hash"]
    try:  # S-789: die Einstellung `parallel` des Main-Containers; ungültig ist ein Fehler ohne Lauf
        befehl = befehl_im_container(modell.get("platforms") or {}, definition, zeile.get("container_teil"))  # S-749: ohne die Listentests; S-793: Teil
    except container_lauf.Abgewiesen as fehler:
        return {"ergebnis": "fehler", "grund": fehler.grund, "ausgabe": "", "dauer_ms": 0, "befund": {}, "image_digest": ""}
    res = container_lauf.messen(modell.get("platforms") or {}, commit, befehl,
                                definition["zeitlimit_s"], lambda ziel: prueflauf._export(repo, commit, ziel),
                                kernbudget.belegen, beginn=lambda ms, ts: gestartet_festhalten(kennung, ms, ts),
                                abbruch=lambda: "stop" if kern.stop_aktiv() else ("abgeloest" if ist_abgeloest(kennung) else None))  # FR-273 B1
    if res["ergebnis"] == "abgebrochen":
        if res["grund"] == "stop":  # wie im Main-Weg: STOP verweigert den Lauf, `ausfuehren` setzt die Anforderung zurück
            raise kern.Verweigert("stop")
        return {"ergebnis": "fehler", "grund": "abgeloest", "ausgabe": "", "dauer_ms": int((time.monotonic() - beginn) * 1000), "befund": {}, "image_digest": ""}
    grund = res["grund"] if res["ergebnis"] == "abgewiesen" else ""
    if not grund and "rueckmeldung" in res:
        grund = container_lauf.rueckmeldung_pruefen(res["rueckmeldung"], commit, _pin(modell)) or ""
    # S-773: Auch ein abgewiesener Lauf behält seine Ausgabe und die Namen der Übersprünge; er bleibt `fehler` ohne Image
    ergebnis = {"ergebnis": "fehler", "grund": grund, "ausgabe": res["ausgabe"]} if grund else {k: res[k] for k in ("ergebnis", "grund", "ausgabe")}
    befund = {"uebersprungene": res["uebersprungene"]} if res.get("uebersprungene") else {}
    if res.get("prozesse") is not None and not grund:  # S-789 k4: die Meldung des Laufs nennt die genutzte Prozesszahl
        befund["prozesse"] = res["prozesse"]
    if not grund:
        befund.update(uebersprungen_belegt(res))
    gewartet =(res.get("rueckmeldung") or {}).get("gewartet_ms")
    gewartet = gewartet if isinstance(gewartet, int) and not grund else 0
    return {**ergebnis, "dauer_ms": int((time.monotonic() - beginn) * 1000) - gewartet, "befund": befund,
            "image_digest": "" if grund else res.get("image_digest", "")}


UEBERTRAGUNG = "messlauf.uebertragung"  # Art der Kettenzeile: was je Fernlauf hinüberging


def fern_messen(kennung, zeile, definition, modell, rechner, adresse, schluesseldatei, runner=subprocess.run, sitzung=None, abbruch=None):
    """S-754: der Messlauf auf einem entfernten Rechner (`fern_lauf.messen`), in der Form von `container_messen`. Hinüber gehen nur Archiv des Commits, Image
    und die Kopfzeile; je Lauf steht das vor dem Senden als `messlauf.uebertragung` in der Kette. S-743: Die Vergabe ruft ihn mit `sitzung` (Herzschlag,
    STOP, Ablösung). Ab dem Start trägt die Zeile rechner, image_digest (der Pin), gestartet und gewartet_ms. S-783: Den Pin als Image des Ergebnisses
    liefert nur `gruen` oder `rot`; ohne Ergebnis bleibt der Digest, den `fern_lauf.messen` nennt (leer, außer die Meldung nennt `zeitlimit`).
    U18: Vor dem Senden fragt er den Rechner nach seinen Images (`fern_lauf.images_am_rechner`); hat der den Pin, geht kein Image mit."""
    if kern.stop_aktiv():
        raise kern.Verweigert("stop")
    beginn = time.monotonic()
    repo = kern.home() / "produkte" / zeile["produkt"]
    commit = zeile["commit_hash"]

    def gestartet(ts):
        if not gestartet_festhalten(kennung, int((time.monotonic() - beginn) * 1000), ts):
            return False
        with kern.transaktion() as db:
            db.execute("UPDATE messlaeufe SET rechner = ?, image_digest = ?, architektur = ? WHERE id = ? AND zustand = 'laeuft'",
                       (rechner, _fern_pin(modell, rechner), _fern_architektur(modell, rechner), kennung))
        return True

    try:  # S-789: die Einstellung `parallel` dieses Rechners; ungültig ist ein Fehler ohne Lauf, nie ein stilles Default
        befehl = befehl_im_container(modell.get("platforms") or {}, definition, zeile.get("container_teil"), rechner)  # S-793: auch die Teilmessung
    except container_lauf.Abgewiesen as fehler:
        return {"ergebnis": "fehler", "grund": fehler.grund, "ausgabe": "", "image_digest": "", "dauer_ms": 0, "befund": {}}
    # U18 k1: vor dem Senden fragen, welche Images der Rechner hat; None (unbekannt) heißt: das Image geht wie bisher mit
    vorhanden = fern_lauf.images_am_rechner(modell.get("platforms") or {}, rechner, adresse, schluesseldatei, runner=runner, abbruch=abbruch)
    res = fern_lauf.messen(modell.get("platforms") or {}, rechner, adresse, schluesseldatei, commit, befehl,
                           definition["zeitlimit_s"], lambda ziel: prueflauf._archiv(repo, commit, ziel),
                           lambda daten: kern.nachweis(UEBERTRAGUNG, {"id": kennung, "story": zeile["story"], "produkt": zeile["produkt"], **daten}, akteur="takt"),
                           beginn=gestartet, runner=runner, sitzung=sitzung, abbruch=abbruch, vorhanden=vorhanden)  # S-784: STOP und Pacht auch vor `docker save`
    if res["grund"] == "stop":  # wie im Container-Weg: `ausfuehren` setzt die Anforderung zurück
        raise kern.Verweigert("stop")
    befund = {"prozesse": res["prozesse"]} if res.get("prozesse") is not None else {}  # S-789 k4
    for schluessel in ("uebersprungene", "uebersprungene_gruende"):  # S-912 (k2): Testnamen und Skip-Gründe einer Abweisung bleiben am Lauf
        if res.get(schluessel):
            befund[schluessel] = res[schluessel]
    befund.update(uebersprungen_belegt(res))
    # S-888: die echte JUnit-XML des Messrechners geht mit zurück; `ausfuehren` nimmt sie wie bei einem lokalen Lauf (ohne sie bleibt es bei der Ersatzdatei)
    return {**{k: res[k] for k in ("ergebnis", "grund", "ausgabe", "image_digest")}, "dauer_ms": int((time.monotonic() - beginn) * 1000), "befund": befund,
            **({"junit": res["junit"]} if res.get("junit") else {})}


# --- S-743: Pacht eines entfernten Rechners ----------------------------------
# Regel: Jede Anforderung hat höchstens einen aktiven Lauf, jeder Rechner höchstens eine Pacht. Die Pacht ist die Zeile in `laeuft` mit dem Rechner und dem
# `begonnen` der Vergabe; ihre Frist ist `zeitlimit_s` ab `gestartet` (S-752, Übertragung und Container-Start darin), ohne Lebenszeichen endet sie früher.
# Was nach ihrem Ende ankommt, zählt nicht.

PACHT = "messlauf.pacht"  # Art der Kettenzeile: an welchen Rechner, mit welcher Frist
PACHT_ABGEWIESEN = "messlauf.pacht_abgewiesen"  # Art der Kettenzeile: Rückmeldung eines abgelösten Pächters, oder kein gültiger Nachweis
HERZSCHLAG_GRENZEN_S = (45, 300)  # so bleibt die Neuvergabe innerhalb von 10 Minuten nach dem letzten Lebenszeichen


def herzschlag_s(m):
    """`messpacht.herzschlag_s` aus dem Modell, sonst None (dann gibt es keine Pacht)."""
    wert = (((m or {}).get("platforms") or {}).get("messpacht") or {}).get("herzschlag_s")
    return wert if type(wert) is int and HERZSCHLAG_GRENZEN_S[0] <= wert <= HERZSCHLAG_GRENZEN_S[1] else None


def _mac_selbst(eintrag):
    """F-215:k1: Eine Adresse auf Loopback oder der Host-Schlüssel von Main ist kein entfernter Rechner."""
    host = eintrag["adresse"].partition("@")[2].casefold().rstrip(".")
    if host == "localhost" or host == "::1" or host.startswith("127.") or host == "0.0.0.0":
        return True
    try:
        eigener = Path("/etc/ssh/ssh_host_ed25519_key.pub").read_text(encoding="utf-8").split()[:2]
    except OSError:
        return False
    return eigener == str(eintrag.get("host_schluessel") or "").split()[:2]


def fern_rechner(m):
    """Die Einträge aus `messrechner`, die für eine Pacht taugen: Kennung, Adresse, Schlüsseldatei, `stichprobe_n` (S-748) und nicht Main selbst. Leer:
    alles bleibt auf Main. U3bb (Festlegung 1): Ein Eintrag mit Feld `port` taugt nicht, ein Port gehört nur zu `linux_pruefort`; so öffnet weder der
    Nachweis vor der Pacht (`ssh_pruefen.pruefen`, ohne Port) noch der Lauf eine Sitzung zu ihm."""
    liste = ((m or {}).get("platforms") or {}).get("messrechner") or []
    if not isinstance(liste, list) or herzschlag_s(m) is None or not container_bereit(m):
        return []
    return [e for e in liste if isinstance(e, dict) and all(isinstance(e.get(f), str) and e[f] for f in ("kennung", "adresse", "schluesseldatei"))
            and e["kennung"] != container_lauf.RECHNER and stichprobe_n(e) is not None and "port" not in e and not _mac_selbst(e)]


def nachweis_am_rechner(modell, eintrag, runner=subprocess.run, abbruch=None, **fristen):
    """F-215:k1: SSH-Nachweis und Einrichtungs-Prüfung, frisch vor jeder Pacht. So gilt er nur für den aktuellen Host-Schlüssel und Schlüssel; nach Widerruf,
    Rückbau oder Schlüsselwechsel gibt es keinen. None oder der Grund, aus dem es keine Pacht gibt.
    S-784: Der Nachweis hat Gesamtfrist und Frist je Probe (`fristen`: gesamtfrist_s, probe_frist_s, uhr); `abbruch()` (STOP, Pacht) gilt vor jeder Probe."""
    skript = fern_lauf.pruefskript()
    try:
        stand = skript.pruefen(modell.get("platforms") or {}, eintrag["kennung"], eintrag["adresse"], os.path.expanduser(eintrag["schluesseldatei"]), runner=runner,
                               abbruch=abbruch, **fristen)
    except skript.Abgewiesen as fehler:
        return str(fehler)
    except (OSError, subprocess.SubprocessError):
        return "rechner_nicht_erreichbar"
    if stand["ergebnis"] != "gruen":
        return "ssh_nachweis_rot"
    return None if stand["einrichtung"] == "gruen" else "einrichtung_rot"


# --- S-1709 (OPL-511): Ein Lauf, der nur auf Main wartet, hält keinen Messrechner leer ----------------------------------------------------------------
# Zustand nur in diesem Prozess (Takt und seine Arbeiter), wie `WARTEND`. Nach einem Neustart ist er leer; das kostet höchstens einen erneuten Versuch.
ABGEWIESEN_PAUSE_S = 60  # so lange gilt ein Rechner nach einem roten Nachweis in der Auswahl als nicht frei; die Vergabe selbst fragt ihn wie bisher
ABGEWIESEN = {}  # Rechner → UHR, bis zu der er nicht als frei zählt
ENTSCHIEDEN = set()  # laufende Messläufe, deren Ort feststeht: Sie beanspruchen keinen Platz eines Messrechners mehr
NICHT_FERN = set()  # nach dem Modell ihres Commits doch nicht fernfähig
GEWICHEN = set()  # einmal zurückgestellt: Sie weichen keinem schwereren Lauf mehr, sonst könnten sie verhungern
ZUSAGE_SCHLOSS = threading.Lock()
ZUGESAGT = {}  # fernfähige Läufe auf dem Weg nach Main, die ihr Kern-Budget noch nicht halten: Messlauf → Prozesse


def _prozesse(m, zeile):
    definition = prueflauf.pruefungen(m).get(zeile["pruefung"]) or {}
    wert = definition.get("prozesse")
    return wert if _ganz(wert, 1, 1024) else 1


def fern_faehig(db, m, zeile):
    """Kann diese Anforderung auf einen Messrechner gehen? Für die Auswahl im Takt, nach dem laufenden Modell; `ausfuehren` prüft genau (Modell des
    Commits, Mac-Liste der Teilmessung). Im Zweifel nein: Dann gilt sie wie bisher als Lauf auf Main."""
    import zustimmung  # spät, wie in `modell_des_commits`
    if (not fernvergabe_aktiv() or zeile["id"] in NICHT_FERN or zeile.get("vergleich") or zeile["produkt"] != zustimmung.ORG_PRODUKT
            or zeile["pruefung"] in (MAC_REST, *LINUX_PARTNER) or MAC_REST not in prueflauf.pruefungen(m)
            or (zeile["angefordert_von"] == "takt" and not im_etappenlauf(db, zeile["id"])) or zwecke(db, zeile["id"]) or _ist_gegenmessung(db, zeile["id"])):
        return False
    definition = prueflauf.pruefungen(m).get(zeile["pruefung"])
    unittest_lauf = prueflauf.unittest_teile(definition) is not None
    if not (unittest_lauf or (_auswahl_lesen(zeile) and prueflauf.ist_pytest(definition))):
        return False
    wunsch = wunsch_stand(db, zeile["id"])
    if wunsch and wunsch["ort"] in ("Main", "Container"):
        return False
    # wie `pacht_vergeben`: nach einem Fernlauf ohne Ergebnis an diesem Commit nur noch Main
    return db.execute("SELECT 1 FROM messlaeufe WHERE produkt = ? AND commit_hash = ? AND pruefung = ? AND zustand = 'fehler' AND rechner NOT IN ('', ?) "
                      "AND id != ?", (zeile["produkt"], zeile["commit_hash"], zeile["pruefung"], container_lauf.RECHNER, zeile["id"])).fetchone() is None


def _fern_offen(db, m):
    """Belegte Läufe dieses Prozesses, die noch einen Messrechner bekommen können, ihn aber noch nicht haben (BF-109 für die Plätze der Messrechner)."""
    with LAUFEND_SCHLOSS:
        eigene = set(LAUFEND)
    offen = set()
    for kennung in eigene - ENTSCHIEDEN:
        zeile = db.execute("SELECT * FROM messlaeufe WHERE id = ?", (kennung,)).fetchone()
        if (zeile and zeile["zustand"] in OFFEN and zeile["rechner"] in (None, "", container_lauf.RECHNER) and fern_faehig(db, m, dict(zeile))):
            offen.add(kennung)
    return offen


def _fern_plaetze(db, m):
    """(freie Plätze aller nutzbaren Messrechner, ob mindestens einer voll ist). Nutzbar: nicht gesperrt und nicht eben abgewiesen."""
    rechner = [e for e in fern_rechner(m) if not gesperrt(db, e["kennung"]) and ABGEWIESEN.get(e["kennung"], 0) <= UHR()]
    frei = sum(max(0, laeufe_je_rechner(e) - db.execute("SELECT COUNT(*) FROM messlaeufe WHERE zustand = 'laeuft' AND rechner = ?",
                                                          (e["kennung"],)).fetchone()[0]) for e in rechner)
    return max(0, frei - len(_fern_offen(db, m))), bool(_voll(db, rechner))


def _main_sofort(kennung, zeile, prozesse, zusagen=False):
    """S-1709: Kann Main diesen Lauf sofort rechnen: freier Platz, freies Kern-Budget und, für eine volle Prüfung bei eingeschalteter Verteilung, keine
    andere volle Prüfung auf Main? `zusagen`: dann gilt das Budget für ihn als vergeben, bis er es hält."""
    with kern.lesen() as db:
        if len(_main_laeufe(db, ohne={kennung} | _fern_offen(db, kern.modell()))) >= slots():
            return False
    if _voll_lauf(zeile) and verteilung_ein() and MAIN_SCHWER_SCHLOSS.locked():
        return False
    with ZUSAGE_SCHLOSS:
        darf = kernbudget.sofort(prozesse, zeile["angefordert"], [n for k, n in ZUGESAGT.items() if k != kennung],
                                 vorrang=vorrang_jetzt(zeile, kern.modell()))
        if darf and zusagen:
            ZUGESAGT[kennung] = prozesse
    return darf


def _zusage_ende(kennung):
    with ZUSAGE_SCHLOSS:
        ZUGESAGT.pop(kennung, None)


def _main_ort(kennung, zeile, prozesse):
    """S-1709 (k2): Ein fernfähiger Lauf ohne Messrechner. True: Er geht jetzt nach Main. False: Er bleibt angefordert. Main, wenn Main ihn sofort rechnet;
    auch dann, wenn ein Platz auf Main frei und kein Messrechner voll ist (keiner nutzbar: Er reiht sich wie bisher in das Kern-Budget ein)."""
    if _main_sofort(kennung, zeile, prozesse, zusagen=True):
        return True
    m = kern.modell()
    with kern.lesen() as db:
        if len(_main_laeufe(db, ohne={kennung} | _fern_offen(db, m))) >= slots():
            return False
        return not _voll(db, [e for e in fern_rechner(m) if not gesperrt(db, e["kennung"])])


def _zuruecksetzen(kennung, zeile):
    """S-1709 (k2): wie nach STOP wieder `angefordert`, mit derselben Anforderungszeit und damit demselben Platz in der Reihenfolge."""
    GEWICHEN.add(kennung)
    with transaktion_wartend(kennung) as db:
        db.execute("UPDATE messlaeufe SET zustand = 'angefordert', begonnen = NULL, gestartet = NULL, gewartet_ms = 0, rechner = ?, image_digest = '', architektur = ? "
                   "WHERE id = ? AND zustand = 'laeuft' AND begonnen = ?",
                   (container_lauf.RECHNER, container_lauf.RECHNER_ARCHITEKTUR, kennung, zeile["begonnen"]))
    return {"id": kennung, "story": zeile["story"], "pruefung": zeile["pruefung"], "commit": zeile["commit_hash"], "zustand": "angefordert",
            "grund": WARTET_AUF_PLATZ, "dauer_ms": 0}


def pacht_vergeben(m, kennung, zeile, pruefen=None, ausser="", gezogen=""):
    """Vergibt der laufenden Anforderung `kennung` einen freien Rechner und liefert dessen Eintrag, sonst None (dann misst Main). Nicht an einen Rechner,
    der schon eine Pacht hält, und gar nicht, wenn an diesem Commit schon ein Fernlauf dieser Prüfung ohne Ergebnis blieb. `begonnen` steht in `zeile`.
    S-782: Bei ausgeschalteter Fernvergabe keine Pacht und keine Verbindung zu einem Rechner.
    U13bc (F2, Eintrag 116), nur für die Gegenmessung: `ausser` ist der Erstmessende, er bekommt nie die Pacht; `gezogen` ist dessen gezogener Lauf
    (`fehler`/`gegenmessung_offen`), der als einziger Fernlauf ohne Ergebnis die Vergabe nicht sperrt."""
    if not fernvergabe_aktiv():
        return None
    for eintrag in fern_rechner(m):
        if ausser and eintrag["kennung"] == ausser:
            continue
        with kern.transaktion() as db:
            if db.execute("SELECT 1 FROM messlaeufe WHERE produkt = ? AND commit_hash = ? AND pruefung = ? AND zustand = 'fehler' AND rechner NOT IN ('', ?) "
                          "AND id != ?", (zeile["produkt"], zeile["commit_hash"], zeile["pruefung"], container_lauf.RECHNER, gezogen)).fetchone():
                return None
            stichproben_abgleichen(db)  # S-748: auch eine abgelöste oder abgebrochene Gegenmessung ist damit ausgewertet
            if gesperrt(db, eintrag["kennung"]):
                continue
            # Platz belegen, bevor der Nachweis läuft: Zwei Arbeiter bekommen nie denselben Platz (S-796: bis zu `laeufe` je Rechner)
            if db.execute("UPDATE messlaeufe SET rechner = ?, architektur = ? WHERE id = ? AND zustand = 'laeuft' AND "
                          "(SELECT COUNT(*) FROM messlaeufe WHERE zustand = 'laeuft' AND rechner = ?) < ?",
                          (eintrag["kennung"], str(eintrag.get("architektur") or ""), kennung, eintrag["kennung"], laeufe_je_rechner(eintrag))).rowcount != 1:
                continue
        def abbruch(eintrag=eintrag):  # S-784: STOP und Pacht gelten zwischen den Proben des Nachweises
            if kern.stop_aktiv():
                return "stop"
            with kern.lesen() as db:
                return None if pacht_gueltig(db, kennung, eintrag["kennung"], zeile["begonnen"]) else ABGELOEST
        grund = (pruefen or functools.partial(nachweis_am_rechner, abbruch=abbruch))(m, eintrag)
        if grund:
            with kern.transaktion() as db:
                db.execute("UPDATE messlaeufe SET rechner = ?, architektur = ? WHERE id = ? AND zustand = 'laeuft'",
                           (container_lauf.RECHNER, container_lauf.RECHNER_ARCHITEKTUR, kennung))
                if grund != "stop":
                    kern.nachweis(PACHT_ABGEWIESEN, {"id": kennung, "story": zeile["story"], "rechner": eintrag["kennung"], "grund": grund}, akteur="takt", db=db)
            if grund == "stop":  # wie im Fernlauf: `ausfuehren` setzt die Anforderung zurück
                raise kern.Verweigert("stop")
            ABGEWIESEN[eintrag["kennung"]] = UHR() + ABGEWIESEN_PAUSE_S  # S-1709: nur für die Auswahl im Takt
            continue
        return eintrag
    return None


WARTEN_S_VORGABE = 60  # S-796 k4: ohne `warten_s` im Modell
WARTEN_TAKT_S = 2
WARTEN_SCHLOSS = threading.Lock()
WARTEND = {}  # S-796 k2: Läufe dieses Prozesses, die auf einen Messrechner warten, mit erwarteter Dauer in ms
UHR = time.monotonic
SCHLAFEN = time.sleep


def _ganz(wert, von, bis):
    return isinstance(wert, int) and not isinstance(wert, bool) and von <= wert <= bis


def laeufe_je_rechner(eintrag):
    """S-796 k1: `laeufe` je Rechner (1 bis 64), die Zahl gleichzeitiger Läufe; fehlt oder ungültig, gilt 1."""
    wert = eintrag.get("laeufe")
    return wert if _ganz(wert, 1, 64) else 1


def warten_s(rechner):
    """S-796 k4: Wartezeit vor Main, das Größte aus `warten_s` (0 bis 600) der vergabefähigen Rechner, ohne Angabe 60; ohne Rechner 0.
    Ein eigener Schlüssel neben `messrechner` ginge nicht: ein Abschnitt trägt genau seinen Schlüssel."""
    if not rechner:
        return 0
    werte = [e["warten_s"] for e in rechner if _ganz(e.get("warten_s"), 0, 600)]
    return max(werte) if werte else WARTEN_S_VORGABE


def erwartete_dauer_ms(db, pruefung):
    """S-796 k2: Mittel der Dauer der letzten fünf grünen vollen Läufe derselben Prüfung, ohne solche 0."""
    werte = [z[0] for z in db.execute("SELECT dauer_ms FROM messlaeufe WHERE pruefung = ? AND zustand = 'gruen' AND auswahl = '' AND vergleich = '' "
                                       "AND dauer_ms > 0 ORDER BY rowid DESC LIMIT 5", (pruefung,))]
    return sum(werte) / len(werte) if werte else 0


def _voll(db, rechner):
    """Die vergabefähigen Rechner, deren Plätze alle belegt sind (nicht gesperrt)."""
    return [e for e in rechner if not gesperrt(db, e["kennung"])
            and db.execute("SELECT COUNT(*) FROM messlaeufe WHERE zustand = 'laeuft' AND rechner = ?", (e["kennung"],)).fetchone()[0] >= laeufe_je_rechner(e)]


def _schwerer_wartet(kennung, dauer):
    with WARTEN_SCHLOSS:
        return any(d > dauer for k, d in WARTEND.items() if k != kennung)


def pacht_mit_warten(m, kennung, zeile, pruefen=None, ausser="", gezogen="", lage=None):
    """S-796: wie `pacht_vergeben`, aber ist jeder freie Platz belegt, wartet der Lauf bis `warten_s` auf einen frei werdenden Platz (k4) und geht erst
    danach auf Main. Wartet ein Lauf mit größerer erwarteter Dauer, geht dieser Lauf sofort auf Main (k2): Schwere Läufe gehen bevorzugt entfernt.
    Neue Versuche gelten nur den vollen Rechnern; ein Rechner, der abgewiesen hat, wird nicht erneut gefragt. Pacht, Nachweis und Fallback bleiben in
    `pacht_vergeben`. U13bc: `ausser` und `gezogen` wie dort; der Erstmessende zählt auch beim Warten nicht mit.
    U13be (Festlegung 2): `lage` (ein dict, nur für die Gegenmessung) bekommt bei None das Feld `wartet`: wahr, wenn nur das Warten die Pacht verhinderte
    (ein schwererer Lauf wartet und es gibt einen ungesperrten Rechner außer `ausser`, oder die Frist lief ab, während Rechner voll waren); sonst falsch."""
    if not fernvergabe_aktiv():
        return None
    if lage is None and _teil_weicht(kennung, zeile):  # S-1312 Regel 1; nie für die Gegenmessung
        return None
    rechner = [e for e in fern_rechner(m) if not (ausser and e["kennung"] == ausser)]
    with kern.lesen() as db:
        dauer = erwartete_dauer_ms(db, zeile["pruefung"])
    frist = UHR() + warten_s(rechner)
    modell = m
    try:
        while True:
            if kennung not in GEWICHEN and _schwerer_wartet(kennung, dauer):
                if lage is not None:
                    with kern.lesen() as db:
                        lage["wartet"] = any(not gesperrt(db, e["kennung"]) for e in rechner)
                return None
            pacht = pacht_vergeben(modell, kennung, zeile, pruefen=pruefen, ausser=ausser, gezogen=gezogen)
            if pacht:
                return pacht
            with kern.lesen() as db:
                if db.execute("SELECT 1 FROM messlaeufe WHERE id = ? AND zustand = 'laeuft' AND rechner = ? AND begonnen = ?",
                              (kennung, container_lauf.RECHNER, zeile["begonnen"])).fetchone() is None:
                    return None  # abgelöst oder beendet
                voll = _voll(db, rechner)
            if not voll or UHR() >= frist:
                if lage is not None:
                    lage["wartet"] = bool(voll)
                return None
            if kern.stop_aktiv():
                raise kern.Verweigert("stop")
            if zeile.get("main_sofort") and not zeile["main_sofort"]():
                return None  # S-1709: Nicht hier warten; `ausfuehren` stellt den Lauf zurück, er belegt dann keinen Platz
            with WARTEN_SCHLOSS:
                WARTEND[kennung] = dauer
            plattformen = {**(modell.get("platforms") or {}), "messrechner": voll}
            modell = {**modell, "platforms": plattformen}
            SCHLAFEN(max(0, min(WARTEN_TAKT_S, frist - UHR())))
    finally:
        with WARTEN_SCHLOSS:
            WARTEND.pop(kennung, None)


def pacht_gueltig(db, kennung, rechner, begonnen):
    """Hält dieser Pächter die Zeile noch?"""
    return db.execute("SELECT 1 FROM messlaeufe WHERE id = ? AND zustand = 'laeuft' AND rechner = ? AND begonnen = ?", (kennung, rechner, begonnen)).fetchone() is not None


def pacht_messen(kennung, zeile, definition, m, eintrag, runner=subprocess.run, sitzung=None):
    """Der Fernlauf unter der Pacht: Frist und Rechner in die Kette, dann `fern_messen` mit Herzschlag, STOP und Ablösung."""
    intervall = herzschlag_s(m)
    with kern.transaktion() as db:
        kern.nachweis(PACHT, {"id": kennung, "story": zeile["story"], "rechner": eintrag["kennung"], "commit": zeile["commit_hash"],
                              "frist_s": definition["zeitlimit_s"], "herzschlag_s": intervall}, akteur="takt", db=db)

    def abbruch():
        if kern.stop_aktiv():
            return "stop"
        with kern.lesen() as db:
            return None if pacht_gueltig(db, kennung, eintrag["kennung"], zeile["begonnen"]) else ABGELOEST

    return fern_messen(kennung, zeile, definition, m, eintrag["kennung"], eintrag["adresse"], os.path.expanduser(eintrag["schluesseldatei"]), runner=runner,
                       sitzung=sitzung or functools.partial(fern_lauf.mit_herzschlag, herzschlag_s=intervall, abbruch=abbruch), abbruch=abbruch)


def _neu_auf_main(db, zeile):
    """S-743, S-877 (Z-44, Eintrag 121): Ein Fernlauf ohne Ergebnis hält die Anforderung nicht fest. Ein neuer Lauf mit demselben Auftrag und derselben
    Anforderungszeit, den `pacht_vergeben` an keinen Rechner mehr gibt; er läuft auf Main, dem eigenen Rechner, nie auf dem Mac. Vor `_beenden` aufrufen: So bleibt die Anforderung offen (Vormerkung, Wecken)."""
    eintrag = {"id": zeile["story"], "runde": zeile["runde"], "team": zeile["team"]}
    # S-793: eine Teilmessung bleibt eine Teilmessung, und ein Lauf des Etappenlaufs bleibt dessen Messung (sonst läse er nur das Ende ohne Ergebnis)
    neu = _anlegen(db, eintrag, zeile["angefordert_von"], zeile["produkt"], zeile["commit_hash"], zeile["pruefung"], _auswahl_lesen(zeile),
                   voll_grund=_befund(zeile, True).get(VOLL_GRUND, ""))["id"]
    db.execute("UPDATE messlaeufe SET angefordert = ? WHERE id = ?", (zeile["angefordert"], neu))
    db.execute("UPDATE etappenlauf_messungen SET messlauf = ? WHERE messlauf = ?", (neu, zeile["id"]))
    return neu


# --- S-748 (Z-42:k13): Stichprobe, Gegenmessung und Sperre -------------------
# Gezogen wird der erste Fernlauf mit Ergebnis nach Einrichtung (neuer Host-Schlüssel) oder Entsperrung und danach jeder n-te (`stichprobe_n` des Rechners).
# Ein gezogener Lauf steht als `fehler`/`gegenmessung_offen`; sein Ergebnis steht nur in `messlauf_stichproben`. Dieselbe Anforderung läuft als
# Gegenmessung im Container des Firmenrechners (`_neu_auf_main`). Erst bei Gleichheit bekommt der gezogene Lauf sein Ergebnis, bei Abweichung ist der
# Rechner gesperrt. Verglichen werden Zustand, Testzahl und Namen der roten Tests, nie die Dauer.
# U13bc (F2 = (a), Gruender 13.12., Eintrag 116): Der Ort der Gegenmessung hängt an genau einer Weiche (`gegenmessung_ort`): Mit Docker am Firmenrechner (macos)
# misst der Container von Main gegen (Container gegen Container, unverändert); ohne Docker (linux, wsl, unbekannte Betriebsart) ein Messrechner
# ungleich dem Erstmessenden unter eigener Pacht (Fernlauf gegen Fernlauf). Bekommt die Gegenmessung dort keinen Rechner, endet sie als `fehler`/
# `gegenmessung_ohne_rechner`, und der gezogene Lauf zählt nie. Eine Gegenmessung auf dem Rechner des Erstmessenden zählt nie als Vergleich. S-748 bleibt
# sonst unverändert streng: Ziehung, Vergleich, Sperre und Entsperrung wie oben.
# U13be (Nachbesserung nach blinder Prüfung): Eine Gegenmessung auf einem Messrechner zählt nur als Gegenmessung zu ihrer gezogenen Erstmessung, nie selbst
# als Ergebnis ihres Rechners, den niemand gezogen hat: Sie endet als `fehler`/`nur_gegenmessung` (in OHNE_ERGEBNIS), ihr Ergebnis steht im Befund und
# nur der Vergleich liest es (`_gegen_ergebnis`). Wartet die Gegenmessung nur auf einen Platz (schwererer Lauf, alle Plätze belegt), bleibt sie angefordert
# (`gegenmessung_wartet`); endgültig `gegenmessung_ohne_rechner` nur ohne ungesperrten zweiten Messrechner, ohne Nachweis oder bei gesperrter Vergabe.

STICHPROBE = "messlauf.stichprobe"  # Art der Kettenzeile: Ziehung und Auswertung
SPERRE = "messlauf.rechner_gesperrt"
ENTSPERRT = "messlauf.rechner_entsperrt"
STICHPROBE_N_GRENZEN = (1, 10)
GEGEN_CONTAINER, GEGEN_ANDERER_RECHNER = "container_des_firmenrechners", "anderer_messrechner"  # U13bc: die beiden Orte der Gegenmessung


def gegenmessung_ort():
    """U13bc (F2 = (a), Eintrag 116): wo die Gegenmessung einer Stichprobe läuft. GEGEN_CONTAINER, wenn dieser Rechner Docker hat
    (`container_lauf.docker_auf_diesem_rechner`, genau unter macos), sonst GEGEN_ANDERER_RECHNER. Liest bei jedem Aufruf neu, ohne Cache, Umgebungsvariable
    oder Schalter; eine unbekannte Betriebsart hat kein Docker und misst darum ebenfalls auf einem anderen Messrechner (der Container wäre dort nie ein
    Ergebnis, `kein_docker_auf_diesem_rechner`)."""
    return GEGEN_CONTAINER if container_lauf.docker_auf_diesem_rechner() else GEGEN_ANDERER_RECHNER


def _gezogen_zu(db, kennung):
    """U13bc: {messlauf, rechner} der Ziehung, deren Gegenmessung `kennung` ist, sonst None."""
    zeile = db.execute("SELECT messlauf, rechner FROM messlauf_stichproben WHERE gegen = ? AND gezogen = 1", (kennung,)).fetchone()
    return dict(zeile) if zeile else None


def _gegenmessung_zurueck(kennung, zeile, gezogen):
    """U13be (Festlegung 2): Die Gegenmessung `kennung` bekam nur wegen des Wartens keinen Messrechner (`pacht_mit_warten`, `lage`). Sie endet nicht, sondern
    steht wieder als `angefordert` (wie nach STOP, solange diese Pacht sie hält) und wird im nächsten Durchgang wieder versucht; die Ziehung bleibt offen.
    Kette: `messlauf.stichprobe` mit `stand` offen und `gegenmessung` GEGENMESSUNG_WARTET. Antwort mit `grund` GEGENMESSUNG_WARTET."""
    with kern.transaktion() as db:
        if db.execute("UPDATE messlaeufe SET zustand = 'angefordert', begonnen = NULL, gestartet = NULL, gewartet_ms = 0, rechner = ?, image_digest = '', architektur = ? "
                      "WHERE id = ? AND zustand = 'laeuft' AND begonnen = ?",
                      (container_lauf.RECHNER, container_lauf.RECHNER_ARCHITEKTUR, kennung, zeile["begonnen"])).rowcount == 1:
            kern.nachweis(STICHPROBE, {"id": gezogen["messlauf"], "gegen": kennung, "rechner": gezogen["rechner"], "stand": "offen",
                                       "gegenmessung": GEGENMESSUNG_WARTET}, akteur="takt", db=db)
    return {"id": kennung, "story": zeile["story"], "pruefung": zeile["pruefung"], "commit": zeile["commit_hash"], "zustand": "angefordert",
            "grund": GEGENMESSUNG_WARTET, "dauer_ms": 0}


def stichprobe_n(eintrag):
    """`stichprobe_n` eines Eintrags in `messrechner`, sonst None (dann gibt es keine Pacht)."""
    wert = eintrag.get("stichprobe_n")
    return wert if type(wert) is int and STICHPROBE_N_GRENZEN[0] <= wert <= STICHPROBE_N_GRENZEN[1] else None


def gesperrt(db, rechner):
    return db.execute("SELECT 1 FROM messrechner_sperren WHERE rechner = ? AND entsperrt = ''", (rechner,)).fetchone() is not None


def _epoche(db, eintrag):
    """Neu nach jeder Einrichtung (Host-Schlüssel) und jeder Entsperrung."""
    entsperrt = db.execute("SELECT COUNT(*) AS n FROM messrechner_sperren WHERE rechner = ? AND entsperrt != ''", (eintrag["kennung"],)).fetchone()["n"]
    return f"{eintrag.get('host_schluessel') or ''}#{entsperrt}"


def stichprobe_ziehen(db, eintrag):
    """Ist der nächste Fernlauf mit Ergebnis dieses Rechners zu ziehen? Eine Ziehung ohne Gegenmessung zählt nicht: Dann wird erneut gezogen."""
    seither = 0
    for probe in db.execute("SELECT gezogen, stand FROM messlauf_stichproben WHERE rechner = ? AND epoche = ? ORDER BY rowid DESC",
                            (eintrag["kennung"], _epoche(db, eintrag))).fetchall():
        if not probe["gezogen"]:
            seither += 1
        elif probe["stand"] != "ohne_gegenmessung":
            return seither >= stichprobe_n(eintrag) - 1
    return True


def _stichprobe_festhalten(db, kennung, eintrag, gezogen, ergebnis, grund, gegen):
    db.execute("INSERT INTO messlauf_stichproben (messlauf, rechner, epoche, gezogen, ergebnis, grund, gegen, stand) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
               (kennung, eintrag["kennung"], _epoche(db, eintrag), int(gezogen), ergebnis, grund, gegen, "offen" if gezogen else ""))
    if gezogen:
        kern.nachweis(STICHPROBE, {"id": kennung, "gegen": gegen, "rechner": eintrag["kennung"], "stand": "offen"}, akteur="takt", db=db)


def _ist_gegenmessung(db, kennung):
    return db.execute("SELECT 1 FROM messlauf_stichproben WHERE gegen = ?", (kennung,)).fetchone() is not None


# --- OPL-250 (S-1072, F-305 k5): Wunschläufe mit Frist und Rückfall; eigener Zustand der Gegenmessung ------------------------------------------------
# Eine Messanforderung nennt einen Wunsch-Rechner (MR1, MR2, Main oder Container) und eine Frist in Sekunden. Bis zum Fristablauf versucht der Lauf genau
# diesen Ort; danach (oder wenn der Wunsch nicht zu bekommen ist) gilt der feste Rückfall `WUNSCH_RUECKFALL`, nie ein Warten ohne Ende und nie ein Fehler.
# Der Wunsch ändert nichts am Zustand des Laufs und nichts an der Gegenmessung (S-748): Sie bleibt eine Gegenmessung und misst nie auf dem Rechner der
# Erstmessung; ihr Anzeige-Zustand ist `gegenmessung` (Feld `anzeige_zustand`), solange sie nicht beendet ist, danach der Zustand des Laufs.
WUNSCH_ORTE = ("MR1", "MR2", "Main", "Container")
WUNSCH_RUECKFALL = "Main"  # fest: der eigene Rechner, bei dem es keine Pacht gibt
WUNSCH_FRIST_S = (1, 3600)
WUNSCH_ANGELEGT, WUNSCH_ERFUELLT, WUNSCH_RUECKGEFALLEN = "offen", "erfuellt", "rueckfall"
WUNSCH = "messlauf.wunsch"  # Art der Kettenzeile
GEGENMESSUNG_ZUSTAND = "gegenmessung"
WUNSCH_TABELLE = ("CREATE TABLE IF NOT EXISTS messlauf_wuensche (messlauf TEXT PRIMARY KEY, wunsch TEXT NOT NULL, frist TEXT NOT NULL, angelegt TEXT NOT NULL, "
                  "stand TEXT NOT NULL DEFAULT 'offen')")  # lazy: der Schema-Stand von kern.py bleibt unberührt


def wunsch_pruefen(wunsch, frist_s):
    """Der Wunsch als Eintrag aus WUNSCH_ORTE (ohne Rücksicht auf Groß- und Kleinschreibung) und die Frist als ganze Sekunden; sonst Verweigerung."""
    ort = next((o for o in WUNSCH_ORTE if o.casefold() == str(wunsch).strip().casefold()), None)
    if ort is None:
        raise kern.Verweigert("wunsch_ungueltig", erlaubt=list(WUNSCH_ORTE))
    if not _ganz(frist_s, *WUNSCH_FRIST_S):
        raise kern.Verweigert("wunsch_frist_ungueltig", erlaubt_s=list(WUNSCH_FRIST_S))
    return ort


def wunsch_setzen(db, kennung, wunsch, frist_s, jetzt=None):
    """Hält den Wunsch einer angeforderten Zeile fest (Tabelle und Kette). `jetzt` ist ein datetime, sonst die Uhr der Plattform."""
    ort = wunsch_pruefen(wunsch, frist_s)
    db.execute(WUNSCH_TABELLE)
    angelegt = jetzt or datetime.now(timezone.utc)
    frist = (angelegt + timedelta(seconds=frist_s)).isoformat(timespec="seconds")
    db.execute("INSERT OR REPLACE INTO messlauf_wuensche (messlauf, wunsch, frist, angelegt, stand) VALUES (?, ?, ?, ?, ?)",
               (kennung, ort, frist, angelegt.isoformat(timespec="seconds"), WUNSCH_ANGELEGT))
    kern.nachweis(WUNSCH, {"id": kennung, "wunsch": ort, "frist": frist, "rueckfall": WUNSCH_RUECKFALL}, akteur="takt", db=db)
    return {"wunsch": ort, "frist": frist, "stand": WUNSCH_ANGELEGT, "rueckfall": WUNSCH_RUECKFALL}


def wunsch_stand(db, kennung, jetzt=None):
    """{wunsch, frist, stand, ort, rueckfall} oder None ohne Wunsch. `ort` ist der Ort, an dem der Lauf jetzt gesucht wird: der Wunsch bis zum Fristablauf
    (und solange nicht zurückgefallen), danach der feste Rückfall; `stand` wird dabei nicht verändert (siehe `wunsch_festhalten`)."""
    try:
        z = db.execute("SELECT * FROM messlauf_wuensche WHERE messlauf = ?", (kennung,)).fetchone()
    except sqlite3.OperationalError:  # die Tabelle entsteht erst mit dem ersten Wunsch (`wunsch_setzen`)
        return None
    if z is None:
        return None
    jetzt = jetzt or datetime.now(timezone.utc)
    abgelaufen = datetime.fromisoformat(z["frist"]) <= jetzt
    ort = WUNSCH_RUECKFALL if z["stand"] == WUNSCH_RUECKGEFALLEN or (z["stand"] == WUNSCH_ANGELEGT and abgelaufen) else z["wunsch"]
    return {"wunsch": z["wunsch"], "frist": z["frist"], "stand": z["stand"], "abgelaufen": abgelaufen, "ort": ort, "rueckfall": WUNSCH_RUECKFALL}


def wunsch_festhalten(db, kennung, stand, grund=""):
    """Setzt den Stand des Wunsches (erfuellt oder rueckfall) einmal und schreibt ihn in die Kette; ein gesetzter Stand bleibt."""
    if db.execute("UPDATE messlauf_wuensche SET stand = ? WHERE messlauf = ? AND stand = ?", (stand, kennung, WUNSCH_ANGELEGT)).rowcount:
        if stand == WUNSCH_ERFUELLT:
            kern.nachweis("messlauf.wunsch_erfuellt", {"id": kennung, "grund": grund}, akteur="takt", db=db)
        else:
            kern.nachweis("messlauf.wunsch_rueckfall", {"id": kennung, "grund": grund}, akteur="takt", db=db)


def wunsch_modell(m, ort, frist_s):
    """Das Modell mit genau dem gewünschten Messrechner (Kennung wie `ort`, ohne Rücksicht auf Groß- und Kleinschreibung) und einer Wartezeit höchstens bis
    zur Frist; None, wenn es diesen Rechner nicht gibt (dann gilt der Rückfall)."""
    rechner = [e for e in fern_rechner(m) if e["kennung"].casefold() == ort.casefold()]
    if not rechner:
        return None
    eintrag = {**rechner[0], "warten_s": max(0, min(warten_s(rechner), int(frist_s)))}
    return {**m, "platforms": {**(m.get("platforms") or {}), "messrechner": [eintrag]}}


def wunsch_pacht(m, kennung, zeile, jetzt=None):
    """Die Pacht für `ausfuehren` unter einem Wunsch: Main und Container kennen keine Pacht (None, der Lauf läuft wie dort üblich); bei MR1 oder MR2 wird
    nur dieser Rechner bis zum Fristablauf gefragt. Gibt es ihn nicht, ist er voll oder abgelehnt oder ist die Frist um, gilt der feste Rückfall (Main,
    keine Pacht). Ohne Wunsch wie bisher `pacht_mit_warten`."""
    with kern.lesen() as db:
        stand = wunsch_stand(db, kennung, jetzt)
    if stand is None:
        return pacht_mit_warten(m, kennung, zeile)
    if stand["ort"] == "Container" and not container_bereit(m):  # BF-498: kein Container ohne Pin, dann gilt der feste Rückfall Main
        with kern.transaktion() as db:
            wunsch_festhalten(db, kennung, WUNSCH_RUECKGEFALLEN, "container_nicht_moeglich")
        return None
    if stand["ort"] in ("Main", "Container"):
        grund ="frist_abgelaufen" if stand["abgelaufen"] and stand["wunsch"] != stand["ort"] else "gewuenscht"
        with kern.transaktion() as db:
            wunsch_festhalten(db, kennung, WUNSCH_ERFUELLT if grund == "gewuenscht" else WUNSCH_RUECKGEFALLEN, grund)
        return None
    rest = max(0, (datetime.fromisoformat(stand["frist"]) - (jetzt or datetime.now(timezone.utc))).total_seconds())
    modell = wunsch_modell(m, stand["wunsch"], rest)
    pacht = pacht_mit_warten(modell, kennung, zeile) if modell else None
    with kern.transaktion() as db:
        if pacht:
            wunsch_festhalten(db, kennung, WUNSCH_ERFUELLT, "rechner_bekommen")
        else:
            wunsch_festhalten(db, kennung, WUNSCH_RUECKGEFALLEN, "rechner_nicht_zu_haben" if modell else "rechner_unbekannt")
    return pacht


def anzeige_zustand(db, zeile):
    """Eigener Zustand der Gegenmessung: `gegenmessung`, solange der Lauf offen ist (angefordert, laeuft); danach der Zustand der Zeile."""
    if zeile["zustand"] in OFFEN and _ist_gegenmessung(db, zeile["id"]):
        return GEGENMESSUNG_ZUSTAND
    return zeile["zustand"]


def _wunsch_anzeige(db, zeile):
    stand = wunsch_stand(db, zeile["id"])
    return {"anzeige_zustand": anzeige_zustand(db, zeile), **({"wunsch": stand} if stand else {})}


def _testzahl_und_namen(ausgabe):
    with tempfile.NamedTemporaryFile() as datei:
        datei.write((ausgabe or "").encode("utf-8", errors="replace"))
        datei.flush()
        befund = prueflauf.unittest_befund(datei.name)
    return befund.get("tests"), sorted(befund.get("namen") or [])


def _gegen_ergebnis(gegen):
    """U13be (Festlegung 1): das Ergebnis einer beendeten Gegenmessung für den Vergleich, sonst ''. Im Container von Main ihr Zustand (gruen, rot); auf einem
    Messrechner (`fehler`/NUR_GEGENMESSUNG) das Ergebnis aus ihrem Befund (GEGEN_BEFUND). Alles andere hat kein Ergebnis."""
    if gegen["zustand"] in ("gruen", "rot"):
        return gegen["zustand"]
    if gegen["zustand"] != "fehler" or gegen["grund"] != NUR_GEGENMESSUNG or gegen["rechner"] in (None, "", container_lauf.RECHNER):
        return ""
    wert = _befund(gegen, True).get(GEGEN_BEFUND)
    return wert.get("ergebnis", "") if isinstance(wert, dict) else ""


def _partner_nach_stichprobe(db, kennung):
    """S-1333: Der gezogene Lauf zählt erst jetzt; `ausfuehren` hatte ihn als `fehler`/`gegenmessung_offen` beendet und darum keine Partner angefordert.
    Dieselben Bedingungen wie dort: grün, mit Image, voll, kein Vergleich, kein Etappenlauf; dazu nicht an einer verworfenen Story. Doppelt entsteht
    nichts (`_partner_da`)."""
    zeile = db.execute("SELECT * FROM messlaeufe WHERE id = ?", (kennung,)).fetchone()
    if (zeile is None or zeile["zustand"] != "gruen" or not zeile["image_digest"] or zeile["vergleich"] or _auswahl_lesen(zeile)
            or (zeile["angefordert_von"] == "takt" and im_etappenlauf(db, kennung)) or _story_verworfen(db, zeile)):
        return
    _partner_sichern(db, zeile)


def stichproben_abgleichen(db):
    """Wertet jede offene Ziehung aus, deren Gegenmessung beendet ist. Ohne Ergebnis im Container von Main (`fehler`, abgelöst, kein Image) gibt es keinen
    Vergleich: `ohne_gegenmessung`, der gezogene Lauf zählt nie. Jede Auswertung steht in der Kette. U13bc (F2): Ebenso ohne Vergleich bleibt eine
    Gegenmessung auf dem Rechner des Erstmessenden (Fernlauf gegen Fernlauf nur auf einem anderen Messrechner).
    U13be (Festlegung 1): Eine Gegenmessung auf einem Messrechner steht als `fehler`/NUR_GEGENMESSUNG; verglichen wird ihr Ergebnis aus dem Befund
    (`_gegen_ergebnis`), sie selbst zählt nie."""
    for probe in db.execute("SELECT * FROM messlauf_stichproben WHERE gezogen = 1 AND stand = 'offen' ORDER BY rowid").fetchall():
        gegen = db.execute("SELECT zustand, grund, befund, ausgabe, image_digest, rechner FROM messlaeufe WHERE id = ?", (probe["gegen"],)).fetchone()
        if gegen is None or gegen["zustand"] in OFFEN:
            continue
        abweichungen = []
        ergebnis = _gegen_ergebnis(gegen)
        if (ergebnis not in ("gruen", "rot") or not gegen["image_digest"] or not fernvergabe_aktiv()  # S-782: aus heißt kein Vergleich
                or gegen["rechner"] == probe["rechner"]):  # U13bc: derselbe Rechner misst sich nicht selbst gegen
            stand = "ohne_gegenmessung"
        else:
            lauf = db.execute("SELECT ausgabe FROM messlaeufe WHERE id = ?", (probe["messlauf"],)).fetchone()
            fern_zahl, fern_namen = _testzahl_und_namen(lauf["ausgabe"])
            mac_zahl, mac_namen = _testzahl_und_namen(gegen["ausgabe"])
            abweichungen = [art for art, gleich in (("zustand", probe["ergebnis"] == ergebnis), ("testzahl", fern_zahl == mac_zahl),
                                                    ("rote_tests", fern_namen == mac_namen)) if not gleich]
            stand = "abweichend" if abweichungen else "gleich"
        db.execute("UPDATE messlauf_stichproben SET stand = ? WHERE messlauf = ?", (stand, probe["messlauf"]))
        kern.nachweis(STICHPROBE, {"id": probe["messlauf"], "gegen": probe["gegen"], "rechner": probe["rechner"], "stand": stand,
                                   "abweichungen": abweichungen,
                                   **({"gegen_rechner": gegen["rechner"], "gegen_ergebnis": ergebnis} if gegen["grund"] == NUR_GEGENMESSUNG else {})},
                      akteur="takt", db=db)
        if stand == "gleich":  # erst jetzt zählt der gezogene Lauf
            db.execute("UPDATE messlaeufe SET zustand = ?, grund = ? WHERE id = ? AND grund = ?",
                       (probe["ergebnis"], probe["grund"], probe["messlauf"], GEGENMESSUNG_OFFEN))
            _partner_nach_stichprobe(db, probe["messlauf"])
        elif stand == "abweichend":
            # S-1312: auch ein vor dem Release-Kennzeichen schon grün gezählter Lauf (`release_gegenmessung_nachholen`) zählt dann nicht mehr
            db.execute("UPDATE messlaeufe SET zustand = 'fehler', grund = ? WHERE id = ? AND (grund = ? OR zustand = 'gruen')",
                       (STICHPROBE_ABWEICHEND, probe["messlauf"], GEGENMESSUNG_OFFEN))
            if not gesperrt(db, probe["rechner"]):
                db.execute("INSERT INTO messrechner_sperren (rechner, messlauf, gegen, gesperrt) VALUES (?, ?, ?, ?)",
                           (probe["rechner"], probe["messlauf"], probe["gegen"], kern.jetzt_iso()))
                kern.nachweis(SPERRE, {"rechner": probe["rechner"], "id": probe["messlauf"], "gegen": probe["gegen"], "abweichungen": abweichungen},
                              akteur="takt", db=db)


def entsperrung_pruefen(db, rechner):
    """Für `freigabe_anfragen` (art aktion, wirkung messrechner_entsperren), der einzige Weg aus der Sperre."""
    if not isinstance(rechner, str) or not gesperrt(db, rechner):
        raise kern.Verweigert("rechner_nicht_gesperrt")


def entsperren(db, rechner, freigabe, akteur):
    entsperrung_pruefen(db, rechner)
    db.execute("UPDATE messrechner_sperren SET entsperrt = ?, freigabe = ? WHERE rechner = ? AND entsperrt = ''", (kern.jetzt_iso(), freigabe, rechner))
    kern.nachweis(ENTSPERRT, {"rechner": rechner, "freigabe": freigabe}, akteur=akteur, db=db)


def entsperrung_zuruecknehmen(db, freigabe, akteur):
    zeile = db.execute("SELECT rowid AS nr, rechner FROM messrechner_sperren WHERE freigabe = ?", (freigabe,)).fetchone()
    if zeile is None or gesperrt(db, zeile["rechner"]):
        return
    db.execute("UPDATE messrechner_sperren SET entsperrt = '', freigabe = '' WHERE rowid = ?", (zeile["nr"],))
    kern.nachweis(SPERRE, {"rechner": zeile["rechner"], "ruecknahme": freigabe}, akteur=akteur, db=db)


def _stichprobe_anzeige(db, zeile):
    """{"stichprobe": {lauf, gegen, rechner, stand}} am gezogenen Lauf und an seiner Gegenmessung, sonst {}."""
    probe = db.execute("SELECT messlauf, gegen, rechner, stand FROM messlauf_stichproben WHERE gezogen = 1 AND (messlauf = ? OR gegen = ?)",
                       (zeile["id"], zeile["id"])).fetchone()
    return {"stichprobe": {"lauf": probe["messlauf"], "gegen": probe["gegen"], "rechner": probe["rechner"], "stand": probe["stand"]}} if probe else {}


def _ist_fern(db, kennung):
    zeile = db.execute("SELECT rechner FROM messlaeufe WHERE id = ?", (kennung,)).fetchone()
    return zeile is not None and zeile["rechner"] not in (None, "", container_lauf.RECHNER)


def _wieder_anfordern(kennung):
    """Die laufende Anforderung geht zurück auf `angefordert` (STOP, S-1788: gesperrte Datenbank). S-740: auch `gestartet` und die Wartezeit sind leer;
    S-743: die Pacht ist damit zu Ende."""
    with transaktion_wartend(kennung) as db:
        db.execute("UPDATE messlaeufe SET zustand = 'angefordert', begonnen = NULL, gestartet = NULL, gewartet_ms = 0, rechner = ?, image_digest = '', architektur = ? "
                   "WHERE id = ? AND zustand = 'laeuft'", (container_lauf.RECHNER, container_lauf.RECHNER_ARCHITEKTUR, kennung))


@kern.antwortet
def ausfuehren(kennung):
    """Takt-Schritt `messlauf`: eine Anforderung auf genau ihrem Commit in der Sandbox des Prüflaufs (`prueflauf.commit_pruefen`), mit ihrer Auswahl, wenn sie
    eine hat (Patch 0.16.3, Teil 2). Kein Agent ruft das auf.
    STOP setzt die Anforderung zurück, sie läuft nach `firma start` neu. Ist die Story inzwischen abgenommen, läuft sie trotzdem (F7 für abgenommen offen,
    OFFEN.md e054-10). Notfallpatch 0.19.0-2 (Entscheidung 087): Ist die Story verworfen, schließt dieselbe Transaktion die Zeile als fehler
    `story_verworfen` (`_story_verworfen`), ohne Sandbox und ohne Nachricht. Läufe des Takts (Etappenlauf, Zielmessung: `angefordert_von` takt) tragen eine
    Trägerin als Story und laufen unverändert. RS-03: Wird die Story verworfen, während der Lauf in der Sandbox läuft, beendet ihn die Abbruch-Naht
    (`abbruch_pruefen`), und er endet ebenso als fehler `story_verworfen`.
    U13a (Umzug WSL, Gruender 10.12., Frage 1): `org-mac-rest` läuft nur unter macos; sonst endet er als `fehler`/`mac_rest_nur_auf_dem_mac`, ohne Ergebnis, und
    ein gekoppelter Container-Lauf bleibt ausstehend. U13ba (Gruender 10.12. nachmittags): Einen Mac-Prüfort gibt es nicht; unter linux und wsl entfällt die Kopplung an den Mac-Rest (`mac_rest_gekoppelt`, Eintrag 098).
    U13bb (F3, Eintrag 115): Unter linux und wsl laufen org-linux und org-linux-voll, die Partner der Kopplung, nie im Container und nie auf einem
    Messrechner; F1: die Pflicht-Suiten laufen über `commit_pruefen` nach der Linux-Einstufung. O170 (OPL-170): Die Partner laufen lokal über
    `commit_pruefen` wie jede andere Suite (vorher U13bb: `fehler`/`nur_auf_der_testinstanz`), auch bei eingeschalteter Fernvergabe nie unter einer Pacht.
    U13bc (F2 = (a), Eintrag 116): Ohne Docker (`gegenmessung_ort`) läuft eine Gegenmessung (S-748) unter eigener Pacht auf einem Messrechner ungleich dem
    Erstmessenden, nie lokal und nie im Container; ohne einen solchen endet sie als `fehler`/`gegenmessung_ohne_rechner`. Sie wird nie selbst gezogen.
    U13be: Dort zählt sie nie selbst (`fehler`/`nur_gegenmessung`, Ergebnis im Befund für den Vergleich), und wartet sie nur auf einen Platz, bleibt sie
    angefordert (Antwort `gegenmessung_wartet`)."""
    if kern.stop_aktiv():  # S-225: nach STOP startet kein Messlauf-Arbeiter
        raise kern.Verweigert("stop")
    m = kern.modell()
    with kern.transaktion() as db:
        zeile = db.execute("SELECT * FROM messlaeufe WHERE id = ?", (kennung,)).fetchone()
        if zeile is None:
            raise kern.Verweigert("messlauf_unbekannt", id=kennung)
        if zeile["zustand"] != "angefordert":
            raise kern.Verweigert("status_falsch", zustand=zeile["zustand"])
        zeile = dict(zeile)
        if _story_verworfen(db, zeile):
            return _verworfen_schliessen(db, zeile)
        zeile["begonnen"] = kern.jetzt_iso()  # für `_dauer_abgebrochen`
        db.execute("UPDATE messlaeufe SET zustand = 'laeuft', begonnen = ?, rechner = ?, architektur = ?, gestartet = NULL, gewartet_ms = 0 WHERE id = ?",
                   (zeile["begonnen"], container_lauf.RECHNER, container_lauf.RECHNER_ARCHITEKTUR, kennung))
    definition, umfeld, pacht, gegen_wartet, zurueck = None, "", None, False, False
    with kern.lesen() as db:
        faehig = fern_faehig(db, m, zeile)  # S-1709: nach dem laufenden Modell, wie in der Auswahl des Takts
        mit_junit = bool(zwecke(db, kennung))
        gegenmessung = fernvergabe_aktiv() and _ist_gegenmessung(db, kennung)  # S-748; S-782: aus heißt ein gewöhnlicher Lauf
        gezogen = _gezogen_zu(db, kennung) if gegenmessung else None  # U13bc: Lauf und Rechner des Erstmessenden
        etappe = zeile["angefordert_von"] == "takt" and im_etappenlauf(db, kennung)  # S-793 k1
    import zaehlung  # spät: zaehlung kennt dieses Modul
    # RS-03n2: Die Naht gilt nur für diesen Lauf. Gesetzt erst im `try`, danach in `finally` auf den Stand davor zurück (ein Feld, das fehlte, fehlt wieder),
    # auch bei Ausnahme; sonst sähe ein späterer Lauf im selben Faden (Takt) eine fremde, veraltete Naht.
    naht_vorher = prueflauf.naht_stand()
    try:
        prueflauf.ABBRUCH.pruefen = lambda: abbruch_pruefen(kennung, zeile)  # S-702 (d); RS-03: auch Story verworfen
        prueflauf.ABBRUCH.beginn = lambda gewartet_ms, gestartet=None: (_zusage_ende(kennung),  # S-1709: er hält sein Kern-Budget
                                                                        gestartet_festhalten(kennung, gewartet_ms, gestartet))[1]  # S-740
        prueflauf.ABBRUCH.nachgewartet = lambda gewartet_ms: nachgewartet_festhalten(kennung, gewartet_ms)  # S-1718
        auswahl = _auswahl_lesen(zeile)  # Patch 0.16.3, Teil 2: nur bei einer Teilmessung; `commit_pruefen` prüft sie noch einmal
        try:  # Z-38 A-k24 Teil 4: die Prüfungen des gemessenen Commits
            eigenes, unlesbar = modell_des_commits(zeile["produkt"], zeile["commit_hash"], m), ""
        except kern.Verweigert as fehler:
            if fehler.grund == "stop":
                raise
            eigenes, unlesbar = m, fehler.grund
        if unlesbar:
            lauf = {"ergebnis": "fehler", "grund": unlesbar, "ausgabe": "", "dauer_ms": 0, "befund": {}}
        else:
            # Patch 0.16.5: bei pytest auch die neuen Testfälle (nur ein Hinweis im Befund); der Zustimmungslauf übergibt das nie
            definition = prueflauf.pruefungen(eigenes).get(zeile["pruefung"])
            # S-431: bei einer Teilmessung mit unittest laufen die neuen Testdateien ebenso mit
            # S-528: ein Lauf zu einem Kriterium misst genau seine Vorschrift, ohne ergänzte Testdateien
            neue = not mit_junit and (prueflauf.ist_pytest(definition) or bool(auswahl and prueflauf.unittest_teile(definition)))
            # S-721: ein voller Lauf der Plattform mit pytest (Etappenlauf, Zielmessung) hält die JUnit-XML für die Auswertung am Ziel fest
            # S-849: jeder volle pytest-Lauf, auch auf Anforderung des T-UT oder des T-PO (nicht nur des Takts), hält die echte JUnit-XML fest
            voll_junit = not mit_junit and not auswahl and prueflauf.ist_pytest(definition)
            # S-849 (BF-442): auch ein voller unittest-Lauf (die Pflicht-Suiten) hält die echte JUnit fest, soweit der Lauf hier läuft. Sie ändert nicht,
            # wohin der Lauf geht (`tauglich`); ein Container- oder Fernlauf liefert keine und behält die Ersatzdatei.
            ut_junit = not mit_junit and not auswahl and not voll_junit and prueflauf.unittest_teile(definition) is not None
            # S-740: Der Container misst nur Läufe ohne JUnit; alles andere läuft als Main-Lauf (Fallback, seriell wie bisher), mit Umfeld ohne Image
            # S-749: nur `unittest discover` im Produkt der Organisation (nur dort gibt es Mac-Liste und Mac-Rest), nie der Mac-Rest selbst und, außer beim
            # Vergleich, nur wenn der Commit den Mac-Rest führt.
            # S-793 k1: Ein Lauf des Takts nur, wenn er zu einem Etappenlauf gehört; der koppelt sein Grün an den Mac-Rest am selben Commit (eine andere
            # Messung des Takts, etwa die Zielmessung, läse ein Grün ohne Mac-Rest und bleibt darum auf Main). Die Nachmessung (S-471) fordert der T-PO an,
            # sie war schon tauglich und zählt über `messplan_stand` gekoppelt.
            # S-793 k2: auch eine Teilmessung (`container_teil`), unittest discover oder pytest; ohne Mac-Rest, sie zählt nie als volle Messung.
            import zustimmung  # spät, wie in `modell_des_commits`
            teil = None
            if (auswahl and zeile["produkt"] == zustimmung.ORG_PRODUKT and not mit_junit and not zeile["vergleich"]
                    and (container_gewaehlt(m, "") or fernvergabe_aktiv() or gegenmessung)):  # git nur, wenn es einen Ort außer Main gibt
                teil = container_teil(definition, eigenes, auswahl, kern.home() / "produkte" / zeile["produkt"], zeile["commit_hash"])
            zeile["container_teil"] = teil
            tauglich = ((teil is not None if auswahl else prueflauf.unittest_teile(definition) is not None)
                        and not mit_junit and not voll_junit
                        and zeile["produkt"] == zustimmung.ORG_PRODUKT and zeile["pruefung"] not in (MAC_REST, *LINUX_PARTNER)  # U13bb, O170: Partner nie im Container, nie verpachtet
                        and (zeile["angefordert_von"] != "takt" or etappe)
                        and (bool(zeile["vergleich"]) or MAC_REST in prueflauf.pruefungen(eigenes)))
            im_container = container_gewaehlt(m, zeile["vergleich"]) and tauglich
            if zeile["vergleich"] == "mac":  # S-741: der Vergleich misst genau auf dem gewählten Rechner, nie auf dem anderen (kein Fallback)
                im_container = False
            if gegenmessung:  # S-748: wie der Fernlauf im Container, hier auf Main, auch bei ausgeschaltetem Schalter
                im_container = tauglich
            vergleich_unmoeglich = zeile["vergleich"] == "container" and not im_container  # nie ein stiller Main-Lauf unter dem Namen Container
            if faehig and not tauglich:  # S-1709: die Auswahl soll ihn nicht weiter für einen Messrechner halten
                NICHT_FERN.add(kennung)
            prozesse = 1 if im_container else _prozesse(eigenes, zeile)
            if tauglich and not zeile["vergleich"] and not gegenmessung:  # S-743: dieselbe Art Lauf wie im Container darf auf einen entfernten Rechner
                with kern.lesen() as db_w:
                    ohne_wunsch = wunsch_stand(db_w, kennung) is None
                if faehig and ohne_wunsch:  # S-1709: ein Wunsch behält seine Frist und seinen Rückfall (S-1072)
                    zeile["main_sofort"] = lambda: _main_sofort(kennung, zeile, prozesse)
                pacht = wunsch_pacht(m, kennung, zeile)  # OPL-250 (S-1072): erst der Wunsch mit Frist, ohne Wunsch wie bisher `pacht_mit_warten`
                with kern.lesen() as db_w:
                    wunsch_jetzt = wunsch_stand(db_w, kennung)
                if wunsch_jetzt:  # BF-498: der Wunsch lenkt den Ort; Container nur mit gültigem Pin, jeder andere Ort (auch der Rückfall) ist Main
                    im_container = wunsch_jetzt["ort"] == "Container" and container_bereit(m) and not pacht
            gegen_ohne_rechner = False
            if gegenmessung and gegenmessung_ort() == GEGEN_ANDERER_RECHNER:  # U13bc (F2 = (a)): ohne Docker auf einem anderen Messrechner, nie lokal
                im_container = False
                lage = {}
                if tauglich and gezogen:
                    pacht = pacht_mit_warten(m, kennung, zeile, ausser=gezogen["rechner"], gezogen=gezogen["messlauf"], lage=lage)
                gegen_wartet = not pacht and bool(lage.get("wartet"))  # U13be (Festlegung 2): nur das Warten verhinderte die Pacht
                gegen_ohne_rechner = not pacht and not gegen_wartet
            # S-1709 (k2): ohne Messrechner nach Main nur, wenn Main ihn sofort rechnen kann; sonst bleibt er angefordert und belegt keinen Platz
            if not pacht and faehig and not gegenmessung and fernvergabe_aktiv():
                with kern.lesen() as db_w:
                    wunsch_jetzt = wunsch_stand(db_w, kennung)
                zurueck = wunsch_jetzt is None and not _main_ort(kennung, zeile, prozesse)
                im_container = im_container and not zurueck
            ENTSCHIEDEN.add(kennung)
            anderswo = bool(pacht) or vergleich_unmoeglich or im_container or gegen_ohne_rechner or gegen_wartet or zurueck  # nicht der lokale Lauf
            image = image_stand(m, vergleich="container" if gegenmessung else zeile["vergleich"]) if im_container else ""
            if pacht:
                image = f"{_pin(m, pacht.get('architektur') or '')}:{container_lauf.ausfuehrer_sha256()}"
            umfeld = _umfeld(definition, image)
            # S-1312 Regel 3: auf Main sind nur der lokale Lauf und der Container; Fernläufe und Läufe ohne Ergebnis warten nie
            auf_main = not pacht and (im_container or not anderswo)
            auf_main = auf_main and not zurueck
            with main_schwer(kennung, zeile) if auf_main else contextlib.nullcontext(), kernbudget.rang(zeile["angefordert"], lambda: vorrang_jetzt(zeile, m)):  # S-642: Reihenfolge der Anforderung; S-1714: Halterin zuerst
                if zurueck:  # S-1709: kein Lauf; `ausfuehren` setzt die Anforderung nach dem Block zurück
                    lauf = {"ergebnis": "fehler", "grund": WARTET_AUF_PLATZ, "ausgabe": "", "dauer_ms": 0, "befund": {}}
                elif pacht:
                    lauf = pacht_messen(kennung, zeile, definition, m, pacht)
                elif gegen_ohne_rechner:
                    lauf = {"ergebnis": "fehler", "grund": GEGENMESSUNG_OHNE_RECHNER, "ausgabe": "", "dauer_ms": 0, "befund": {}}
                elif gegen_wartet:  # U13be: kein Lauf; `ausfuehren` setzt die Anforderung nach dem Block zurück
                    lauf = {"ergebnis": "fehler", "grund": GEGENMESSUNG_WARTET, "ausgabe": "", "dauer_ms": 0, "befund": {}}
                elif vergleich_unmoeglich:
                    lauf = {"ergebnis": "fehler", "grund": "vergleich_container_nicht_moeglich", "ausgabe": "", "dauer_ms": 0, "befund": {}}
                elif im_container:
                    lauf = container_messen(kennung, zeile, definition, m)  # das Image gibt das laufende Modell vor, nie der Commit
                    if zeile["vergleich"] and lauf["ergebnis"] == "gruen" and not lauf.get("image_digest"):  # S-771: kein Grün ohne gemessenen Digest
                        lauf = {**lauf, "ergebnis": "fehler", "grund": "vergleich_container_nicht_moeglich"}
                if (pacht or im_container) and teil:  # S-793 k2: Zahlen und Namen der Teilmessung wie auf Main
                    lauf = teil_befund(teil, lauf)
                if not anderswo and zeile["pruefung"] == MAC_REST and not mac_rest_auf_diesem_rechner():
                    lauf = {"ergebnis": "fehler", "grund": MAC_REST_NICHT_HIER, "ausgabe": "", "dauer_ms": 0, "befund": {}}  # U13a: nur für den Mac-Rest gefragt; nie lokal außer unter macos
                elif not anderswo:  # O170: auch org-linux und org-linux-voll, nativ in der Firma
                    lauf = prueflauf.commit_pruefen(zeile["pruefung"], zeile["produkt"], zeile["commit_hash"], eigenes, **({"auswahl": auswahl} if auswahl else {}),
                                                    **({"neue_faelle": True} if neue else {}), **({"junit": True} if mit_junit or voll_junit or ut_junit else {}))
            if (voll_junit or ut_junit) and not zurueck:  # ändert Ergebnis und Grund nie; ohne gültige und abgelegte XML steht keine am Lauf
                junit = junit_gegen_summe(zaehlung.junit_zahlen(lauf.get("junit") or b""), lauf.get("ausgabe"), lauf.get("junit"), lauf["ergebnis"] == "gruen",
                                          lauf.get("ausgabe_voll"))
                if junit.get("grund") == "junit_abweichung" and (lauf["ergebnis"] == "gruen" or lauf["grund"] == "exit 1"):  # S-929 (h): nie gezählt
                    lauf = {**lauf, "ergebnis": "fehler", "grund": "junit_abweichung"}
                elif junit.get("grund") == "junit_unlesbar" and lauf["ergebnis"] == "gruen":  # S-1669: ob sie einen error trägt, ist nicht belegt
                    lauf = {**lauf, "ergebnis": "fehler", "grund": "junit_unlesbar"}
                elif "sha256" in junit and junit_ablegen(kennung, lauf["junit"]):
                    lauf = {**lauf, "befund": {**(lauf.get("befund") or {}), "junit": junit}}
            if mit_junit:  # S-535: Zahlen aus der JUnit-XML, nie aus einer Eingabe
                junit = junit_gegen_summe(zaehlung.junit_zahlen(lauf.get("junit") or b""), lauf.get("ausgabe"), lauf.get("junit"), lauf["ergebnis"] == "gruen",
                                          lauf.get("ausgabe_voll"))
                if "sha256" in junit and not junit_ablegen(kennung, lauf["junit"]):  # S-532: ohne abgelegte Datei keine Zahlen, sie wären nicht nachprüfbar
                    junit = {"grund": "junit_nicht_abgelegt"}
                lauf = {**lauf, "befund": {**(lauf.get("befund") or {}), "junit": junit}}
                if junit.get("grund") in JUNIT_INFRA and (lauf["ergebnis"] == "gruen" or lauf["grund"] == "exit 1"):  # kein Urteil über den Commit
                    lauf = {**lauf, "ergebnis": "fehler", "grund": junit["grund"]}
            if definition is not None and definition != prueflauf.pruefungen(m).get(zeile["pruefung"]):  # sichtbar: nicht die laufende Definition
                import planung  # spät wie zaehlung
                lauf = {**lauf, "befund": {**(lauf.get("befund") or {}), "pruefung_aus_commit": True, "pruefung_befehl": definition["befehl"],
                                           "pruefung_sha256": planung.befehl_sha(definition)}}  # S-721: alle Felder von `befehl_felder`
                if planung.befehl_felder(definition) != planung.befehl_felder(prueflauf.pruefungen(m).get(zeile["pruefung"])):  # S-531: nicht nur das Zeitlimit
                    lauf["befund"]["befehl_abweichend"] = True
    except kern.Verweigert:
        _wieder_anfordern(kennung)
        raise
    except BaseException as fehler:  # Ein Absturz der Plattform ist kein Urteil über den Commit: Infrastruktur, eine neue Anforderung ist erlaubt.
        if datenbank_gesperrt(fehler):  # S-1788: eine Sperre kostet Wartezeit, keine Messung
            _wieder_anfordern(kennung)
            raise
        definition_commit = _definition_vom_commit(zeile, m)  # S-1733: vor der Schreibtransaktion
        with transaktion_wartend(kennung) as db:
            if db.execute("SELECT 1 FROM messlaeufe WHERE id = ? AND zustand = 'laeuft'", (kennung,)).fetchone():
                if _ist_fern(db, kennung):  # S-743: auch ein Absturz unter der Pacht hält die Anforderung nicht fest
                    _neu_auf_main(db, zeile)
                _definition_festhalten(db, kennung, definition_commit)
                _beenden(db, zeile, "fehler", "lauf_abgebrochen", dauer_ms=_dauer_abgebrochen(zeile, m))
        raise
    finally:
        prueflauf.naht_herstellen(naht_vorher)  # RS-03n2: nicht None, sondern der Stand vor dem Lauf
        _zusage_ende(kennung)
        ENTSCHIEDEN.discard(kennung)
    if zurueck:
        return _zuruecksetzen(kennung, zeile)
    GEWICHEN.discard(kennung)
    if gegen_wartet:
        return _gegenmessung_zurueck(kennung, zeile, gezogen)
    befund = lauf.get("befund") or {}
    m_ende = kern.modell()  # S-1789: vor der Schreibtransaktion gelesen; darin liest niemand das Modell
    with kern.modell_einmal(m_ende), transaktion_wartend(kennung) as db:  # S-1788: Der Lauf ist gerechnet; das Ergebnis geht in einer Sperre nicht verloren
        if pacht and not pacht_gueltig(db, kennung, pacht["kennung"], zeile["begonnen"]):  # S-743: abgelöster Pächter, nichts wird geschrieben
            kern.nachweis(PACHT_ABGEWIESEN, {"id": kennung, "story": zeile["story"], "rechner": pacht["kennung"], "grund": ABGELOEST,
                                             "ergebnis": lauf["ergebnis"]}, akteur="takt", db=db)
            return {"id": kennung, "story": zeile["story"], "pruefung": zeile["pruefung"], "commit": zeile["commit_hash"], "ergebnis": lauf["ergebnis"],
                    "grund": lauf["grund"], "dauer_ms": lauf["dauer_ms"], "verspaetet": True}
        # RS-03: Die Abbruch-Naht hat den Lauf beendet, weil die Story verworfen ist (die Zeile läuft noch, abgelöst ist sie nicht): Ende wie vor dem Start
        # (Entscheidung 087), ohne `messlauf.ende` und ohne Nachricht. Fern- und Pachtläufe fragen die Naht nicht und bleiben unverändert.
        if (not pacht and lauf["ergebnis"] == "fehler" and lauf["grund"] == ABGELOEST and _story_verworfen(db, zeile)
                and db.execute("SELECT 1 FROM messlaeufe WHERE id = ? AND zustand = 'laeuft'", (kennung,)).fetchone()):
            return _verworfen_schliessen(db, zeile, "laeuft", lauf["dauer_ms"])
        # S-748: die Rückmeldung eines gesperrten Rechners wird abgewiesen; S-782: ebenso eine, die nach dem Ausschalten ankommt (sie zählte sonst ohne Stichprobe)
        abweisung = "" if not pacht else RECHNER_GESPERRT if gesperrt(db, pacht["kennung"]) else "" if fernvergabe_aktiv() else FERNVERGABE_AUS
        if abweisung:
            kern.nachweis(PACHT_ABGEWIESEN, {"id": kennung, "story": zeile["story"], "rechner": pacht["kennung"], "grund": abweisung,
                                             "ergebnis": lauf["ergebnis"]}, akteur="takt", db=db)
            lauf, befund = {**lauf, "ergebnis": "fehler", "grund": abweisung, "ausgabe": "", "image_digest": ""}, {}
        probe = None
        if pacht and not gegenmessung and lauf["ergebnis"] in ("gruen", "rot"):  # S-748: Ziehung; U13bc: eine Gegenmessung wird nie selbst gezogen
            probe = (gezogen_wird(db, zeile, pacht), lauf["ergebnis"], lauf["grund"])
            if probe[0]:
                lauf = {**lauf, "ergebnis": "fehler", "grund": GEGENMESSUNG_OFFEN}
        # U13be (Festlegung 1): Die Gegenmessung auf einem Messrechner zählt nur als Gegenmessung; ihr Ergebnis steht nur im Befund für den Vergleich
        nur_gegen = bool(pacht) and gegenmessung and lauf["ergebnis"] in ("gruen", "rot")
        if nur_gegen:
            befund = {**befund, GEGEN_BEFUND: {"ergebnis": lauf["ergebnis"], "grund": lauf["grund"]}}
            lauf = {**lauf, "ergebnis": "fehler", "grund": NUR_GEGENMESSUNG}
        neu = _neu_auf_main(db, zeile) if pacht and lauf["ergebnis"] == "fehler" and not nur_gegen else ""
        if probe:
            _stichprobe_festhalten(db, kennung, pacht, probe[0], probe[1], probe[2], neu)
        # S-702 (e): womit gemessen wurde; nur für einen Lauf, dessen Ergebnis noch zählt
        db.execute("UPDATE messlaeufe SET definition = ?, umfeld = ?, image_digest = ? WHERE id = ? AND zustand = 'laeuft'",
                   (prueflauf.definition_sha(definition), umfeld, lauf.get("image_digest", ""), kennung))  # S-707: das Umfeld von vor dem Lauf; S-740: das Image
        # S-749: Vor dem Ende, damit der Mac-Rest schon offen ist, wenn `_melden` und `vormerkung_traegt` den Stand lesen; O170: ebenso die Partner unter Linux
        partner = {}
        # S-793: nicht zur Teilmessung (sie zählt nie voll) und nicht zum Etappenlauf (er fordert den Mac-Rest als eigene Messung an, `etappenlauf`)
        if (lauf["ergebnis"] == "gruen" and lauf.get("image_digest") and not zeile["vergleich"] and not auswahl and not etappe
                and db.execute("SELECT 1 FROM messlaeufe WHERE id = ? AND zustand = 'laeuft'", (kennung,)).fetchone()):
            partner = _partner_sichern(db, zeile)
        voll = lauf.get("ausgabe_voll") if lauf["ausgabe"] else None  # S-845: ohne Ausgabe (abgewiesen, ohne Ergebnis) gibt es keine volle
        beendet = _beenden(db, zeile, lauf["ergebnis"], lauf["grund"], lauf["ausgabe"], befund, lauf["dauer_ms"], nur_laufend=True, voll=voll)
        stichproben_abgleichen(db)  # S-748: War dies eine Gegenmessung, ist die Ziehung jetzt entschieden
    if beendet and lauf["ergebnis"] == "rot":
        _queue_nach_rot(kennung, zeile["story"], m_ende)
    try:
        bericht = bericht_nach_vollmessung(zeile["story"])  # S-652: bei grüner Vollmessung nimmt die Plattform den vorgemerkten Bericht an
    except kern.Verweigert as fehler:  # Der Messlauf ist beendet und bleibt es; die Vormerkung bleibt stehen und wird beim nächsten Ende oder Bericht geprüft.
        bericht = {"offen": fehler.grund}
    return {"id": kennung, "story": zeile["story"], "pruefung": zeile["pruefung"], "commit": zeile["commit_hash"], "ergebnis": lauf["ergebnis"], "grund": lauf["grund"],
            "dauer_ms": lauf["dauer_ms"], **_zahlen(befund), **({"auswahl": auswahl} if auswahl else {}), **({} if beendet else {"verspaetet": True}),
            **({"bericht": bericht} if bericht else {}), **({"mac_rest": partner[MAC_REST]} if MAC_REST in partner else {}),
            **({"partner": partner} if partner and MAC_REST not in partner else {})}  # O170: die angeforderten Partner unter linux und wsl


# --- Wege für Menschen (CLI `firma messlaeufe`, kein MCP) -------------------

@kern.antwortet
def liste_mensch(story="", kennung=""):
    """Für die CLI: braucht keine Agentenidentität, nur lesen."""
    if story and not STORY.fullmatch(story):
        raise kern.Verweigert("story_ungueltig")
    return _liste(story, kennung)
