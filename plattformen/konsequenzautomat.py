"""S-582 (ON-k7, R-24, D-7; Z-40 k3): der Konsequenzautomat wertet `konsequenzen.json` an der Story aus. AUSGESCHALTET: Ohne `"konsequenzautomat": true` in
`laufzeit/konfiguration.json` (Standard: fehlt) sperrt, bucht und sendet das Modul nichts. Kein Befehl setzt den Schalter.

Ist er ein:
- Eine rote Iteration ist eine gezählte Rückgabe (`backlog.gezaehlte_runden` minus 1), die der Automat nicht ausnimmt (S-1658). Der Status bleibt `zurueck`,
  die Iteration ist ein Attribut.
- S-1658 (H-37 H1): Ausgenommen sind nur Rückgaben, die die Plattform bei der Rückgabe aus eigenen Daten belegt (`_belege`): Warten (`backlog.wartet`; seit
  S-1733 nie auf einen Außenschritt der Umsetzung und nur, wenn der Claim-Inhaber mit `ursache` infrastruktur zurückgibt, ohne Kriterium und ohne offenen
  Einwand eines anderen; ein roter Prüflauf zählt immer), Halt auf Anweisung (offenes `defer` an der Story, so stellt auch der Stab zurück) und Technikfehler (Rückgabe der Art infra, und
  der jüngste volle Prüf- oder Messlauf einer Prüfung in dieser Runde endete mit `fehler` aus `prueflauf.SUITE_INFRA`). Freitext, `art` und `ursache` allein
  belegen nichts, ohne Beleg zählt die Rückgabe. Festgehalten wird einmal, als Zeile in `eintrag_aenderungen` (Feld UNGEZAEHLT) und in der Kette; was danach
  geschieht, ändert die Einordnung nicht. Ohne Zeile, etwa im Altbestand, zählt die Rückgabe. Die Rundengrenze (`backlog.gezaehlte_runden`) bleibt.
- `sperre` fragt die Tabelle bei jedem Ziehen, jeder Vergabe und jedem Fortsetzen neu, vor den Halten: nach I1 und nach dem erfüllten Impuls
  frei, nach I2 `gesperrt_impuls`, bei Wechsel oder onhold `gesperrt_konsequenz`. Lässt sich die Tabelle nicht auswerten, gleich warum, ist die Story
  gesperrt (`konsequenz_unbestimmt`). Ohne rote Iteration fragt er nicht.
- `durchgang` bucht je Story, Iteration und Konsequenz genau einmal den Schritt, nur wenn die Story ziehbar wäre (`_faellig`), auch nach
  abgelaufenem Claim. Beim Impuls weckt er E-PO und E-AM der Einheit (Auftrag, er nennt beide Ausgänge: neu schneiden, Systematik ändern) und legt einen
  Termin an, nur mit dem Tandem der Einheit und dem Team der Story (S-1646); bei Wechsel und onhold weckt er den E-PO.
- Die Ausnahme P5 trägt keine Konsequenz und wird nie gewählt; eine Runde 4 gibt es daraus nicht.
- Eine Fortsetzung hebt die Sperre nicht auf (E-8: G-33 ja): `backlog.halt` verweigert mit demselben Code, für jeden Halt und jeden Weg. Nach dem erfüllten Impuls
  gelten die Halte wieder wie sonst. Der Ausweg davor ist der Impuls oder das Verwerfen.
- Je Story und Iteration gibt es einen Impuls. Scheitert einer seiner Adhoc-Tasks endgültig, bleibt nur das Verwerfen der Story; einen zweiten Impuls
  nennt keine Quelle (offen).
- Altbestand: Ohne erfüllten Impuls zählt die Tabelle höchstens zwei rote Iterationen, danach nur die seit dem Impuls. Sonst endete eine Story in Runde 4 ohne I3.

S-583 (G-22, H-7), Daten unter `codes` in `konsequenzen.json`: Den Code jeder Nachricht leitet die Plattform aus dem Schritt ab, kein Agent wählt ihn; eine
Übergabe zur Handlung ist nie `info.*` und nie eine Eskalation. Was ein Agent als Rückgabecode wählt, zählt als Iteration, auch wenn die Story wartet (S-468, H-37); `prueflauf`
setzt nur die Plattform, und wo `waehlbar` Schritt oder Rolle nennt, passt der Code nur dort (`code_passt_nicht_zum_schritt`). Passt die Codetabelle nicht zu `backlog.EREIGNISSE`, zu den Arten der Rückgabe oder zum Modell, sperrt der Automat.

S-584 (G-28), Zeile `rot_max`: Der ROT_MAX-te rote Prüflauf in Folge zählt als Iteration und geht mit dem Code `prueflauf_grenze` zurück; was folgt, sagt
dieselbe Tabelle. Wartet die Story dabei auf etwas (`backlog.wartet`), zählt er als Runde (S-468) und als Iteration (S-1733). Eine Story, die beim Einschalten schon an ROT_MAX steht, bleibt beim bisherigen Halt mit Meldung.

S-587 (D-4), Daten unter `stillstaende`: jeder Stillstand einer Story aus `is_alive`, `backlog.halt`, der Fälligkeit des
Takts, ROT_MAX und dem Automaten als Zeile; nicht die Gründe beim Start eines Laufs (Budget, Kontingent, Bremse). Keiner zählt als rote Iteration; ein Wert dafür ist ungültig.
Die Tabelle beschreibt, sie steuert nicht.

S-586 (H-21), Ordnung, Idempotenz und Pausen:
- Ordnung: Ein Durchgang liest den Stand einmal und arbeitet nach Zeitstempel (`geaendert`), bei Gleichstand nach Kennung, erst alle Schritte, dann die
  Pausen. Was danach an einer Story geschieht, gilt erst im nächsten Durchgang (`schritt` bucht nur, wenn die Zeile noch die gelesene ist). Ein Schritt, den
  ein späterer überholt hat, wird nicht nachgebucht: je Story steigen Iteration und Rang (`RANG`). Wechsel und onhold haben denselben Rang, jeder wird je
  Iteration höchstens einmal gebucht:
  Gilt nach gebuchtem onhold der Wechsel (S-504) oder umgekehrt, wird auch er gebucht und gesendet. Es gilt, was die Tabelle jetzt sagt.
- Idempotenz: Schlüssel ist Story, Konsequenz und Iteration, er steht auch im Nachweis. Bricht der Schritt ab, steht nichts davon in der Datenbank.
- Pausen: Unter STOP bucht der Automat nichts und nimmt keinen Impuls; geprüft wird je Story nach dem Warten auf die Schreibsperre, danach geht es genau
  dort weiter. Solange eine freie Story auf den Impuls wartet, läuft an ihr die Pause `automat` der Fristuhr (jede Frist, die
  `fristuhr.verstrichen_min` ohne Auswahl der Arten misst, ruht darin). Sie läuft nur, wenn der Impuls noch kommen und erfüllt werden kann (`_pausieren`): Das Recht ist erteilt (`impuls_recht`), der Schritt ist gebucht (die
  Einheit ist geweckt), und kein Adhoc-Task des Impulses ist gescheitert. Sonst, bei `gesperrt_konsequenz`, bei `konsequenz_unbestimmt` und an einer
  unlesbaren Story läuft die Frist. Bleibt der Impuls nur aus, endet die Pause nicht von selbst (offen). Ausgeschaltet endet sie im nächsten Durchgang.

S-597 (H-26): Vor dem Weckruf zum Konsequenzimpuls und vor dem Impuls selbst hält die Plattform ein Diagnosepaket fest (`diagnosepaket`).

S-585 (G-33, E-8: ja), Fortsetzen nur über den Automaten. AUSGESCHALTET: eigener Schalter `fortsetzen_nur_automat` (Wert true) in `laufzeit/konfiguration.json`
(`SCHALTER_G33`), den nur der Gründer in der Datei selbst setzt; kein Befehl, kein Werkzeug und keine Vollmacht setzt ihn. Fehlt er oder steht dort ein anderer
Wert als true, ist er aus, und alle Fortsetzwege wirken wie bisher. Er wirkt nur zusammen mit `konsequenzautomat` (`fortsetzen_gesperrt`). Ist er ein:
- `backlog.fortsetzen` (T-PO) und `backlog.fortsetzen_mensch` (Gruender, Sparring, CLI, Dauerauftrag, Vollmacht) verweigern `fortsetzen_nur_automat`, für jeden
  Halt und vor jedem Schreiben: keine Zeile in `fortsetzungen`, `geaendert` bleibt, keine Entscheidung wird verbraucht.
- Halt A (`runden`) gilt nicht mehr an einer Story mit erfülltem Impuls (`runden_frei`): Nach der Tabelle folgt dort die Iteration (`nach_impuls`).
- Ausgänge für Deckel, Halt B und Halt C unter G-33 nennt die Quelle nicht (offen); dort bleibt der Automat oder das Verwerfen.

S-1645, Schnitt zum Wechsel: `planung.story_schneiden` (S-504) vermerkt an der alten Story den Schnitt (`schnitt_vermerken`), wenn der Plan-Linter, immer
gerechnet (`planung._schnitt_linter`), an keinem Teil einen neuen Mangel gegenüber der alten Story findet und keine Regel ungeprüft ließ, und ein geltendes Tor den Schnitt durchlässt. Nur
dann ist `wechsel_moeglich` wahr, und nur für die roten Iterationen beim Schnitt. Die Teile zählen eigene Iterationen. Kein neues Werkzeug und kein neues
Recht; die alte Story wird nicht beendet.
S-1670: Mit dem Schalter `story_neuschnitt_zustimmung` (ausgeliefert aus) gibt es dafür das Werkzeug `story_schneiden`: nur an einer gesperrten Story
(`neuschnitt_sperre`) und mit Zustimmung des E-PO; dort endet die alte Story als Folge des Schnitts (planung.py).

Nicht hier: der Status onhold (schreibt nur S-460), die Regeln der Adhoc-Tasks (S-590, S-591: `adhoc`), Fristen bei STOP und Sperre der Zielmittel (S-599).

S-582, Rechte-Teil (Entscheidung des Gründers 03.12.: jetzt bauen, ausgeschaltet): Den Impuls geben nur E-PO und E-AM der Einheit der Story (Tandem); das Team
der Story berät im Termin (S-1646), ruft das Verb aber nicht selbst. Das Recht hängt am Schalter des Gründers (Tabelle `konsequenzimpuls_schalter`, `impuls_recht`), ausgeliefert
aus: Ohne Zeile, mit einem anderen Stand als an oder unlesbar verweigert `impuls_geben` `impuls_ohne_recht`, und die Pause `automat` beginnt nicht. Ein- und
ausschalten nur der Gründer im eigenen Terminal (`./firma konsequenzimpuls einschalten|ausschalten --grund …`, `handlung_weg.nur_gruender_terminal`); dafür gibt es
kein Werkzeug, keine Konfiguration, keine Zeile der Vollmacht und keinen Dauerauftrag. Wirkung gibt es nur, wenn zugleich `konsequenzautomat` true ist. Das
Werkzeug des Tandems ist `backlog.konsequenz_impuls_geben`; es fügt keine eigene Befugnis hinzu, die Prüfungen stehen in `impuls_geben`.
Checked by: tests/test_c_k3_automat.py. S-597: tests/test_c_k14_eskalation.py. S-1646: tests/test_konsequenz_impuls_ausgang.py. S-1658: tests/test_konsequenz_zaehlung.py.
"""
import hashlib
import json
import re
import sqlite3

import adhoc
import bus
import diagnosepaket
import ergebnisse
import fristuhr
import handlung_weg
import kern
import konsequenzen

SCHALTER = "konsequenzautomat"
ABSENDER = "plattform"
IMPULS_AN, IMPULS_AUS = "an", "aus"  # Stand in `konsequenzimpuls_schalter`; das Recht: E-PO und E-AM der Einheit (Tandem); das Team der Story berät im Termin
GESPERRT = {"impuls": "gesperrt_impuls", "wechsel": "gesperrt_konsequenz", "onhold": "gesperrt_konsequenz"}
UNBESTIMMT = "konsequenz_unbestimmt"
PAUSE = "automat"  # S-586: Art der Pause in `fristuhr`
SYSTEM_URSACHEN = ("regel", "rolle", "werkzeug", "ablauf", "pruefung")  # S-1646: was am System der Impuls als Ursache nennt
RANG = {"impuls": 0, "iteration": 1, "wechsel": 2, "onhold": 2}  # S-586: Reihenfolge der Schritte einer Iteration
ROLLEN = ("t_ut", "t_am", "t_po", "pruefzelle")  # wer nach `backlog.zurueckgeben` zurückgibt


def eingeschaltet():
    return kern.konfiguration().get(SCHALTER) is True


# --- Fortsetzen nur über den Automaten (S-585, G-33) ------------------------

SCHALTER_G33 = "fortsetzen_nur_automat"  # setzt nur der Gründer in laufzeit/konfiguration.json; fehlt er, ist er aus
FORTSETZEN_ERSATZ = "Der Automat entscheidet (Impuls, Wechsel, onhold); sonst verwerfen."


def fortsetzen_gesperrt():
    """True nur, wenn beide Schalter true sind: ohne laufenden Automaten gäbe es sonst keinen Ausweg aus einem Halt."""
    werte = kern.konfiguration()
    return werte.get(SCHALTER) is True and werte.get(SCHALTER_G33) is True


def fortsetzen_pruefen(story=""):
    """Von beiden Fortsetzwegen, vor jedem Schreiben. Ausgeschaltet ohne Wirkung."""
    if fortsetzen_gesperrt():
        raise kern.Verweigert("fortsetzen_nur_automat", story=story, ersatz=FORTSETZEN_ERSATZ)


def runden_frei(db, eintrag):
    """Löst der Automat Halt A? Nur unter G-33 und nur mit erfülltem Impuls an der Story."""
    return fortsetzen_gesperrt() and _impuls_erfuellt_bei(db, eintrag["id"]) is not None


# --- Fakten ---------------------------------------------------------------

UNGEZAEHLT = "automat_ungezaehlt"  # S-1658: `feld` in `eintrag_aenderungen`; `backlog.eintrag_aendern` kennt es nicht, die Zeile schreibt nur `einordnen`


def rote_iterationen(eintrag, db=None):
    """Gezählte Rückgaben ohne die, die `einordnen` ausgenommen hat. In einer Transaktion `db` mitgeben."""
    import backlog  # backlog importiert dieses Modul
    if db is None:
        with kern.lesen() as lese:
            return rote_iterationen(eintrag, lese)
    frei = db.execute("SELECT COUNT(*) FROM eintrag_aenderungen WHERE eintrag = ? AND feld = ?", (eintrag["id"], UNGEZAEHLT)).fetchone()[0]
    return max(0, backlog.gezaehlte_runden(eintrag) - 1 - frei)


def _definition_traegt(zeile):
    """S-1733: Im Produkt organisation kommt die Definition eines Messlaufs aus dem gemessenen Commit (`messlauf.modell_des_commits`). Weicht sie vom
    laufenden Modell ab oder fehlt sie dort, kann der Commit den Umgebungsfehler selbst hergestellt haben, etwa durch eine Umgebung ohne Sperrdatei.
    Gelesen wird nur, was am Lauf steht (`definition`: beim normalen Ende die gemessene, nach einem Abbruch `messlauf._definition_vom_commit`), nie git in
    der Transaktion der Rückgabe. Fehlt der Wert, auch bei alten Läufen, zählt die Rückgabe."""
    import prueflauf  # prueflauf importiert dieses Modul
    return bool(zeile["definition"]) and zeile["definition"] == prueflauf.definition_sha(prueflauf.pruefungen(kern.modell()).get(zeile["pruefung"]))


def _technikfehler(db, eintrag):
    """S-1658: Kennungen der jüngsten vollen Läufe dieser Runde, je Prüfung, die an der Umgebung gescheitert sind. Läufe mit Auswahl und Vergleichsläufe
    wählt der Anfordernde, sie belegen nichts; ein Zeitlimit und ein roter Lauf stehen nicht in `SUITE_INFRA`. Prüfläufe messen mit dem laufenden Modell,
    Messläufe nur mit `_definition_traegt`."""
    import prueflauf  # prueflauf importiert dieses Modul
    werte = (eintrag["id"], eintrag["runde"])
    zeilen = db.execute("SELECT id, ergebnis AS ausgang, grund FROM prueflaeufe WHERE rowid IN (SELECT MAX(rowid) FROM prueflaeufe WHERE story = ? AND runde = ? "
                        "GROUP BY produkt, kriterium, pruefung) ORDER BY rowid", werte).fetchall()
    messungen = db.execute("SELECT id, zustand AS ausgang, grund, pruefung, definition FROM messlaeufe WHERE rowid IN (SELECT MAX(rowid) FROM messlaeufe "
                           "WHERE story = ? AND runde = ? AND auswahl = '' AND vergleich = '' AND zustand IN ('gruen', 'rot', 'fehler') "
                           "GROUP BY produkt, pruefung) ORDER BY rowid", werte).fetchall()
    zeilen += [z for z in messungen if _definition_traegt(z)]
    return [z["id"] for z in zeilen if z["ausgang"] == "fehler" and z["grund"] in prueflauf.SUITE_INFRA]


def _roter_lauf(db, eintrag):
    """S-1733: Ist in dieser Runde das jüngste Ergebnis einer Prüfung rot oder steht eine rote Folge, verdecken das weder ein Technikfehler noch Warten oder
    Halt. Läufe ohne Urteil über den Commit ändern das Ergebnis nicht, auch nicht ein späterer Umgebungsfehler derselben Prüfung. Ein roter Messlauf mit
    Auswahl zählt, bis ein grüner Lauf derselben Auswahl oder ein voller grüner Lauf derselben Prüfung folgt."""
    if eintrag["rote_folge"] > 0:
        return True
    import messlauf  # messlauf importiert backlog, backlog dieses Modul
    import prueflauf  # prueflauf importiert dieses Modul
    werte = (eintrag["id"], eintrag["runde"])
    for abfrage, ohne_urteil in (
            ("SELECT ergebnis AS ausgang, grund, produkt, kriterium, pruefung, '' AS auswahl FROM prueflaeufe WHERE story = ? AND runde = ? ORDER BY rowid",
             prueflauf.SUITE_INFRA),
            ("SELECT zustand AS ausgang, grund, produkt, '' AS kriterium, pruefung, auswahl FROM messlaeufe WHERE story = ? AND runde = ? "
             "AND vergleich = '' AND zustand IN ('gruen', 'rot', 'fehler') ORDER BY rowid", messlauf.OHNE_ERGEBNIS | messlauf.COMMIT_INFRA)):
        stand = {}
        for z in db.execute(abfrage, werte):
            if z["ausgang"] == "fehler" and z["grund"] in ohne_urteil:
                continue
            pruefung = (z["produkt"], z["kriterium"], z["pruefung"])
            if z["ausgang"] == "gruen" and not z["auswahl"]:  # die ganze Suite ist grün: auch jede Auswahl derselben Prüfung
                stand = {k: v for k, v in stand.items() if k[:3] != pruefung}
            stand[(*pruefung, z["auswahl"])] = z["ausgang"]
        if any(ausgang != "gruen" for ausgang in stand.values()):
            return True
    return False


WARTE_ARTEN = ("", "sonstiges", "infra")  # S-1733: jede andere `art` nennt selbst eine andere Ursache als das Warten
WARTE_URSACHE = "infrastruktur"  # S-1733: ebenso jede andere `ursache`
HALT_URSACHEN = (WARTE_URSACHE, "umfang")  # S-1733: `umfang` ist der Halt zum Nachtragen des Umfangs


def _von_umsetzung(von, eintrag):
    """S-1733: Hat die Umsetzung diesen Knoten selbst angelegt? Das sind der Claim-Inhaber und jeder T-UT, auch ein früherer Inhaber."""
    teams = kern.modell()["teams"].values()
    return von == eintrag["claim_agent"] or any(von in team.get("umsetzung", []) for team in teams)


def _fremdes_warten(db, eintrag, lage):
    """S-1733 (FR-596 B1): `lage` ohne alles, was auf einem Außenschritt der Umsetzung beruht. `backlog.wartet` nennt je Story nur den ältesten Schritt,
    darum werden hier alle gelesen; die Auswahl ist sonst die von `aussen.wartend(mit_abnahme=False)`."""
    import aussen  # aussen importiert backlog, backlog dieses Modul
    schritte = db.execute("SELECT id, bezug, von, art, kriterium FROM aussenschritte WHERE status IN ('anfrage', 'in_arbeit') ORDER BY rowid").fetchall()
    eigene = {z["id"] for z in schritte if _von_umsetzung(z["von"], eintrag)}
    fremd = [z["id"] for z in schritte if z["bezug"] == eintrag["id"] and z["art"] != "go" and z["id"] not in eigene
             and not aussen.ruht(db, z) and not aussen.misst_an_story(db, z)]
    rest = dict(lage)
    if rest.pop("aussenschritt", None) and fremd:
        rest["aussenschritt"] = fremd[0]
    offen = [k for k in rest.pop("vorgaengerinnen", []) if not eigene.intersection(re.findall(r"AS-\d+", k))]  # ausdrückliche Kante auf den eigenen Schritt
    if offen:
        rest["vorgaengerinnen"] = offen
    return rest


def _ohne_beanstandung(db, eintrag, von, kriterium):
    """S-1733: Wer nicht den Claim hält (AM, PO, Prüfzelle, Fachreview, der rote Prüflauf der Plattform ohne `von`), beanstandet; ebenso ein genanntes
    Kriterium oder ein offener Einwand eines anderen. Nur ohne all das nimmt Warten oder Halt die Rückgabe aus."""
    if not von or von != eintrag["claim_agent"] or kriterium:
        return False
    return not db.execute("SELECT 1 FROM befunde WHERE eintrag = ? AND runde = ? AND art = 'einwand' AND geschlossen IS NULL AND agent != ?",
                          (eintrag["id"], eintrag["runde"], von)).fetchone()


def _warten(db, eintrag, lage, von, art, kriterium, ursache):
    """S-1733 (FR-596 B1, B2): das Warten als Beleg nur, wenn es die Ursache der Rückgabe ist. Sonst {}."""
    if not lage or art not in WARTE_ARTEN or ursache != WARTE_URSACHE or not _ohne_beanstandung(db, eintrag, von, kriterium):
        return {}
    return _fremdes_warten(db, eintrag, lage)


def _belege(db, eintrag, lage, art, von, kriterium, ursache):
    """S-1658: warum diese Rückgabe nicht zählt, je Grund mit Beleg aus Plattformdaten; leer heißt, sie zählt. `lage` ist `backlog.wartet` im Moment der
    Rückgabe. `art`, `ursache` und `kriterium` wählt der Zurückgebende: Sie schränken Warten und Technikfehler nur ein und belegen nichts."""
    belege = {}
    rot = _roter_lauf(db, eintrag)  # S-1733: nimmt Warten, Halt und Technikfehler den Beleg
    warten = {} if rot else _warten(db, eintrag, lage, von, art, kriterium, ursache)
    if warten:
        belege["warten"] = warten
    halt = db.execute("SELECT id FROM verben WHERE verb = 'defer' AND status = 'offen' AND gegenstand = ? ORDER BY ts, id", (eintrag["id"],)).fetchone()
    if halt and not rot and art in WARTE_ARTEN and ursache in HALT_URSACHEN and _ohne_beanstandung(db, eintrag, von, kriterium):
        belege["halt"] = halt["id"]
    technik = _technikfehler(db, eintrag) if art == "infra" and not rot else []
    if technik:
        belege["technik"] = technik
    return belege


def einordnen(db, eintrag, rueckgabe, lage, art="", von="", kriterium="", ursache=""):
    """S-1658: von `backlog.rueckgabe_buchen` und `prueflauf._zurueckgeben`, nur für eine Rückgabe, die als Runde zählt, in deren Transaktion. `eintrag` ist
    der Stand vor der Rückgabe. Auch bei ausgeschaltetem Automaten, sonst fehlte der Beleg beim Einschalten. S-1733: ohne `von` belegt kein Warten."""
    belege = _belege(db, eintrag, lage, art, von, kriterium, ursache)
    if not belege:
        return
    db.execute("INSERT INTO eintrag_aenderungen (id, eintrag, feld, vorher, nachher, von, ts) VALUES (?, ?, ?, ?, ?, ?, ?)",
               (kern.neue_id(db, "EA"), eintrag["id"], UNGEZAEHLT, rueckgabe, json.dumps(belege, sort_keys=True), ABSENDER, kern.jetzt_iso()))
    kern.nachweis("konsequenz.nicht_gezaehlt", {"story": eintrag["id"], "rueckgabe": rueckgabe, "belege": belege}, db=db)


SCHNITT = "schnitt"  # S-1645: `feld` in `eintrag_aenderungen`; `backlog.eintrag_aendern` kennt es nicht, die Zeile schreibt nur `schnitt_vermerken`


def schnitt_vermerken(db, eintrag, teile, wer):
    """S-1645: nur von `planung.story_schneiden`, in dessen Transaktion und nur ohne neuen Planmangel. Hält an der alten Story fest, bei wie vielen roten
    Iterationen sie geschnitten wurde. Ohne rote Iteration gibt es nichts festzuhalten. Liefert, ob vermerkt ist."""
    rot = rote_iterationen(eintrag, db)
    if rot < 1:
        return False
    db.execute("INSERT INTO eintrag_aenderungen (id, eintrag, feld, vorher, nachher, von, ts) VALUES (?, ?, ?, ?, ?, ?, ?)",
               (kern.neue_id(db, "EA"), eintrag["id"], SCHNITT, str(rot), json.dumps(teile), wer, kern.jetzt_iso()))
    return True


def wechsel_moeglich(db, story):
    """Nur mit einem neuen Schnitt ohne neuen Planmangel (G-36, S-1645): `planung.story_schneiden` hat die Story beim heutigen Stand ihrer roten Iterationen
    geschnitten. Ein Schnitt aus einer früheren Iteration zählt nicht. Die alte Story bleibt gesperrt und wird hier nicht beendet."""
    eintrag = db.execute("SELECT * FROM eintraege WHERE id = ? AND ebene = 'story'", (story,)).fetchone()
    return eintrag is not None and db.execute("SELECT 1 FROM eintrag_aenderungen WHERE eintrag = ? AND feld = ? AND vorher = ?",
                                              (story, SCHNITT, str(rote_iterationen(eintrag, db)))).fetchone() is not None


def _impuls_erfuellt_bei(db, story):
    """Zahl der roten Iterationen beim ersten Impuls, dessen Adhoc-Tasks alle abgenommen sind, sonst None. Ein Impuls ohne Adhoc-Task ist nie erfüllt."""
    for zeile in db.execute("SELECT id, rote_iterationen FROM story_impulse WHERE story = ? ORDER BY rote_iterationen", (story,)).fetchall():
        if adhoc.impuls_erfuellt(db, zeile["id"]):  # S-591
            return zeile["rote_iterationen"]
    return None


def fakten(db, eintrag):
    """Die Fakten der Tabelle. Altbestand: siehe Modulkopf."""
    rot = rote_iterationen(eintrag, db)
    basis = _impuls_erfuellt_bei(db, eintrag["id"])
    return {"rote_iterationen": min(rot, 2) if basis is None else 2 + max(0, rot - basis), "impuls_gegeben": basis is not None,
            "wechsel_moeglich": wechsel_moeglich(db, eintrag["id"])}


def bestimmen(db, eintrag):
    codes_pruefen()
    return konsequenzen.bestimmen("story", "zurueck", fakten(db, eintrag))


# --- Codes (S-583) --------------------------------------------------------

def _texte(wert):
    return isinstance(wert, list) and all(isinstance(w, str) for w in wert)


def codefehler(codes, m):
    """Fehler der Codetabelle als Liste von Texten. Leer heißt gültig."""
    import backlog
    if not isinstance(codes, dict) or not all(isinstance(codes.get(f), dict) for f in ("rueckgaben", "ereignisse", "schritte")):
        return ["codes_fehlen"]
    fehler = []
    if set(codes["rueckgaben"]) != set(ergebnisse.RUECKGABE_ARTEN):
        fehler.append("rueckgaben_unvollstaendig")
    for art, waehlt in codes["rueckgaben"].items():
        if not _texte(waehlt) or not waehlt or not set(waehlt) <= {"agent", "plattform"}:
            fehler.append(f"{art}: waehlt_ungueltig")
    if codes["ereignisse"] != {name: regel["runde"] for name, regel in backlog.EREIGNISSE.items()}:
        fehler.append("ereignisse_abweichend")
    if set(codes["schritte"]) != set(konsequenzen.KONSEQUENZEN):
        fehler.append("schritte_unvollstaendig")
    waehlbar = codes.get("waehlbar")
    if not isinstance(waehlbar, dict):
        fehler.append("waehlbar_fehlt")
        waehlbar = {}
    for art, regel in waehlbar.items():
        if (art not in codes["rueckgaben"] or not isinstance(regel, dict) or not regel or not set(regel) <= {"status", "rollen", "nach_bericht"}
                or not _texte(regel.get("status", [])) or not set(regel.get("status", [])) <= set(backlog.RUECKGABE_STATUS)
                or not _texte(regel.get("rollen", [])) or not set(regel.get("rollen", [])) <= set(ROLLEN) or regel.get("nach_bericht", True) is not True):
            fehler.append(f"{art}: waehlbar_ungueltig")
    for name, schritt_daten in codes["schritte"].items():
        if not isinstance(schritt_daten, dict) or not isinstance(schritt_daten.get("code"), str) or not _texte(schritt_daten.get("an", [])):
            fehler.append(f"{name}: form_ungueltig")
            continue
        code, an = schritt_daten.get("code"), schritt_daten.get("an", [])
        if code == "" and not an:  # der Schritt sendet nichts
            continue
        if not an or not set(an) <= {"po_agent", "teamcoach_agent"}:
            fehler.append(f"{name}: an_ungueltig")
        if code not in m["codes"]:
            fehler.append(f"{name}: code_unbekannt")
        elif bus.nur_kenntnis(code) or code.startswith("escalation."):
            fehler.append(f"{name}: code_keine_uebergabe")
    return fehler


def codes_pruefen():
    daten = konsequenzen.laden()
    codes = daten.get("codes") if isinstance(daten, dict) else None
    fehler = codefehler(codes, kern.modell())
    if fehler:
        raise kern.Verweigert("codetabelle_ungueltig", fehler=fehler)
    return codes


def code_pruefen(eintrag, art, rollen):
    """Von `backlog.zurueckgeben`, nach dessen eigenen Prüfungen: Passt der Rückgabecode zum Schritt der Story und zu einer der Rollen (ROLLEN)? Ausgeschaltet
    immer. Gilt die Codetabelle nicht (`codetabelle_ungueltig`), bleibt nur `sonstiges` oder leer: Das zählt als Iteration und umgeht nichts, und kein Claim
    hängt fest."""
    if not eingeschaltet():
        return
    art = art or "sonstiges"
    try:
        codes = codes_pruefen()
    except Exception:  # bewusst breit, wie in `sperre`
        if art != "sonstiges":
            raise kern.Verweigert("codetabelle_ungueltig", art=art, ersatz="zurueckgeben mit art sonstiges") from None
        return
    regel = codes["waehlbar"].get(art, {})
    if ("agent" not in codes["rueckgaben"].get(art, []) or eintrag["status"] not in regel.get("status", (eintrag["status"],))
            or not set(rollen) & set(regel.get("rollen", rollen)) or (regel.get("nach_bericht") and not eintrag["bericht_fertig"])):
        raise kern.Verweigert("code_passt_nicht_zum_schritt", art=art, status=eintrag["status"])


def rot_max_code():
    """S-584 (G-28): der Rückgabecode, mit dem der ROT_MAX-te rote Prüflauf als Iteration zählt. Leer (die Story bleibt stehen und wird gemeldet wie bisher),
    solange der Automat aus ist oder die Zeile `rot_max` nicht gilt."""
    import backlog
    if not eingeschaltet():
        return ""
    try:
        zeile = konsequenzen.laden()["rot_max"]
        gilt = (zeile["grenze"] == "prueflauf.ROT_MAX" and zeile["code"] in ergebnisse.PLATTFORM_ARTEN and backlog.EREIGNISSE[zeile["ereignis"]]["runde"])
        return zeile["code"] if gilt else ""
    except Exception:  # bewusst breit: in der Transaktion des Prüflaufs; formlos oder unlesbar heißt ungültig
        return ""


# --- Stillstände (S-587) ---------------------------------------------------

STILLSTAND_ARTEN = ("is_alive", "wartet", "halt", "takt", "pruefung", "automat")


def stillstandfehler(daten):
    """Fehler der Stillstandstabelle als Liste von Texten. Leer heißt gültig. Ein Stillstand, der zählt, ist ungültig: Den Wert hat noch niemand entschieden."""
    zeilen = daten.get("zeilen") if isinstance(daten, dict) else None
    if not isinstance(zeilen, list) or not zeilen:
        return ["stillstaende_fehlen"]
    fehler, gesehen = [], set()
    for nummer, zeile in enumerate(zeilen):
        if not isinstance(zeile, dict) or set(zeile) != {"art", "id", "umgang", "zaehlt", "ab"}:
            fehler.append(f"zeile {nummer}: felder_ungueltig")
            continue
        name = f"{zeile['art']}:{zeile['id']}"
        if zeile["art"] not in STILLSTAND_ARTEN:
            fehler.append(f"{name}: art_unbekannt")
        if not isinstance(zeile["umgang"], str) or not zeile["umgang"].strip():
            fehler.append(f"{name}: umgang_fehlt")
        if zeile["zaehlt"] is not False or zeile["ab"] is not None:
            fehler.append(f"{name}: wert_nicht_entschieden")
        if name in gesehen:
            fehler.append(f"{name}: doppelt")
        gesehen.add(name)
    return fehler


def stillstaende():
    """{(Art, Kennung): Zeile} aller Stillstände des Konsequenzmodells; ungültig wird als Ganzes verweigert."""
    daten = konsequenzen.laden()
    daten = daten.get("stillstaende") if isinstance(daten, dict) else None
    fehler = stillstandfehler(daten)
    if fehler:
        raise kern.Verweigert("stillstaende_ungueltig", fehler=fehler)
    return {(z["art"], z["id"]): z for z in daten["zeilen"]}


# --- Sperre ---------------------------------------------------------------

def sperre(db, eintrag):
    """Warum die Story nicht gezogen und nicht vergeben wird, sonst leer. Liest nur."""
    if not eingeschaltet() or rote_iterationen(eintrag, db) < 1:
        return ""
    try:
        return GESPERRT.get(bestimmen(db, eintrag)["konsequenz"], "")
    except Exception:  # bewusst breit: eine unlesbare oder formlose Tabelle hielte sonst den ganzen Takt an statt dieser Story
        return UNBESTIMMT


def neuschnitt_sperre(db, eintrag):
    """S-1670: der Sperrgrund, wenn der Automat die Story sperrt, sonst leer. `konsequenz_unbestimmt` zählt nicht: Ohne lesbare Tabelle kein Neuschnitt."""
    grund = sperre(db, eintrag)
    return grund if grund in GESPERRT.values() else ""


def geaendert_seit_sperre(db, eintrag):
    """S-1696: was an der gesperrten Story seit Beginn ihrer Sperre geändert wurde (Felder aus `eintrag_aenderungen`, neue Fassungen ihrer Kriterien), für den
    Nachweis des Schnitts. {} ohne Sperre oder ohne Änderung. Liest nur und verweigert nichts; es stehen nur Kennungen und Namen darin, nie Text.
    Die Sperre beginnt mit der gezählten Rückgabe, seit der sie ununterbrochen gilt: der zweiten roten Iteration, nach erfülltem Impuls der ersten danach.
    Die Zeiten sind sekundengenau; eine Änderung in derselben Sekunde zählt als danach."""
    if not neuschnitt_sperre(db, eintrag):
        return {}
    basis = _impuls_erfuellt_bei(db, eintrag["id"])
    zurueck = max(0, rote_iterationen(eintrag, db) - (2 if basis is None else basis + 1))  # so viele gezählte Rückgaben kamen seit Beginn der Sperre
    zeilen = db.execute("SELECT ts FROM rueckgaben WHERE eintrag = ? AND id NOT IN (SELECT vorher FROM eintrag_aenderungen WHERE eintrag = ? AND feld = ?) "
                        "ORDER BY rowid DESC LIMIT ?", (eintrag["id"], eintrag["id"], UNGEZAEHLT, zurueck + 1)).fetchall()
    if not zeilen:
        return {}
    seit = zeilen[-1]["ts"]
    felder = db.execute("SELECT id, feld FROM eintrag_aenderungen WHERE eintrag = ? AND ts >= ? AND feld NOT IN (?, ?) ORDER BY rowid",
                        (eintrag["id"], seit, SCHNITT, UNGEZAEHLT)).fetchall()
    kriterien = db.execute("SELECT schluessel, version FROM kriterien WHERE eintrag = ? AND ts >= ? ORDER BY schluessel, version",
                           (eintrag["id"], seit)).fetchall()
    if not felder and not kriterien:
        return {}
    return {"seit": seit, "felder": sorted({z["feld"] for z in felder}), "aenderungen": [z["id"] for z in felder],
            "kriterien": [f"{z['schluessel']}:{z['version']}" for z in kriterien]}


def sperrlage(db, eintrag):
    """S-1647: (Grund, Beginn) der Sperre einer Story, die auf die Vergabe wartet, für Is-alive, sonst None. Grund ist `gesperrt_impuls`
    oder `gesperrt_konsequenz`; bei `konsequenz_unbestimmt` None, Is-alive behandelt die Story dann wie ohne Sperre. Beginn ist der für diese
    Iteration gebuchte Schritt, ohne Buchung die letzte Rückgabe, ohne beides None. Eine Nachricht oder Änderung an der Story verschiebt ihn nicht.
    Liest nur."""
    if not _frei(eintrag):
        return None
    grund = sperre(db, eintrag)
    schritte = [name for name, wert in GESPERRT.items() if wert == grund]
    if not schritte:
        return None
    zeile = db.execute(f"SELECT MIN(ts) AS ts FROM konsequenz_schritte WHERE story = ? AND rote_iterationen = ? AND konsequenz IN ({', '.join('?' * len(schritte))})",
                       (eintrag["id"], rote_iterationen(eintrag, db), *schritte)).fetchone()
    if not zeile["ts"]:
        zeile = db.execute("SELECT MAX(ts) AS ts FROM rueckgaben WHERE eintrag = ?", (eintrag["id"],)).fetchone()
    return grund, kern.zeit_lesen(zeile["ts"]) if zeile["ts"] else None


# --- Schritte -------------------------------------------------------------

def _einheit(eintrag, m):
    kennung = m["teams"].get(eintrag["team"] or "", {}).get("unit") or eintrag["einheit"] or ""
    return kennung, m["units"].get(kennung) or {}


def _aktiv(kennungen, m):
    return [k for k in dict.fromkeys(kennungen) if k in m["agents"] and m["agents"][k].get("status") != "archiviert"]


def _tandem(eintrag, m, rollen):
    """Die Agenten der Einheit zu den Rollen; fehlt einer, wird verweigert, nie ersetzt."""
    kennung, einheit = _einheit(eintrag, m)
    namen = [einheit.get("tandem", {}).get(rolle) or "" for rolle in rollen]
    if _aktiv(namen, m) != list(dict.fromkeys(namen)):
        raise kern.Verweigert("empfaenger_unbekannt", einheit=kennung, gegenstand=eintrag["id"])
    return list(dict.fromkeys(namen))


def _termin(db, eintrag, m):
    """S-1646: Impuls-Termin zur Story, eine Runde, nur mit dem Tandem der Einheit (E-PO, E-AM) und dem Team der Story (T-PO, T-AM, Umsetzung), nie mit den
    übrigen Teams der Einheit. Archivierte fehlen. Unter zwei Teilnehmern gibt es keinen; der Nachweis nennt ihn dann leer."""
    _, einheit = _einheit(eintrag, m)
    team = m["teams"].get(eintrag["team"] or "", {})
    namen = _aktiv([*(einheit.get("tandem", {}).get(rolle) or "" for rolle in ("po_agent", "teamcoach_agent")),
                    team.get("po_agent") or "", team.get("teamcoach_agent") or "", *team.get("umsetzung", [])], m)
    if len(namen) < 2:
        return ""
    kennung, ts = kern.neue_id(db, "T"), kern.jetzt_iso()
    db.execute("INSERT INTO termine (id, thema, story, runden, teilnehmer, zeitpunkt, verschiebungen, status, von, erstellt) "
               "VALUES (?, ?, ?, 1, ?, ?, 0, 'angefragt', 'takt', ?)", (kennung, f"Impuls zu Story {eintrag['id']} nach I2", eintrag["id"], json.dumps(namen), ts, ts))
    return kennung


def _frei(eintrag):
    """Wartet die Story auf die Vergabe? Wie in `backlog.ziehen`: bereit, zurueck oder ein abgelaufener Claim ohne fertigen Bericht."""
    if eintrag["status"] in ("bereit", "zurueck"):
        return True
    return (eintrag["status"] in ("gezogen", "in_arbeit") and not eintrag["bericht_fertig"] and bool(eintrag["claim_ablauf"])
            and kern.zeit_lesen(eintrag["claim_ablauf"]) <= kern.jetzt())


def _faellig(db, eintrag, m):
    """Käme die Story im Takt bis zur Sperre? Kein offener Außenschritt, kein vorgemerkter Bericht und die Voraussetzungen aus `backlog.halt` (kein defer,
    kein laufender Lauf, Planung freigegeben, keine offene Vorgängerin)."""
    import aussen
    import backlog
    import messlauf
    if not _frei(eintrag) or aussen.offen_an(db, eintrag["id"]) or messlauf.vormerkung_traegt(db, eintrag):
        return False
    try:
        backlog.halt(db, eintrag, m)
    except kern.Verweigert as e:
        return e.grund in (*GESPERRT.values(), UNBESTIMMT, "nicht_angehalten")
    return True


def _aktuell(db, eintrag):
    """Ist die Story noch, wie sie gelesen wurde? Verglichen wird die ganze Zeile."""
    zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (eintrag["id"],)).fetchone()
    return zeile is not None and dict(zeile) == dict(eintrag)


def _ueberholt(db, story, rot, konsequenz):
    """Ist an der Story schon ein Schritt gebucht, der nach diesem kommt?"""
    for zeile in db.execute("SELECT rote_iterationen, konsequenz FROM konsequenz_schritte WHERE story = ?", (story,)).fetchall():
        if zeile["rote_iterationen"] > rot or (zeile["rote_iterationen"] == rot and RANG[zeile["konsequenz"]] > RANG[konsequenz]):
            return True
    return False


def schritt(db, eintrag, m):
    """Bucht die Konsequenz der Story einmal je Iteration, mit Nachweis und Nachrichten in derselben Transaktion. Liefert die Konsequenz oder None.
    `eintrag` ist der erwartete Stand; ist die Story inzwischen anders oder STOP gesetzt, geschieht nichts (S-586)."""
    if kern.stop_aktiv():  # hier hält der Aufrufer die Schreibsperre schon
        return None
    if rote_iterationen(eintrag, db) < 1 or not _aktuell(db, eintrag) or not _faellig(db, eintrag, m):
        return None
    zeile, rot, story = bestimmen(db, eintrag), rote_iterationen(eintrag, db), eintrag["id"]
    konsequenz = zeile["konsequenz"]
    if _ueberholt(db, story, rot, konsequenz):
        return None
    if not db.execute("INSERT OR IGNORE INTO konsequenz_schritte (story, rote_iterationen, zeile, konsequenz, ts) VALUES (?, ?, ?, ?, ?)",
                      (story, rot, zeile["id"], konsequenz, kern.jetzt_iso())).rowcount:
        return None
    uebergabe = codes_pruefen()["schritte"][konsequenz]
    an = uebergabe.get("an", ())
    text = {"impuls": f"Story {story}: {rot} rote Iterationen ohne erfüllten Impuls. Der Takt vergibt sie nicht mehr. Zwei Ausgänge: neu schneiden "
                      "(der T-PO des Teams schneidet die Story) oder Systematik ändern (Konsequenzimpuls der Einheit: eine Ursache am System, "
                      f"eine aus {', '.join(SYSTEM_URSACHEN)}, und mindestens eine Aufgabe dagegen,als Adhoc-Task an der Story; I3 folgt erst, wenn alle Aufgaben abgenommen sind).",
            "wechsel": f"Story {story}: I3 ist rot, die Tabelle sagt Ansatzwechsel. Der Takt vergibt sie nicht mehr.",
            "onhold": f"Story {story}: I3 ist rot, kein Wechsel ist möglich, die Tabelle sagt onhold. Der Takt vergibt sie nicht mehr. "
                      "Entscheide über die Lücke im Feature als Eingang der nächsten Planung."}.get(konsequenz, "")
    paket = diagnosepaket.vorlegen(db, story, "impuls") if konsequenz == "impuls" else None  # S-597: vor dem Weckruf
    if paket:
        text += " " + diagnosepaket.text(paket)
    nachrichten = [bus.plattform_senden(db, ABSENDER, name, uebergabe["code"], story, text) for name in (_tandem(eintrag, m, an) if an else ())]
    kern.nachweis("konsequenz.schritt", {"story": story, "rote_iterationen": rot, "zeile": zeile["id"], "konsequenz": konsequenz, "nachrichten": nachrichten,
                                         "schluessel": f"{story}:{konsequenz}:{rot}",
                                         **({"diagnosepaket": paket["id"], "paket_sha256": paket["sha256"], "termin": _termin(db, eintrag, m)} if konsequenz == "impuls" else {})}, akteur="takt", db=db)
    return konsequenz


def _ordnung(eintrag):
    """S-586: Zeitstempel, bei Gleichstand die Kennung (S-2 vor S-10)."""
    return eintrag["geaendert"], len(eintrag["id"]), eintrag["id"]


def _impuls_moeglich(db, eintrag):
    """S-586: Kann der Impuls dieser Iteration noch kommen oder erfüllt werden? Recht erteilt, Schritt gebucht, und ist er gegeben, sind seine Adhoc-Tasks
    alle offen oder abgenommen. S-1664: Ein ersetzter Adhoc zählt wie in `adhoc.impuls_erfuellt` nicht, an seiner Stelle zählt sein Ersatz."""
    schluessel = (eintrag["id"], rote_iterationen(eintrag, db))
    if not impuls_recht(db) or not db.execute("SELECT 1 FROM konsequenz_schritte WHERE story = ? AND rote_iterationen = ? AND konsequenz = 'impuls'",
                                              schluessel).fetchone():
        return False
    impuls = db.execute("SELECT id FROM story_impulse WHERE story = ? AND rote_iterationen = ?", schluessel).fetchone()
    if impuls is None:
        return True
    stati = {z["status"] for z in db.execute("SELECT e.status FROM adhoc a JOIN eintraege e ON e.id = a.id WHERE a.impuls = ? "
                                             "AND a.id NOT IN (SELECT alt FROM adhoc_ersetzungen)", (impuls["id"],))}
    return bool(stati) and stati <= {"bereit", "abgenommen"}


def _pausieren(db, eintrag):
    return (eintrag is not None and eintrag["ebene"] == "story" and _frei(eintrag) and sperre(db, eintrag) == GESPERRT["impuls"]
            and _impuls_moeglich(db, eintrag))


def _pausen_fuehren(kennungen):
    """S-586: beginnt und beendet die Pausen des Automaten, je Story eine Transaktion. Ausgeschaltet pausiert keine Story (`sperre` ist leer). Ein Fehler hält
    die übrigen nicht auf und kommt zurück; lässt sich eine Story nicht beurteilen, läuft ihre Frist. Unter STOP ändert sich nichts."""
    fehler = None

    def soll(db, kennung):
        nonlocal fehler
        try:
            return _pausieren(db, db.execute("SELECT * FROM eintraege WHERE id = ?", (kennung,)).fetchone())
        except Exception as e:  # bewusst breit: wie bei den Schritten
            fehler = fehler or e
            return False

    with kern.lesen() as db:
        offen = [z["gegenstand"] for z in db.execute("SELECT gegenstand FROM pausen WHERE art = ? AND bis = '' ORDER BY rowid", (PAUSE,))]
        zu_aendern = [k for k in dict.fromkeys([*offen, *kennungen]) if soll(db, k) != (k in offen)]
    for kennung in zu_aendern:
        try:
            with kern.transaktion() as db:
                if kern.stop_aktiv():
                    break
                (fristuhr.pause_beginnen if soll(db, kennung) else fristuhr.pause_beenden)(db, PAUSE, kennung, ABSENDER)
        except Exception as e:  # bewusst breit: wie bei den Schritten
            fehler = fehler or e
    return fehler


def durchgang(m):
    """Je Durchgang des Takts (`takt._nebenher`). Je Story eine Transaktion; ein Fehler hält die übrigen nicht auf und kommt am Ende hoch. Unter STOP
    geschieht nichts. Kommt STOP während des Durchgangs, bucht er ab der nächsten Story nichts mehr."""
    if kern.stop_aktiv():
        return []
    if not eingeschaltet():
        fehler = _pausen_fuehren([])  # schließt nur, was vor dem Ausschalten begann
        if fehler:
            raise fehler
        return []
    import backlog
    with kern.lesen() as db:
        vorgemerkt = backlog.vorgemerkt(db)
        staende = sorted((z for z in db.execute("SELECT * FROM eintraege WHERE ebene = 'story' AND status IN ('bereit', 'zurueck', 'gezogen', 'in_arbeit')")
                          if z["id"] not in vorgemerkt), key=_ordnung)
    gebucht, fehler = [], None
    for eintrag in staende:
        if kern.stop_aktiv():
            break
        try:
            with kern.transaktion() as db:
                konsequenz = schritt(db, eintrag, m)
        except Exception as e:  # bewusst breit: die Sperre gilt auch ohne gebuchten Schritt
            fehler = fehler or e
            continue
        if konsequenz:
            gebucht.append((eintrag["id"], konsequenz))
    if not kern.stop_aktiv():
        fehler_pausen = _pausen_fuehren([e["id"] for e in staende])
        fehler = fehler or fehler_pausen
    if fehler:
        raise fehler
    return gebucht


# --- Konsequenzimpuls (Recht hinter dem Schalter des Gründers, S-582 Rechte-Teil) ---------------

def impuls_geben(db, story, akteur, ursache="", tasks=(), erwartet=None):
    """Der Konsequenzimpuls der Einheit, nie ein Planungsimpuls. Aufrufer: das Werkzeug `backlog.konsequenz_impuls_geben` (E-PO und E-AM der Einheit). Verweigert in dieser Reihenfolge:
    automat_ausgeschaltet, impuls_ohne_recht (`impuls_recht`), stop, eintrag_unbekannt, nicht_tandem_der_einheit, pflichtfeld_leer, ursache_unbekannt,
    pflichtfeld_leer:adhoc, pflichtfeld_leer:erwartet, status_falsch (die Story wartet
    nicht auf den Impuls), stand_veraltet (S-586: `erwartet`, die Zahl roter Iterationen, für die er gilt, passt nicht), impuls_schon_gegeben, dann alles aus `adhoc.zum_konsequenzimpuls`. `tasks`: Liste von {was, erwartet, erwartet_typ, empfaenger}; der Impuls
    legt sie selbst mit Kante zur Story an (S-591), in derselben Transaktion: Ist einer ungültig, entsteht auch der Impuls nicht."""
    if not eingeschaltet():
        raise kern.Verweigert("automat_ausgeschaltet")
    if not impuls_recht(db):
        raise kern.Verweigert("impuls_ohne_recht", ersatz=IMPULS_ERSATZ)
    if kern.stop_aktiv():
        raise kern.Verweigert("stop")
    eintrag = db.execute("SELECT * FROM eintraege WHERE id = ? AND ebene = 'story'", (story,)).fetchone()
    if eintrag is None:
        raise kern.Verweigert("eintrag_unbekannt", id=story)
    m = kern.modell()
    if kern.einheit_des_tandems(akteur, m) is None or kern.einheit_des_tandems(akteur, m) != _einheit(eintrag, m)[0]:
        raise kern.Verweigert("nicht_tandem_der_einheit")
    kern.pflicht(ursache=ursache)
    if ursache not in SYSTEM_URSACHEN:  # S-1646: am System, nicht die Ursache einer Rückgabe
        raise kern.Verweigert("ursache_unbekannt", erlaubt=list(SYSTEM_URSACHEN))
    if not tasks:
        raise kern.Verweigert("pflichtfeld_leer:adhoc")
    if type(erwartet) is not int:  # H-21: jedes Verb trägt den erwarteten Zustand
        raise kern.Verweigert("pflichtfeld_leer:erwartet")
    if not _frei(eintrag) or sperre(db, eintrag) != "gesperrt_impuls":
        raise kern.Verweigert("status_falsch", status=eintrag["status"])
    rot = rote_iterationen(eintrag, db)
    if erwartet != rot:
        raise kern.Verweigert("stand_veraltet", erwartet=erwartet, rote_iterationen=rot)
    if db.execute("SELECT 1 FROM story_impulse WHERE story = ? AND rote_iterationen = ?", (story, rot)).fetchone():
        raise kern.Verweigert("impuls_schon_gegeben")
    neu = kern.neue_id(db, "SI")
    paket = diagnosepaket.vorlegen(db, story, "impuls", neu)  # S-597: vor dem Impuls
    db.execute("INSERT INTO story_impulse (id, story, rote_iterationen, ursache, von, ts) VALUES (?, ?, ?, ?, ?, ?)",
               (neu, story, rot, ursache, akteur, kern.jetzt_iso()))
    kennungen = adhoc.zum_konsequenzimpuls(db, akteur, neu, story, tasks)
    kern.nachweis("konsequenz.impuls", {"id": neu, "story": story, "rote_iterationen": rot, "ursache": ursache, "adhoc": kennungen, "akteur": akteur,
                                       "diagnosepaket": paket["id"], "paket_sha256": paket["sha256"]}, db=db)
    return neu


# --- S-582, Rechte-Teil: Schalter des Gründers über das Impulsrecht --------------------------------------------------------------
# Quelle: e-tobe-ablauf.md:164 („Story-Ebene durch E-PO mit E-AM“), final-onext.md:168. Wer den Impuls gibt, prüft `impuls_geben`
# (`nicht_tandem_der_einheit`); der Schalter gibt nur das Recht frei. Der Gesamtschalter `konsequenzautomat` bleibt davon unberührt.
IMPULS_ERSATZ = "Das Impulsrecht schaltet nur der Gründer im eigenen Terminal ein: ./firma konsequenzimpuls einschalten --grund \"…\" --mensch gruender."


def impuls_recht(db):
    """Ist das Recht auf den Konsequenzimpuls erteilt? An nur, wenn die zuletzt eingefügte Zeile in `konsequenzimpuls_schalter` (nach rowid, wie
    `p2.eingeschaltet`) genau `an` sagt. Nicht nach ts: ts ist die Wanduhr; nach einem Rücksprung der Uhr verlöre ein späteres Ausschalten sonst gegen ein
    früheres Einschalten (S-582 Nachbesserung). Ohne Zeile, mit einem anderen Wert oder einer unlesbaren Tabelle aus (fail-closed für eine Befugnis). Liest nur."""
    try:
        zeile = db.execute("SELECT stand FROM konsequenzimpuls_schalter ORDER BY rowid DESC LIMIT 1").fetchone()
        return zeile is not None and zeile["stand"] == IMPULS_AN
    except (sqlite3.Error, IndexError, KeyError, TypeError):
        return False


def _impulsrecht_schalten(mensch, grund, stand):
    """Eine Entscheidung des Gründers über das Impulsrecht. Erst der Weg (`nur_gruender_terminal`: nie Architekt, Dauerauftrag, Vollmacht, Stab-Sitzung, Lauf
    oder Agent), dann der Mensch, dann der Grund. Der Grund steht nur in der Tabelle, die Kette trägt sha256."""
    import planung  # spät: planung importiert backlog, backlog dieses Modul
    art = "konsequenzimpuls.einschalten" if stand == IMPULS_AN else "konsequenzimpuls.ausschalten"
    handlung_weg.nur_gruender_terminal(mensch, art)
    akteur = kern.mensch_pruefen(mensch)
    kern.pflicht(grund=grund)
    if len(grund) > planung.GO_TEXT_MAX:
        raise kern.Verweigert("text_zu_lang:grund", hoechstens=planung.GO_TEXT_MAX)
    with kern.transaktion() as db:
        kennung = kern.neue_id(db, "KIS")
        db.execute("INSERT INTO konsequenzimpuls_schalter (id, stand, grund, mensch, ts) VALUES (?, ?, ?, ?, ?)", (kennung, stand, grund, mensch, kern.jetzt_iso()))
        kern.nachweis(art, {"id": kennung, "stand": stand, "grund_sha256": hashlib.sha256(grund.encode("utf-8")).hexdigest()}, akteur=akteur, db=db)
    return {"id": kennung, "stand": stand}


@kern.antwortet
def impulsrecht_einschalten_mensch(mensch, grund):
    """`./firma konsequenzimpuls einschalten --grund …`: nur der Gründer im eigenen Terminal. Danach geben E-PO und E-AM der Einheit den Impuls über das Werkzeug
    `konsequenz_impuls_geben`, sofern auch `konsequenzautomat` true ist."""
    return _impulsrecht_schalten(mensch, grund, IMPULS_AN)


@kern.antwortet
def impulsrecht_ausschalten_mensch(mensch, grund):
    """`./firma konsequenzimpuls ausschalten --grund …`, derselbe Weg. Danach verweigert der Impuls wieder `impuls_ohne_recht`; gegebene Impulse bleiben."""
    return _impulsrecht_schalten(mensch, grund, IMPULS_AUS)
