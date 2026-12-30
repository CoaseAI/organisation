"""S-545 (G-41, T-11; Z-39 B-k7): Die Plattform führt die Zielphase P1 vom Auslöser bis zum Start der Planung, Stub-Ebene.

- Auslöser (P1.1, `eroeffnen`): Gruender eröffnet im eigenen Terminal einen Zielvorgang ZV-n zu einem Thema, einen je Thema. Ersteller ist der Stab; die Plattform gibt ihm
  den Auftrag mit eigenem Absender (`bus.plattform_senden`, Code `auftrag_an`). Mit ihm beginnt die Spur der Nachrichten (G-56).
- Entwurf (`entwurf_erkennen`, im Takt): Der Ersteller erledigt den Auftrag mit `delegate.task.done` (P1.3) und nennt den Vorgang im Ziel; die Plattform ordnet es zu.
  `entwurf_melden` ist dieselbe Meldung durch den Ersteller selbst; ein Werkzeug dafür wäre ein neues Recht und fehlt. Vorher läuft der feste Filter (S-547), danach Prüflauf und Runden wie bisher.
- Frist (T-11): Bleibt die Meldung aus, eskaliert der Takt an die nächste Stufe aus `is_alive.json` (Frist `planung_min`), nach der letzten an Gruender, je Stufe einmal.
  Jede Stufe ist eine Runde der Staffel in `eskalationen` (S-598); steht die Staffel dort schon weiter, gilt sie. `stufe` und `seit` am Vorgang tragen, was sie nicht
  kennt: die Frist des Erstellers und ob Gruender schon dran war. Eine Antwort auf die Eskalation hält die Frist nicht an, nur der gemeldete Entwurf.
  Code und Frist kommen je Stufe aus den Daten; für Gruender gilt der Code der letzten Stufe.
- Zielfreigabe (P1.8): Ist die letzte Runde passend, stellt der Takt den Zielantrag, je Runde einen, auch nach einer Ablehnung. Die Hashes von Paket, Vorlage, Antwort
  und Protokoll und `k2_hash` rechnet die Plattform; `k2_hash` prüft sie vor der Erteilung noch einmal (T-10). `k10_hash` ist der Referenzwert
  des Gründers aus seiner Antwort „passend“, die Plattform setzt ihn nie selbst; ohne ihn oder bei Abweichung kein Antrag und keine Wirkung (S-558).
  Den gerechneten Wert der Fähigkeiten-Tabelle hält der Nachweis des Antrags fest (`k10_gerechnet`, S-559); ohne gültige Tabelle kein Antrag.
  Vor der Erteilung rechnet sie ihn neu: Ist die Tabelle seit dem Antrag geändert oder unlesbar, wirkt die Erteilung nicht.
  Zu einem Ziel mit Vorgang stellt sonst niemand einen Antrag (`p1_fuehrt_plattform`), und nur der Antrag der Plattform wirkt (`p1_fremder_antrag`).
- Nach der Fertigmeldung (P1.3): Scheitert die feste Prüfung an etwas, das der Ersteller beheben kann, bekommt er die Weigerung als neuen Auftrag (`rueckgabe`),
  ebenso, wenn er den Auftrag mit einem anderen Code schließt. Geprüft und vorgelegt wird nur nach einer Fertigmeldung: Ändert er das Ziel unter der laufenden
  Runde, fordert der Takt sie an. Ohne sein Zutun ersetzt der Takt die Runde nur, wenn ihr Prüfer oder der `k10_hash` der Antwort nicht mehr gilt (`runde_ersetzen`).
- Planungsstart (P1.12): Nach der Freigabe meldet die Plattform Gruender „P1 abgeschlossen“. Ein Ziel mit Vorgang ohne diese Freigabe lässt die Planung nicht starten
  (`p1_offen`); gestartet wird sie weiter von einem Menschen.
- Weigerung im Takt: Verweigert ein Schritt, steht es als REFUSED in der Kette und Gruender bekommt eine Nachricht, je Vorgang einmal, bis sich der Grund ändert. Ein
  Treffer des Sicherheitsfilters geht als `escalation.raise`. S-574 (D-2): Jede solche `escalation.raise` gehört zu der einen Eskalation am Vorgang
  (`eskalation.aufnehmen`, Grund `p1_weigerung`), auch neben der Staffel; sie endet mit ihrem Anlass (`eskalation.anlass_beenden`).

Schalter `zielphase.json`: aus; dann entsteht kein Vorgang, und der Takt tut nichts. Ist er an, braucht jeder neue Zielantrag zu einem Ziel eines Agenten einen Vorgang
(`p1_ohne_vorgang`). Bestand geht wie bisher: ein vor dem Einschalten gestellter Antrag, ein schon freigegebenes Ziel und ein Ziel, das ein Mensch vor dem
Einschalten selbst angelegt hat (der Gründer als Ersteller ist in P1 nicht gebaut; bei Schalter an verweigert `ziel anlegen` mit `p1_ziel_eroeffnen`, S-552). Die Tore an einem Ziel mit Vorgang gelten auch, wenn der Schalter danach aus ist; dann löst `beenden` das Ziel vom
Vorgang; hat es schon einen Prüflauf, bleiben Lauf und Runden am Ziel (siehe dort). S-1678: Bei Schalter aus verlangen Antrag und Erteilung an einem Ziel ohne
laufenden Vorgang weder Prüflauf noch Runde; Sicherheitsfilter und Bindung an die beantragte Fassung gelten immer (`zielrunden`). Grenzen: kein Werkzeug ruft `eroeffnen` auf, der Stab eröffnet also noch
nichts selbst; Rückfluss aus P8.9 und Termin sind keine Auslöser.
Der Code `delegate.task.assign` aus G-41 ist Menschen vorbehalten (Decke `decke`, nicht `system`), deshalb `auftrag_an`.
S-549 (KA-Stab): Der Stab in P1 nach Klasse A. Er darf eröffnen und den Entwurf melden, wenn die wirksame k2-Datei die Zeile 3.1 trägt (`k2.pruefen`, mit Hash und
Antrag); heute hat sie keine Zeile, also verweigert (`k2_zeile_fehlt`). Steht die Zeile auf L0 (tabu), verweigert `k2_zeile_gesperrt`; L1 bis L4 unterscheidet dieses
Modul nicht. Nie darf er ein Ziel mit Vorgang freigeben oder dessen Planung starten, auch nicht in der Stab-Sitzung (in P1 vertritt der Stab nie). Beides geht im
eigenen Terminal und unter der Vollmacht des Architekten; wer dort entscheidet und was sonst gilt, regeln wie bisher E-16 und die Vollmacht, hier wird nichts enger.
S-552 (k2-Zeilen 3.1 und 2.2): Gruender eröffnet und beendet über `./firma ziel eroeffnen` und `./firma ziel beenden`. Nimmt er eine Zielfreigabe zurück, ist P1 wieder
offen (`wieder_offen`). Bei Schalter an legt `./firma ziel anlegen` (E16-05) kein bereites Ziel ohne Vorgang mehr an, auf keinem Weg, auch nicht in der
Stab-Sitzung oder unter der Vollmacht (`backlog._ziel_anlegen_p1`, `p1_ziel_eroeffnen`); bei Schalter aus wie bisher (Entscheidung 099).
S-553 (Zeilen 3.3/3.7, 4.1/4.2): `./firma ziel runde` zeigt die Runde, `./firma ziel antworten` beantwortet sie. Kommt sie zurück, gibt die Plattform den Rücklauf
mit den Antworten an den Ersteller (P1.7 nach P1.2, `ruecklauf`; Code `auftrag_an` statt `delegate.task.return`, der wie `delegate.task.assign` nicht der Plattform
gehört). Ein Impuls der Art ziele öffnet P1 wieder. Die Runde legt der Takt vor (`pruefen_und_vorlegen`). Grenze: Ein geändertes Kriterium an einem schon
freigegebenen Ziel geht weiter über den Antrag aus S-507 (Freigabe Art kriterium, nur Gruender im eigenen Terminal), ohne Prüflauf, Runde und Filter; der Vorgang
bleibt dabei `freigegeben`. S-554 schließt diese Grenze für Ziele mit Vorgang (unten).
S-554 (KA-Ziel): Mit der Abnahme oder dem Verwerfen des Ziels endet auch sein Vorgang (`nach_ende`). Wird die Zielfreigabe eines abgenommenen Ziels zurückgenommen,
lebt der Vorgang wieder auf (`wieder_offen`), die Tore gelten weiter. Einen Vorgang, dessen Ziel schon vorher am Ende war, beendet der Takt bei Schalter an.
Ein Zielkriterium eines Ziels mit Vorgang ändert sich nur über P1 (`kriterium_pruefen`, Entscheidung 100): Der Antrag aus S-507 verweigert dort
`p1_fuehrt_plattform`, beim Beantragen und vor der Wirkung eines schon gestellten Antrags; Gruender gibt in der Planung des Ziels einen Impuls der Art ziele
(ohne laufende Planung nach dem Start) oder nimmt eine Zielfreigabe des Sparrings zurück, dann folgen Filter, Prüflauf, Runde und Antrag der Plattform. Seine
eigene Zielfreigabe nimmt Gruender nicht zurück (`bereits_entschieden`). Ein Ziel ohne Vorgang ändert sich wie bisher (S-507).
S-555 (KA-Planung): Nimmt ein Mensch ein freigegebenes Ziel aus der Planung, meldet die Plattform Gruender, dass sie wieder starten kann (`nach_entfernen`).
Go vorab setzen und Zurückstellen nach dem Start gehen wie der Start nur bei abgeschlossenem P1 jedes Ziels mit Vorgang (`planung_pruefen`, `p1_offen`; Entscheidung
104); das Zurücknehmen eines Go vorab geht immer.
S-557 (H-k2-Regel): Zu einem Ziel mit Vorgang gibt es ohne `k2_hash` der wirksamen k2-Datei weder Antrag noch Erteilung (`k2_hash_fehlt`, `k2_nicht_wirksam`).
`k2_hash` ist der sha256 der Bytes von `klasse-a.json` (S-559). Getrennt davon rechnet die Plattform `k2_block_hash` über den Tabellenblock `| Inventar |` im Feld
messbar eines Zielkriteriums (Trägertext H-k2-Regel; `zielrunden.k2_block_hash`, Entscheidung 101): Trägt ein Kriterium den Block, steht der Wert im Antrag der
Plattform und wird vor der Erteilung nachgerechnet (`k2_block_hash_fehlt`, `k2_block_hash_abweichung`; mehrere Blöcke `k2_block_mehrdeutig`). Grenze: Ein Ziel ohne
den Block hat keinen `k2_block_hash`; die Plattform verlangt den Block nicht und vergleicht ihn nicht mit `k2-handlungen.yaml`.
Checked by: tests/test_p1_probefirma.py (Klassen Zielphase und StabInP1), tests/test_b_k10_p1_teile.py."""
import json
import re
import unicodedata
from pathlib import Path

import bus
import eskalation
import fristuhr
import k10
import k2
import kern
import teilfreigabe
import zielfilter
import zielpruefung
import zielrunden

DATEI = Path(__file__).with_name("zielphase.json")
VERSION = 1
SCHALTER = ("aus", "an")
ABSENDER = "plattform"
FERTIG_TEXT = "Fertig: diese Nachricht mit delegate.task.done erledigen, mit keinem anderen Code."
ENTFALLEN = "entfallen, Sicherheitsbefund"
THEMA_MAX = 200  # Zeichen, Annahme
ENDE = ("abgenommen", "verworfen")
K2_ZIEL_ANLEGEN = ("3.1", "k2-Z3.1")  # k2-Zeile 3.1 „Ziel anlegen (Stab nur Entwurf)“, Schreibweisen wie `k2.ist_p1`
K2_TABU = "L0"  # model/README.md: L0 ist `tabu`
ESKALIERT = ("sicherheit_treffer", "zielrunden_erschoepft", "zielauftrag_erschoepft")  # diese Weigerungen gehen als escalation.raise an den Gründer
VORGANG = re.compile(r"(?<![\w-])ZV-[0-9]+(?![\w-])")
WEGE_P1 = ("terminal", "vollmacht")  # `kern.weg_aus_kontext`
FERTIG = "delegate.task.done"  # P1.3: Damit erledigt der Ersteller den Auftrag der Plattform
OHNE_FERTIG = "auftrag_ohne_fertigmeldung"
ERSCHOEPFT = "zielauftrag_erschoepft"
MARKE = "zielauftrag:"  # Marke je geschlossenem Auftrag in `takt_versuche`, in derselben Transaktion wie die Nachricht an den Gründer.
# Sie steht in `takt.BLEIBEN` und in der Ausnahme von `launcher.oeffnen`, hat `gemeldet` 0 (keine stehende Arbeit) und fällt mit dem Ende des Vorgangs (`_schliessen`).
GEMELDET, VERBRAUCHT = "gemeldet", "verbraucht"  # ohne Fertigmeldung geschlossen; mit der abgewiesenen Fertigmeldung abgegolten
WEITER = " Der Auftrag lautet weiter: "  # danach steht in einer Rückgabe der Auftrag, der weiter gilt
# Weigerungen der festen Prüfung, die der Ersteller mit seinen Werkzeugen beheben kann (P1.3 nach P1.2). Ein Sicherheitsbefund geht dazu wie bisher an den Gründer.
RUECKGABE = frozenset(("zielentwurf_nicht_eindeutig", "ohne_kriterien", "p1_ohne_firmenwissen", "quelle_nicht_gelesen", "sicherheit_treffer", "feld_leer",
                       "kennung_unbekannt", "dublette"))


def aktiv():
    """True, wenn der Schalter an ist. Unlesbare oder unbekannte Daten: verweigert mit `zielphase_daten_ungueltig`."""
    try:
        daten = json.loads(DATEI.read_text(encoding="utf-8"))
        gueltig, wert = daten["version"] == VERSION, daten["schalter"]
    except (OSError, ValueError, KeyError, TypeError):
        gueltig, wert = False, None
    if not gueltig or wert not in SCHALTER:
        raise kern.Verweigert("zielphase_daten_ungueltig")
    return wert == "an"


def _nur_aktiv():
    if not aktiv():
        raise kern.Verweigert("zielphase_aus")


def _vorgang(db, kennung):
    zeile = db.execute("SELECT * FROM ziel_vorgaenge WHERE id = ?", (kennung,)).fetchone()
    if zeile is None:
        raise kern.Verweigert("zielvorgang_unbekannt", vorgang=str(kennung)[:32])
    return zeile


def zu_ziel(db, ziel):
    """Der Vorgang zu diesem Ziel, sonst None. Ein beendeter zählt nicht."""
    return db.execute("SELECT * FROM ziel_vorgaenge WHERE ziel = ? AND ziel != '' AND stand != 'beendet'", (ziel,)).fetchone()


def _ausloeser(db):
    """Wer P1 eröffnen darf: Gruender im eigenen Terminal, der Stab nur nach Klasse A (S-549)."""
    k = kern.kontext()
    if k["art_akteur"] == "agent" and kern.ist_stab(k["agent"]):
        _stab_klasse_a()
        return k["agent"]
    return zielrunden._gruender()


def _stab_klasse_a():
    """Verweigert, wenn die k2-Datei nicht wirksam ist, die Zeile 3.1 nicht trägt oder sie in einer ihrer Schreibweisen auf L0 steht."""
    zeilen = _k2_wirksam()["zeilen"]
    stufen = [z["stufe"] for z in zeilen if z["code"] in K2_ZIEL_ANLEGEN]
    if not stufen:
        raise kern.Verweigert("k2_zeile_fehlt", zeile=K2_ZIEL_ANLEGEN[0])
    if K2_TABU in stufen:
        raise kern.Verweigert("k2_zeile_gesperrt", zeile=K2_ZIEL_ANLEGEN[0], stufe=K2_TABU)


def _k2_wirksam():
    """Die geprüfte k2-Datei. Struktur, Hash der Datei oder Antrag ungültig: `k2_nicht_wirksam`."""
    try:
        return k2.pruefen()
    except k2.K2Fehler as e:
        raise kern.Verweigert("k2_nicht_wirksam", k2=e.grund) from None
    except (OSError, ValueError, AttributeError, TypeError):
        raise kern.Verweigert("k2_nicht_wirksam", k2="k2_unlesbar") from None


def _k2_regel(db, ziel, gegenstand):
    """S-557 (H-k2-Regel, Teil der Plattform): Ein Zielantrag der Plattform trägt immer den `k2_hash` der wirksamen k2-Datei. Fehlt er, gilt nicht „wie bisher“ wie an einem
    Ziel ohne Vorgang, sondern `k2_hash_fehlt`; eine Datei, deren Hash oder Antrag nicht gilt, trägt keine Freigabe. Trägt ein Kriterium des Ziels den Tabellenblock
    `| Inventar |`, trägt der Antrag auch dessen `k2_block_hash`, nachgerechnet aus der jetzigen Fassung (`k2_block_hash_fehlt`, `k2_block_hash_abweichung`)."""
    if "k2_hash" not in gegenstand:
        raise kern.Verweigert("k2_hash_fehlt")
    zielrunden.k2_hash_pruefen(gegenstand)
    zielrunden.k2_block_pruefen(db, ziel, gegenstand, gefordert=True)
    _k2_wirksam()


def eroeffnen(db, thema):
    """P1.1: eröffnet den Zielvorgang und vergibt den Auftrag an den Ersteller, in der offenen Transaktion."""
    _nur_aktiv()
    akteur = _ausloeser(db)
    kern.pflicht(thema=thema)
    thema = " ".join(thema.split())
    if len(thema) > THEMA_MAX:
        raise kern.Verweigert("thema_zu_lang", zeichen=len(thema), hoechstens=THEMA_MAX)
    zielfilter.pruefen({"thema": thema})  # Der Auftrag trägt das Thema zu einem Modell
    schluessel = unicodedata.normalize("NFKC", thema).casefold()
    for zeile in db.execute("SELECT v.id, v.thema, e.status FROM ziel_vorgaenge v LEFT JOIN eintraege e ON e.id = v.ziel WHERE v.stand != 'beendet'").fetchall():
        if unicodedata.normalize("NFKC", zeile["thema"]).casefold() == schluessel and zeile["status"] not in ENDE:
            raise kern.Verweigert("vorgang_offen", vorgang=zeile["id"])
    kennung, ersteller, ts = kern.neue_id(db, "ZV"), kern.STAB_AGENT, kern.jetzt_iso()
    auftrag = bus.plattform_senden(db, ABSENDER, ersteller, bus.AUFTRAG, kennung,
                                   f"P1 {kennung}: Zielentwurf zum Thema „{thema}“. Abnahme: Pflichtfelder und Kriterien. "
                                   f"Nenne {kennung} in einem Feld des Ziels. {FERTIG_TEXT}")
    db.execute("INSERT INTO ziel_vorgaenge (id, thema, stand, ersteller, eroeffnet_von, auftrag, stufe, seit, erstellt) VALUES (?, ?, 'offen', ?, ?, ?, 0, ?, ?)",
               (kennung, thema, ersteller, akteur, auftrag, ts, ts))
    kern.nachweis("zielphase.eroeffnen", {"id": kennung, "ersteller": ersteller, "auftrag": auftrag, "thema_sha256": zielpruefung.sha256(thema)}, db=db)
    return {"id": kennung, "ersteller": ersteller, "auftrag": auftrag, **_voraussetzung(ersteller)}


def _voraussetzung(ersteller):
    """Was dem Vorgang schon beim Eröffnen fehlt, damit der Gründer es vorher weiß: Ohne die k2-Zeile nimmt der Takt den Entwurf des Stabs nicht an."""
    try:
        if kern.ist_stab(ersteller):
            _stab_klasse_a()
    except kern.Verweigert as e:
        return {"hinweis": f"Der Takt nimmt den Entwurf erst an, wenn das behoben ist: {e.grund}."}
    return {}


def entwurf_melden(db, vorgang, ziel):
    """Der Ersteller meldet seinen Zielentwurf zum Vorgang. Ein Text mit Befund kommt nicht weiter (S-547)."""
    _nur_aktiv()
    zeile, wer = _vorgang(db, vorgang), kern.ich()
    if wer["id"] != zeile["ersteller"]:
        raise kern.Verweigert("nur_ersteller", vorgang=vorgang)
    if kern.ist_stab(wer["id"]):
        _stab_klasse_a()
    _entwurf_pruefen(db, zeile, ziel)
    db.execute("UPDATE ziel_vorgaenge SET ziel = ?, stand = 'entwurf', seit = ? WHERE id = ?", (ziel, kern.jetzt_iso(), vorgang))
    kern.nachweis("zielphase.entwurf_melden", {"id": vorgang, "ziel": ziel}, db=db)
    return {"id": vorgang, "ziel": ziel}


def _entwurf_pruefen(db, zeile, ziel):
    """Dieselben Bedingungen für die Meldung des Erstellers und für den Takt, der sie aus dem Zustand erkennt."""
    if zeile["stand"] != "offen":
        raise kern.Verweigert("zielvorgang_nicht_offen", stand=zeile["stand"])
    eintrag = db.execute("SELECT ebene, status, ersteller FROM eintraege WHERE id = ?", (ziel,)).fetchone()
    if eintrag is None or eintrag["ebene"] != "ziel":
        raise kern.Verweigert("kein_ziel")
    if eintrag["status"] != "entwurf":
        raise kern.Verweigert("status_falsch", status=eintrag["status"])
    if eintrag["ersteller"] != zeile["ersteller"]:
        raise kern.Verweigert("ziel_fremder_ersteller", ziel=ziel)
    if zu_ziel(db, ziel) is not None:
        raise kern.Verweigert("ziel_hat_vorgang", ziel=ziel)
    import backlog  # spät: backlog lädt über planung und freigabe viele Module
    if backlog._zielfreigabe_offen(db, ziel) is not None:  # ein Antrag aus der Zeit vor dem Vorgang liefe an der Plattform vorbei
        raise kern.Verweigert("ziel_liegt_zur_freigabe")
    backlog.ziel_pruefen_fuer_freigabe(db, ziel)
    zielfilter.tor(db, ziel)


def _fertig(db, zeile):
    """Der Empfänger hat den laufenden Auftrag der Plattform selbst mit `FERTIG` erledigt (`bus.erledigen`, nur der Empfänger), oder einen Auftrag des Gründers
    dazu. Ein Auftrag, den die Plattform schließt, trägt einen anderen Code. Eine verbrauchte Fertigmeldung (`_erschoepft_melden`) zählt nicht mehr."""
    return any(n["an"] == zeile["ersteller"] and n["erledigt_code"] == FERTIG and _marke(db, n["id"]) != VERBRAUCHT for n in _geschlossene(db, zeile))


def _auftraege(db, zeile):
    """Der laufende Auftrag der Plattform und die des Gründers dazu; leer ohne laufenden Auftrag."""
    auftrag = db.execute("SELECT id, an, status, erledigt_code FROM nachrichten WHERE id = ?", (zeile["auftrag"],)).fetchone()
    return [auftrag, *_auftraege_des_gruenders(db, zeile)] if auftrag is not None else []


def _geschlossene(db, zeile):
    return [n for n in _auftraege(db, zeile) if n["status"] == "erledigt"]


def _marke(db, nachricht):
    zeile = db.execute("SELECT zustand FROM takt_versuche WHERE schluessel = ?", (MARKE + nachricht,)).fetchone()
    return zeile["zustand"] if zeile is not None else ""


def _erschoepft_melden(db, vorgang, gruende, nachrichten, zustand):
    """Nach `zielauftrag_erschoepft`, alles in dieser Transaktion: Marke je geschlossenem Auftrag, gemerkte Weigerung und Nachricht an den Gründer. Ob gemeldet wird,
    entscheiden die Marken: Ohne einen Auftrag, der noch keine trägt, geschieht nichts. `nachrichten` sind beim Abweisen genau die, die der Prüfung vorlagen; sie
    zählen danach nicht mehr (`VERBRAUCHT`), und der Entwurf kommt erst mit der nächsten Fertigmeldung weiter."""
    zielpruefung._plattformlauf()
    neu = [n for n in nachrichten if _marke(db, n) != VERBRAUCHT and (zustand == VERBRAUCHT or not _marke(db, n))]
    if not neu:
        return
    for nachricht in neu:
        db.execute("INSERT OR REPLACE INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, ?, 0, 0)", (MARKE + nachricht, zustand))
    _weigerung_schreiben(db, vorgang, gruende, nachrichten=neu)


def entwurf_erkennen(db, vorgang):
    """P1.3, Schritt des Takts: Der Ersteller hat den Auftrag fertig gemeldet. Sein Entwurf ist der eine, der den Vorgang (und keinen anderen) nennt; geraten wird
    nicht (`zielentwurf_nicht_eindeutig`). Es gelten die Bedingungen der Meldung, für den Stab auch die Zeile der Klasse A. Liefert das Ziel oder ''."""
    zielpruefung._plattformlauf()
    zeile = _vorgang(db, vorgang)
    if zeile["stand"] != "offen" or not _fertig(db, zeile):
        return ""
    if kern.ist_stab(zeile["ersteller"]):
        _stab_klasse_a()
    entwuerfe = db.execute("SELECT * FROM eintraege e WHERE ebene = 'ziel' AND status = 'entwurf' AND ersteller = ? AND NOT EXISTS "
                           "(SELECT 1 FROM ziel_vorgaenge v WHERE v.ziel = e.id AND v.stand != 'beendet') ORDER BY rowid", (zeile["ersteller"],)).fetchall()
    ziele = [e["id"] for e in entwuerfe if {k for feld in zielpruefung.ZIEL_FELDER for k in VORGANG.findall(e[feld])} == {vorgang}]
    if len(ziele) != 1:
        raise kern.Verweigert("zielentwurf_nicht_eindeutig", vorgang=vorgang, gefunden=len(ziele), ersatz=f"Genau ein Entwurf nennt {vorgang} in einem Feld.")
    _entwurf_pruefen(db, zeile, ziele[0])
    db.execute("UPDATE ziel_vorgaenge SET ziel = ?, stand = 'entwurf', seit = ? WHERE id = ?", (ziele[0], kern.jetzt_iso(), vorgang))
    kern.nachweis("zielphase.entwurf_erkennen", {"id": vorgang, "ziel": ziele[0], "auftrag": zeile["auftrag"]}, db=db)
    return ziele[0]


def beenden(db, vorgang, grund):
    """Gruender beendet einen Vorgang, unabhängig vom Schalter: ohne Ziel jederzeit, mit Ziel nur, solange es Entwurf ist und kein Antrag offen liegt. Ein Ziel
    ohne Prüflauf geht danach wie eines ohne Vorgang. Prüfläufe und Runden bleiben am Ziel: Sein Antrag verlangt weiter eine passende Runde zum letzten Lauf, und der
    Zähler läuft weiter. `hinweis` nennt dem Gründer dann die Auswege. Offene Nachrichten der Plattform an Agenten zu diesem Vorgang und offene Aufträge des
    Gründers zu ihnen schließt die Plattform, sie wecken niemanden mehr; seine nennt sie ihm in einer Nachricht."""
    import backlog
    zielrunden._gruender()
    zeile = _vorgang(db, vorgang)
    kern.pflicht(grund=grund)
    if zeile["stand"] == "beendet" or (zeile["ziel"] and zielpruefung.ziel_status(db, zeile["ziel"]) != "entwurf"):
        raise kern.Verweigert("zielvorgang_nicht_offen", stand=zeile["stand"])
    antrag = backlog._zielfreigabe_offen(db, zeile["ziel"]) if zeile["ziel"] else None
    if antrag is not None:
        raise kern.Verweigert("ziel_liegt_zur_freigabe", freigabe=antrag, ersatz="Erst entscheidet Gruender über die offene Freigabe.")
    offen = _schliessen(db, vorgang)
    kern.nachweis("zielphase.beenden", {"id": vorgang, "ziel": zeile["ziel"], "nachrichten": offen, "grund_sha256": zielpruefung.sha256(grund)}, db=db)
    return {"id": vorgang, "stand": "beendet", **_nach_beenden(db, zeile["ziel"])}


def _nach_beenden(db, ziel):
    """Was am Ziel nach dem Beenden noch geht, wenn es schon einen Prüflauf hat."""
    if not ziel or zielpruefung.letzter_lauf(db, ziel) is None:
        return {}
    try:
        if not aktiv():
            return {}  # S-1678: bei Schalter aus geht der Antrag ohne Runde
    except kern.Verweigert:  # ungültige Daten: der Hinweis bleibt
        pass
    try:
        erschoepft = zielrunden.erschoepft(db, ziel)
    except kern.Verweigert:  # ungültige Daten halten das Beenden nicht auf
        erschoepft = True
    neu = ("" if erschoepft else "; oder bei eingeschalteter Zielphase einen neuen Vorgang eröffnen, den das Ziel nennt, dann folgt die nächste Runde")
    return {"hinweis": f"{ziel} hat Prüflauf und Runden, sie bleiben. Ohne passende Runde zum letzten Lauf geht kein Antrag. Ausweg: "
                       f"./firma verwerfen {ziel} --grund <Grund>{neu}."}


def _schliessen(db, vorgang):
    """Der Vorgang ist beendet, offene Nachrichten der Plattform an Agenten zu ihm und Aufträge des Gründers dazu sind erledigt. Liefert deren Kennungen. Nur hier
    schließt die Plattform Aufträge des Gründers, und sie nennt sie ihm. Die Marken der Aufträge des Vorgangs fallen mit ihm."""
    db.execute("UPDATE ziel_vorgaenge SET stand = 'beendet' WHERE id = ?", (vorgang,))
    db.execute("DELETE FROM takt_versuche WHERE schluessel IN (SELECT ? || id FROM nachrichten WHERE vorgang = ? OR vorgang IN "
               "(SELECT id FROM nachrichten WHERE vorgang = ?))", (MARKE, vorgang, vorgang))
    offen = [z["id"] for z in db.execute("SELECT id FROM nachrichten WHERE vorgang = ? AND von = ? AND an != 'gruender' AND status = 'offen' ORDER BY rowid", (vorgang, ABSENDER))]
    gruender = _gruender_offen(db, vorgang)
    offen += gruender
    for nachricht in offen:
        db.execute("UPDATE nachrichten SET status = 'erledigt', erledigt_code = ?, erledigt_ts = ? WHERE id = ?", (bus.MITWISSEN, kern.jetzt_iso(), nachricht))
    if gruender:
        bus.plattform_senden(db, ABSENDER, "gruender", bus.meldung_code("gruender"), vorgang,
                             f"P1 {vorgang} ist beendet. Damit geschlossen, ohne Erledigung durch den Ersteller: deine Aufträge {', '.join(gruender)}.")
    return offen


def _gruender_offen(db, vorgang):
    """Die offenen Aufträge des Gründers an den Ersteller zu einer Nachricht der Plattform an ihn in diesem Vorgang. Andere Aufträge des Gründers bleiben unberührt."""
    return [z["id"] for z in db.execute("SELECT n.id FROM nachrichten n JOIN ziel_vorgaenge v ON v.id = ? WHERE n.von = 'mensch:gruender' AND n.an = v.ersteller "
                                        "AND n.code = ? AND n.status = 'offen' AND n.vorgang IN (SELECT id FROM nachrichten WHERE vorgang = v.id AND von = ? "
                                        "AND an = v.ersteller) ORDER BY n.rowid", (vorgang, bus.AUFTRAG, ABSENDER))]


def nach_ende(db, ziel, status):
    """S-554 (KA-Ziel): Das Ziel ist abgenommen oder verworfen, sein Vorgang damit beendet. Ohne Vorgang oder bei anderem Stand des Ziels ohne Wirkung. Wer abnehmen
    und verwerfen darf, regelt E-16, hier wird nichts weiter und nichts enger."""
    zeile = zu_ziel(db, ziel)
    if zeile is None or status not in ENDE or zielpruefung.ziel_status(db, ziel) != status:
        return
    kern.nachweis("zielphase.nach_ende", {"id": zeile["id"], "ziel": ziel, "status": status, "nachrichten": _schliessen(db, zeile["id"])}, db=db)


KRITERIUM_ERSATZ = ("Ein Zielkriterium eines Ziels mit Zielvorgang ändert sich nur über P1: Gruender gibt in der Planung des Ziels einen Impuls der Art ziele "
                    "(`./firma planung impuls`; steht das Ziel in keiner laufenden Planung, nach `./firma planung starten`), oder er nimmt eine Zielfreigabe des "
                    "Sparrings zurück (`./firma freigabe ablehnen <A-n> --mensch gruender`). Dann ist das Ziel wieder Entwurf, der Ersteller ändert das Kriterium, und "
                    "Filter, Prüflauf, Runde und Antrag der Plattform folgen.")


def kriterium_pruefen(db, ziel):
    """S-554 (KA-Ziel, „Zielkriterium inhaltlich ändern“; Entscheidung 100): Ein Kriterium eines Ziels mit Vorgang ändert sich nur über P1, nie über den
    Antrag aus S-507 (Freigabe Art kriterium), der ohne Filter, Prüflauf und Runde wirkt. Gilt wie die übrigen Tore an einem Ziel mit Vorgang unabhängig vom
    Schalter, beim Beantragen (`backlog.kriterium_aendern_beantragen`) und vor der Wirkung eines schon gestellten Antrags (`backlog.kriterium_freigabe_wirken`).
    Ablehnen bleibt möglich. Ohne Vorgang ohne Wirkung (wie bisher, S-507)."""
    zeile = zu_ziel(db, ziel)
    if zeile is not None:
        raise kern.Verweigert("p1_fuehrt_plattform", vorgang=zeile["id"], ersatz=KRITERIUM_ERSATZ)


def ende_nachholen(db, vorgang):
    """S-554, Schritt des Takts: Das Ziel war schon am Ende, als es `nach_ende` noch nicht gab."""
    ziel = _vorgang(db, vorgang)["ziel"]
    if ziel:
        nach_ende(db, ziel, zielpruefung.ziel_status(db, ziel))


@kern.antwortet
def eroeffnen_mensch(mensch, thema):
    """S-552 (k2-Zeile 3.1, P1.1): `./firma ziel eroeffnen --thema …`. Nur Gruender im eigenen Terminal, nie auf dem Weg des Architekten oder in einer Sitzung."""
    kern.mensch_pruefen(mensch)
    zielrunden._gruender()
    with kern.transaktion() as db:
        return eroeffnen(db, thema)


@kern.antwortet
def beenden_mensch(mensch, vorgang, grund):
    """S-552 (k2-Zeile 3.1): `./firma ziel beenden ZV-n --grund …`. Nur Gruender im eigenen Terminal."""
    kern.mensch_pruefen(mensch)
    with kern.transaktion() as db:
        return beenden(db, vorgang, grund)


@kern.antwortet
def runde_mensch(mensch, ziel):
    """S-553 (k2-Zeile 3.3, P1.7): die letzte Runde eines Ziels mit ihrer Vorlage (Befunde, Rückfragen, Hinweis). Nur Gruender im eigenen Terminal. Liest nur."""
    kern.mensch_pruefen(mensch)
    zielrunden._gruender()
    with kern.lesen() as db:
        zeile = zielrunden.letzte(db, ziel)
        if zeile is None:
            raise kern.Verweigert("zielrunde_unbekannt", ziel=ziel)
        return {"ziel": ziel, "nummer": zeile["nummer"], "urteil": zeile["urteil"], "vorlage": json.loads(zielrunden.pruefen(zeile)["vorlage"])}


def _zuordnung(texte):
    """{Nummer: Text} aus `<Nummer>=<Text>`. Eine Nummer doppelt oder ohne Text ist keine Antwort."""
    paare = [tuple(teil.strip() for teil in text.partition("=")[::2]) for text in texte or ()]
    if any(not nummer or not wert for nummer, wert in paare) or len({nummer for nummer, _ in paare}) != len(paare):
        raise kern.Verweigert("zielrunde_antwort_ungueltig", erwartet="<Nummer>=<Text>, jede Nummer einmal")
    return dict(paare)


@kern.antwortet
def antworten_mensch(mensch, ziel, nummer, urteil, antworten=(), begruendungen=(), zurueck=(), k10_hash=""):
    """S-553 (k2-Zeile 3.3, P1.7 „Passend?“): Gruender beantwortet die offene Runde im eigenen Terminal. Es prüft und schreibt `zielrunden.antworten`."""
    kern.mensch_pruefen(mensch)
    zielrunden._gruender()
    antwort = {"urteil": urteil, "antworten": _zuordnung(antworten), "begruendungen": _zuordnung(begruendungen)}
    if zurueck:
        antwort["teile_zurueck"] = list(zurueck)
    if k10_hash:  # S-558: der Referenzwert des Gründers
        antwort["k10_hash"] = k10_hash
    with kern.transaktion() as db:
        ergebnis = zielrunden.antworten(db, ziel, nummer, antwort)
        if urteil == "zurueck":
            ruecklauf(db, ziel)
        return ergebnis


def ruecklauf(db, ziel):
    """S-553 (P1.7): Die letzte Runde kam zurück; der Ersteller bekommt den Auftrag mit Rückfragen, Befunden und Antworten. Trägt ein Text darin einen
    Sicherheitsbefund, gehen nur die Nummern hinaus: Den Auftrag liest ein Modell. Ohne Vorgang, bei Schalter aus oder anderem Urteil ohne Wirkung."""
    vorgang, runde = zu_ziel(db, ziel), zielrunden.letzte(db, ziel)
    if vorgang is None or runde is None or runde["urteil"] != "zurueck" or not aktiv() or zielrunden.erschoepft(db, ziel):
        return ""  # S-548: nach der letzten Runde kein Auftrag mehr, der Takt eskaliert an den Gründer
    hinweis = zielrunden.regeln()["hinweise"].get(runde["runde"] + 1, "")
    vorlage, antwort = json.loads(zielrunden.pruefen(runde)["vorlage"]), json.loads(runde["antwort"])
    inhalt = {"rueckfragen": [{"nummer": r["nummer"], "frage": r["frage"], "antwort": antwort["antworten"][r["nummer"]]} for r in vorlage["rueckfragen"]],
              "befunde": [{**b, "begruendung": antwort["begruendungen"].get(b["nummer"], "")} for b in vorlage["befunde"]],
              "teile_zurueck": antwort.get("teile_zurueck", [])}
    gesperrt = bool(zielfilter.befunde(inhalt))
    if gesperrt:
        inhalt = {"rueckfragen": [r["nummer"] for r in vorlage["rueckfragen"]], "befunde": [b["nummer"] for b in vorlage["befunde"]],
                  "texte": "entfallen, Sicherheitsbefund"}
    nachricht = bus.plattform_senden(db, ABSENDER, vorgang["ersteller"], bus.AUFTRAG, vorgang["id"],
                                     f"P1 {vorgang['id']}: {ziel} kam in Runde {runde['runde']} zurück. Ändere das Ziel. Antworten: "
                                     f"{json.dumps(inhalt, ensure_ascii=False, sort_keys=True)}" + (f" Hinweis zu Runde {runde['runde'] + 1}: {hinweis}." if hinweis else "")
                                     + f" {FERTIG_TEXT}")
    db.execute("UPDATE ziel_vorgaenge SET auftrag = ? WHERE id = ?", (nachricht, vorgang["id"]))
    kern.nachweis("zielphase.ruecklauf", {"id": vorgang["id"], "ziel": ziel, "nummer": runde["nummer"], "nachricht": nachricht, "gesperrt": gesperrt,
                                          "antwort_sha256": runde["antwort_sha256"]}, db=db)
    return nachricht


def _stufen(db, zeile, m):
    """[(Agent, Frist in Minuten, Code, Stufe der Staffel)] ab dem Ersteller, in der Reihenfolge der Daten. Eine Stufe, die sich am Vorgang nicht auflösen lässt, fällt weg."""
    kette = []
    for stufe in eskalation.stufen():
        try:
            kette.append((eskalation.empfaenger(db, stufe["ziel"], zeile["id"], m), stufe["planung_min"], stufe["code"], stufe["stufe"]))
        except kern.Verweigert as e:
            if e.grund != "empfaenger_unbekannt":
                raise
    agenten = [stufe[0] for stufe in kette]
    if zeile["ersteller"] not in agenten:
        raise kern.Verweigert("eskalationsziel_fehlt", vorgang=zeile["id"])
    return kette[agenten.index(zeile["ersteller"]):]


def _wartet_mensch(db, ziel):
    """S-733 (D-6): Steht das Ziel in wartet_mensch? Erst hier geladen: menschwarten lädt aussen."""
    import menschwarten
    return menschwarten.wartet(db, ziel)


def frist_pruefen(db, vorgang, m, jetzt=None):
    """T-11: Bleibt der Entwurf länger aus als die Frist der laufenden Stufe, geht die Eskalation an die nächste, je Stufe einmal. Liefert den Empfänger, sonst ''.
    S-733 (D-6): Steht das Ziel des Vorgangs in wartet_mensch, geht nichts weiter."""
    zeile = _vorgang(db, vorgang)
    if zeile["stand"] != "offen":
        return ""
    if zeile["ziel"] and _wartet_mensch(db, zeile["ziel"]):
        return ""  # S-733 (D-6): kein Weiterstufen an T-PO, E-PO oder Stab, solange das Ziel auf den Gründer wartet (`takt._mensch_erinnern`)
    kette = _stufen(db, zeile, m)
    stand, seit, laufend = zeile["stufe"], zeile["seit"], eskalation.offen(db, vorgang)
    weiter = [n for n, stufe in enumerate(kette) if laufend and laufend["nachricht"] and stufe[3] == laufend["stufe"] and n > stand]
    if weiter:  # nie zurück: Die Staffel steht schon höher
        stand, seit = weiter[0], laufend["seit"]
    if stand >= len(kette) or fristuhr.verstrichen_min(db, seit, jetzt, vorgang) < kette[stand][1]:
        return ""
    naechste, _, code, nummer = kette[stand + 1] if stand + 1 < len(kette) else ("gruender", 0, kette[-1][2], 0)
    nachricht = bus.plattform_senden(db, ABSENDER, naechste, code, vorgang, f"P1 {vorgang}: Ein gültiger Zielentwurf von {zeile['ersteller']} bleibt aus.", stufe=nummer)
    db.execute("UPDATE ziel_vorgaenge SET stufe = ?, seit = ? WHERE id = ?", (stand + 1, (jetzt or kern.jetzt()).isoformat(), vorgang))
    kern.nachweis("zielphase.frist_pruefen", {"id": vorgang, "stufe": stand + 1, "an": naechste, "nachricht": nachricht}, db=db)
    return naechste


def _in_arbeit(db, zeile):
    """Der Vorgang hat sein Ziel, es ist Entwurf, und kein Antrag liegt beim Gründer: Nur dann gibt es Prüflauf, Runde und neuen Auftrag."""
    import backlog
    return bool(zeile["ziel"] and zeile["stand"] in ("entwurf", "antrag") and zielpruefung.ziel_status(db, zeile["ziel"]) == "entwurf"
                and backlog._zielfreigabe_offen(db, zeile["ziel"]) is None)


def pruefen_und_vorlegen(db, vorgang, m):
    """P1.4 bis P1.6, Schritt des Takts: Nach der Fertigmeldung, und nur dann, führt die Plattform einen Prüflauf und legt die Runde vor, beides oder keines. Je
    Fertigmeldung höchstens eine Runde: Der Auftrag ist danach verbraucht, auch wenn die laufende Runde noch gilt. Liefert die Nummer der Runde, sonst 0."""
    zielpruefung._plattformlauf()
    zeile = _vorgang(db, vorgang)
    if not _in_arbeit(db, zeile):
        return 0
    if zielrunden.erschoepft(db, zeile["ziel"]):  # S-548: im Takt eine Eskalation an den Gründer, einmal
        raise kern.Verweigert("zielrunden_erschoepft", ziel=zeile["ziel"], ersatz="Termin mit dem Gründer statt einer weiteren Runde.")
    ziel, runde = zeile["ziel"], zielrunden.letzte(db, zeile["ziel"])
    if not _fertig(db, zeile):
        return 0
    if _laufend(db, runde) and not zielrunden.veraltet(db, ziel):  # die vorgelegte oder passende Runde gilt noch: es gibt nichts Neues zu prüfen
        _auftrag_schliessen(db, zeile)
        return 0
    nummer = _neue_runde(db, zeile, m)
    _auftrag_schliessen(db, zeile)
    return nummer


def antrag_runde(db, ziel):
    """Die letzte Runde des Ziels, zu der die Plattform einen Antrag gestellt hat, auch in einem beendeten Vorgang; sonst 0. Die Runden liegen am Ziel."""
    return db.execute("SELECT COALESCE(MAX(antrag_runde), 0) FROM ziel_vorgaenge WHERE ziel = ?", (ziel,)).fetchone()[0]


def _laufend(db, runde):
    """Die letzte Runde ist offen oder passend, und die Plattform hat zu ihr noch nichts beantragt."""
    return runde is not None and not runde["freigabe"] and runde["urteil"] in ("", "passend") and runde["nummer"] > antrag_runde(db, runde["ziel"])


def _neue_runde(db, zeile, m):
    """Prüflauf und Runde in einer Transaktion, dazu die Meldung an den Gründer."""
    ziel, vorgang = zeile["ziel"], zeile["id"]
    zielpruefung.pruefen_lassen(db, ziel, zielpruefung.stub, zielpruefung.PRUEFER, zielpruefung.pruefer_waehlen(db, ziel, m))
    vorlage = zielrunden.vorlegen(db, ziel)
    bus.plattform_senden(db, ABSENDER, "gruender", bus.meldung_code("gruender"), vorgang,
                         f"P1 {vorgang}: Runde {vorlage['runde']} zu {ziel} liegt vor (Nummer {vorlage['nummer']}). Lesen: ./firma ziel runde {ziel}")
    return vorlage["nummer"]


def runde_ersetzen(db, vorgang, m):
    """Schritt des Takts: Am Ziel hat sich nichts geändert, die laufende Runde trägt aber keinen Antrag mehr, weil der Prüfer nicht mehr zulässig ist oder der
    Referenzwert `k10_hash` der passenden Antwort fehlt oder nicht mehr zur Tabelle passt. Der Ersteller hat daran nichts zu tun: Die Plattform legt dem Gründer
    dieselbe Fassung neu vor. Den Wert setzt weiter nur er. Ohne gültige Tabelle wartet die Runde. Liefert die Nummer der neuen Runde, sonst 0."""
    zielpruefung._plattformlauf()
    zeile = _vorgang(db, vorgang)
    runde = zielrunden.letzte(db, zeile["ziel"]) if _in_arbeit(db, zeile) else None
    if not _laufend(db, runde) or zielrunden.ziel_geaendert(db, runde):
        return 0
    if not zielrunden.veraltet(db, zeile["ziel"]):
        try:
            if runde["urteil"] != "passend" or k10.vergleich(json.loads(runde["antwort"]))["gleich"]:
                return 0
        except kern.Verweigert:
            return 0  # keine gültige Tabelle: die Weigerung meldet der Antrag
    return _neue_runde(db, zeile, m)


def _auftrag_schliessen(db, zeile):
    """Der laufende Auftrag der Plattform ist verbraucht oder überholt: Er weckt niemanden mehr, und seine spätere Erledigung zählt nicht. Aufträge des Gründers
    bleiben, wie sie sind; eine Änderung am Ziel daraus führt über `nachauftrag` zur nächsten Runde."""
    db.execute("UPDATE nachrichten SET status = 'erledigt', erledigt_code = ?, erledigt_ts = ? WHERE id = ? AND status = 'offen'",
               (bus.MITWISSEN, kern.jetzt_iso(), zeile["auftrag"]))
    db.execute("UPDATE ziel_vorgaenge SET auftrag = '' WHERE id = ?", (zeile["id"],))


def _ohne_fertigmeldung(db, zeile):
    """Der laufende Auftrag und jeder des Gründers dazu ist geschlossen, mindestens einer davon nicht mit einer abgewiesenen Fertigmeldung abgegolten, und keine
    Fertigmeldung zählt: Erledigen lässt sich keiner noch einmal."""
    alle = _auftraege(db, zeile)
    return (bool(alle) and all(n["status"] == "erledigt" for n in alle) and not _fertig(db, zeile)
            and any(_marke(db, n["id"]) != VERBRAUCHT for n in alle))


def _auftraege_des_gruenders(db, zeile):
    """Aufträge des Gründers zum laufenden Auftrag (`./firma auftrag_an <Ersteller> --vorgang <Nachricht>`), in der Reihenfolge ihres Entstehens."""
    return db.execute("SELECT id, an, status, erledigt_code FROM nachrichten WHERE von = 'mensch:gruender' AND an = ? AND code = ? AND vorgang = ? ORDER BY rowid",
                      (zeile["ersteller"], bus.AUFTRAG, zeile["auftrag"])).fetchall()


def rueckgabe(db, vorgang, grund, daten=None):
    """P1.3 nach P1.2: Der Ersteller bekommt einen neuen Auftrag mit der Weigerung, nur Code und Angaben, nie den Text. Je Runde höchstens so oft, wie es Runden
    gibt (`zielrunden.json`); danach `zielauftrag_erschoepft`, und der Gründer beauftragt ihn selbst."""
    zielpruefung._plattformlauf()
    zeile = _vorgang(db, vorgang)
    runde = zielrunden.letzte(db, zeile["ziel"]) if zeile["ziel"] else None
    nummer = runde["nummer"] if runde is not None else 0
    bisher = sum(1 for e in kern.nachweise_lesen() if e.get("art") == "zielphase.rueckgabe" and e.get("ergebnis") == "DECIDED"
                 and (e["daten"]["id"], e["daten"]["nummer"]) == (vorgang, nummer))
    if bisher >= zielrunden.regeln()["letzte_runde"]:
        raise kern.Verweigert(ERSCHOEPFT, vorgang=vorgang)
    weigerung = {"grund": grund, **(daten or {})}
    alt = db.execute("SELECT inhalt FROM nachrichten WHERE id = ?", (zeile["auftrag"],)).fetchone()  # er ist geschlossen und weckt nicht mehr; sein Text gilt weiter
    text = (alt["inhalt"] or "") if alt is not None else ""
    vorher = WEITER + (text.partition(WEITER)[2] or text) if text else ""  # unverändert, auch über mehrere Rückgaben
    if zielfilter.befunde(weigerung):  # den Auftrag liest ein Modell
        weigerung = {"grund": grund}
    nachricht = bus.plattform_senden(db, ABSENDER, zeile["ersteller"], bus.AUFTRAG, vorgang,
                                     f"P1 {vorgang}: Die Plattform nimmt den Zielentwurf noch nicht an: {json.dumps(weigerung, ensure_ascii=False, sort_keys=True)}. "
                                     f"Behebe das; das Ziel nennt {vorgang}. {FERTIG_TEXT}{vorher}")
    db.execute("UPDATE ziel_vorgaenge SET auftrag = ? WHERE id = ?", (nachricht, vorgang))
    kern.nachweis("zielphase.rueckgabe", {"id": vorgang, "ziel": zeile["ziel"], "nummer": nummer, "grund": grund, "nachricht": nachricht}, db=db)
    return nachricht


def nachauftrag(db, vorgang):
    """P1.7 und P1.10 nach P1.2, Schritt des Takts: Hat der Ersteller keinen Auftrag mehr und braucht das Ziel eine neue Runde, bekommt er einen neuen: nach einer
    zurückgegebenen Runde ohne Rücklauf (Schalter war aus), nach einer Ablehnung des Antrags (mit ihrem Grund und den Gründen der Teilfreigabe zu diesem Antrag),
    nach Impuls oder Rücknahme, wenn er das Ziel unter der laufenden Runde geändert hat, und wenn er den Auftrag ohne Fertigmeldung geschlossen hat."""
    zielpruefung._plattformlauf()
    zeile = _vorgang(db, vorgang)
    in_arbeit = _in_arbeit(db, zeile)
    if in_arbeit and zielrunden.erschoepft(db, zeile["ziel"]):
        return ""
    if zeile["auftrag"]:
        return rueckgabe(db, vorgang, OHNE_FERTIG) if (in_arbeit or zeile["stand"] == "offen") and _ohne_fertigmeldung(db, zeile) else ""
    runde = zielrunden.letzte(db, zeile["ziel"]) if in_arbeit else None
    if runde is None:
        return ""
    if runde["urteil"] == "zurueck" and not runde["freigabe"]:
        return ruecklauf(db, zeile["ziel"])
    grund, teile = "", {}
    if _laufend(db, runde):
        if not zielrunden.ziel_geaendert(db, runde):
            return ""
        anlass = f"ist nach Runde {runde['runde']} geändert. Melde fertig, wenn die Änderung vollständig ist; dann folgt der nächste Prüflauf."
    elif runde["freigabe"] or runde["urteil"] == "passend":
        grund, teile = _ablehnung(db, runde["freigabe"] or zeile["antrag"])
        anlass = (f"ist wieder offen und braucht eine neue Runde. Grund: {json.dumps(grund, ensure_ascii=False)}. Zurückgegebene Teile: "
                  f"{json.dumps(teile, ensure_ascii=False, sort_keys=True)}.")
    else:
        return ""
    nachricht = bus.plattform_senden(db, ABSENDER, zeile["ersteller"], bus.AUFTRAG, vorgang, f"P1 {vorgang}: {zeile['ziel']} {anlass} {FERTIG_TEXT}")
    db.execute("UPDATE ziel_vorgaenge SET auftrag = ? WHERE id = ?", (nachricht, vorgang))
    kern.nachweis("zielphase.nachauftrag", {"id": vorgang, "ziel": zeile["ziel"], "nummer": runde["nummer"], "nachricht": nachricht, "teile": sorted(teile)}, db=db)
    return nachricht


def _ablehnung(db, freigabe):
    """(Grund der Ablehnung, {Teil: Grund} der Teilfreigabe zu genau diesem Antrag). Ein Text mit Sicherheitsbefund fehlt: Den Auftrag liest ein Modell."""
    zeile = db.execute("SELECT status, grund FROM freigaben WHERE id = ?", (freigabe,)).fetchone()
    grund = (zeile["grund"] or "") if zeile is not None and zeile["status"] == "abgelehnt" else ""
    teile = teilfreigabe.gruende(db, freigabe)
    if zielfilter.befunde(grund):
        grund = ENTFALLEN
    if zielfilter.befunde(teile):
        teile = dict.fromkeys(teile, ENTFALLEN)
    return grund, teile


def fuehrt_antrag(db, freigabe):
    """Nach einer Ablehnung weckt den Ersteller der neue Auftrag der Plattform (`nachauftrag`), nicht auch noch der Bescheid. Schalter aus oder unlesbar: nein."""
    try:
        an = aktiv()
    except kern.Verweigert:
        return False
    return an and db.execute("SELECT 1 FROM ziel_vorgaenge WHERE antrag = ?", (freigabe,)).fetchone() is not None


def antrag_stellen(db, vorgang):
    """P1.8: der Zielantrag der Plattform zur passenden letzten Runde. Liefert die Kennung der Freigabe, '' solange nichts zu beantragen ist."""
    import backlog
    import freigabe
    zielpruefung._plattformlauf()
    zeile = _vorgang(db, vorgang)
    runde = zielrunden.letzte(db, zeile["ziel"]) if zeile["ziel"] and zeile["stand"] != "beendet" else None
    if (runde is None or runde["urteil"] != "passend" or runde["freigabe"] or runde["nummer"] <= antrag_runde(db, zeile["ziel"])
            or zielpruefung.ziel_status(db, zeile["ziel"]) != "entwurf" or backlog._zielfreigabe_offen(db, zeile["ziel"]) is not None):
        return ""
    backlog.ziel_pruefen_fuer_freigabe(db, zeile["ziel"])
    zielfilter.tor(db, zeile["ziel"])
    if zielrunden.veraltet(db, zeile["ziel"]):
        return ""  # geändert oder ohne zulässigen Prüfer: erst die nächste Runde (`nachauftrag`, `runde_ersetzen`)
    referenz = {feld: wert for feld, wert in json.loads(runde["antwort"]).items() if feld == "k10_hash"}
    block = zielrunden.k2_block_rechnen(db, zeile["ziel"])  # S-557: gerechnet, nie übernommen; ohne Block fehlt das Feld
    gegenstand = zielrunden.antrag_ergaenzen(db, {"eintrag": zeile["ziel"], "k2_hash": _k2_hash(), **({zielrunden.K2_BLOCK_FELD: block} if block else {}), **referenz})
    _k2_regel(db, zeile["ziel"], gegenstand)
    k10_gerechnet = k10.pruefen(gegenstand)  # S-558: Weglassen umgeht den Vergleich nicht
    ziel = zielpruefung.ziel_stand(db, zeile["ziel"])
    kennung = freigabe.antrag_einfuegen(db, "ziel", gegenstand, ziel["was"], ziel["wozu"], f"Ohne das Ziel: {ziel['konsequenz']}",
                                        "Ablehnen, solange keine Planung mit dem Ziel läuft", f"{vorgang}, Prüflauf {runde['prueflauf']}, Runde {runde['nummer']}",
                                        zeile["ersteller"])
    db.execute("UPDATE ziel_vorgaenge SET stand = 'antrag', antrag = ?, antrag_runde = ? WHERE id = ?", (kennung, runde["nummer"], vorgang))
    _auftrag_schliessen(db, zeile)
    kern.nachweis("zielphase.antrag_stellen", {"id": vorgang, "freigabe": kennung, "ziel": zeile["ziel"], "gegenstand": gegenstand, "k10_gerechnet": k10_gerechnet},
                  db=db)
    return kennung


def _k2_hash():
    """P1.8: der sha256 der k2-Datei, von der Plattform gerechnet. Ohne lesbare Datei kein Antrag."""
    try:
        return k2.hash_rechnen()
    except (OSError, ValueError):
        raise kern.Verweigert("k2_hash_nicht_pruefbar") from None


def _weigerung_merken(vorgang, gruende, alle):
    """Meldet die Weigerungen eines Durchgangs, je Vorgang einmal, bis sie sich ändern: REFUSED in der Kette und eine Nachricht an Gruender. Nur Codes, nie der Text.
    Was `_erschoepft_melden` je geschlossenem Auftrag meldet, steht nur in `alle`: Bleibt sonst nichts, wird der Stand still gemerkt."""
    with kern.transaktion() as db:
        gemerkt = _vorgang(db, vorgang)["weigerung"]
        if alle and not gruende:
            db.execute("UPDATE ziel_vorgaenge SET weigerung = ? WHERE id = ?", (_stand(alle), vorgang))
        elif gemerkt != _stand(gruende):
            _weigerung_schreiben(db, vorgang, gruende)


def _stand(gruende):
    return ", ".join(f"{schritt}:{grund}" for schritt, grund in gruende)


def _weigerung_schreiben(db, vorgang, gruende, **mehr):
    stand = _stand(gruende)
    db.execute("UPDATE ziel_vorgaenge SET weigerung = ? WHERE id = ?", (stand, vorgang))
    if not stand:
        return
    zeile = _vorgang(db, vorgang)
    weiter = (f" Den Ersteller beauftragst du mit ./firma auftrag_an {zeile['ersteller']} --datei <Datei> --vorgang {zeile['auftrag']}; es zählt seine "
              f"Erledigung mit {FERTIG}." if any(grund == ERSCHOEPFT for _, grund in gruende) else "")
    if any(grund == "zielrunden_erschoepft" for _, grund in gruende):
        weiter += (f" Nach der letzten Runde gibt es zu diesem Ziel keine weitere, auch nicht mit einem neuen Vorgang. Ausweg nach dem Termin: "
                   f"./firma verwerfen {zeile['ziel']} --grund <Grund>, dann ein neues Ziel mit neuem Vorgang.")
    eskaliert = any(grund in ESKALIERT for _, grund in gruende)
    code = "escalation.raise" if eskaliert else bus.meldung_code("gruender")
    if eskaliert:  # S-574 (D-2): in die eine Eskalation am Vorgang, neben der Staffel. Gruender bekommt jeden Fall, wie aus `eskalation.melden`
        eskalation.aufnehmen(db, vorgang, eskalation.P1_WEIGERUNG, "gruender")
    nachricht = bus.plattform_senden(db, ABSENDER, "gruender", code, vorgang, f"P1 {vorgang} geht nicht weiter: {stand}.{weiter}", stufe=None)
    kern.nachweis("zielphase.fuehren", {"id": vorgang, "weigerung": stand, "nachricht": nachricht, **mehr}, "REFUSED", db=db)


def _vorgang_zurueckgeben(vorgang, schritt, e, geprueft):
    """Die Weigerung der festen Prüfung geht an den Ersteller zurück. Ist die Zahl erschöpft, verbraucht dieselbe Transaktion die geprüften Aufträge (`geprueft`)
    und meldet es dem Gründer. Liefert die weiteren Weigerungen."""
    try:
        with kern.transaktion() as db:
            try:
                rueckgabe(db, vorgang, e.grund, e.daten)
                return []
            except kern.Verweigert as f:
                if f.grund != ERSCHOEPFT:
                    raise
            weitere = [("rueckgabe", ERSCHOEPFT)]
            _erschoepft_melden(db, vorgang, [(schritt, e.grund), *weitere], geprueft, VERBRAUCHT)
            return weitere
    except kern.Verweigert as f:
        return [("rueckgabe", f.grund)]


def fuehren(m, jetzt=None):
    """Schritt des Takts: je Vorgang Ende des Ziels, Entwurf, Frist, Prüflauf mit Runde, Antrag, Ersatz der Runde und neuer Auftrag, jeder in eigener Transaktion. Bei Schalter aus ohne jede Wirkung. Liefert [(Vorgang, Weigerung)]."""
    if not aktiv():
        return []
    with kern.lesen() as db:
        vorgaenge = [z["id"] for z in db.execute("SELECT id FROM ziel_vorgaenge WHERE stand != 'beendet' ORDER BY rowid")]
    verweigert = []
    for vorgang in vorgaenge:
        gruende, rest, geprueft = [], [], []  # `rest`: ohne die, die `_erschoepft_melden` meldet
        schritte = (("ende", lambda db: ende_nachholen(db, vorgang)), ("entwurf", lambda db: entwurf_erkennen(db, vorgang)),
                    ("frist", lambda db: frist_pruefen(db, vorgang, m, jetzt)),
                    ("pruefung", lambda db: pruefen_und_vorlegen(db, vorgang, m)), ("antrag", lambda db: antrag_stellen(db, vorgang)),
                    ("ersatz", lambda db: runde_ersetzen(db, vorgang, m)),
                    ("auftrag", lambda db: nachauftrag(db, vorgang)))
        for name, schritt in schritte:
            if name in ("antrag", "ersatz") and any(schritt_davor == "pruefung" for schritt_davor, _ in gruende):
                continue  # Ohne gültigen Prüflauf gibt es nichts zu beantragen; dieselbe Weigerung steht schon da
            try:
                with kern.transaktion() as db:
                    if name in ("entwurf", "pruefung"):  # was dieser Prüfung vorliegt
                        geprueft = [n["id"] for n in _geschlossene(db, _vorgang(db, vorgang))]
                    schritt(db)
            except kern.Verweigert as e:
                eigene = [(name, e.grund)]
                if name in ("entwurf", "pruefung") and e.grund in RUECKGABE:
                    eigene += _vorgang_zurueckgeben(vorgang, name, e, geprueft)
                elif e.grund == ERSCHOEPFT:
                    with kern.transaktion() as db:
                        zeile = _vorgang(db, vorgang)
                        if _ohne_fertigmeldung(db, zeile):  # sonst ist seither einer offen oder fertig gemeldet
                            _erschoepft_melden(db, vorgang, eigene, [n["id"] for n in _geschlossene(db, zeile)], GEMELDET)
                gruende += eigene
                if not any(grund == ERSCHOEPFT for _, grund in eigene):
                    rest += eigene
        _weigerung_merken(vorgang, rest, gruende)
        verweigert += [(vorgang, grund) for _, grund in gruende]
    return verweigert


# --- Tore an einem Ziel, mit Vorgang unabhängig vom Schalter ------------------

def anfrage_pruefen(db, ziel):
    """Einen Zielantrag zu einem Ziel mit Vorgang stellt nur die Plattform (`antrag_stellen`). Ist der Schalter an, braucht das Ziel eines Agenten einen Vorgang."""
    zeile = zu_ziel(db, ziel)
    if zeile is not None:
        raise kern.Verweigert("p1_fuehrt_plattform", vorgang=zeile["id"])
    if not aktiv():
        return
    eintrag = db.execute("SELECT ersteller FROM eintraege WHERE id = ?", (ziel,)).fetchone()
    if eintrag is None or not eintrag["ersteller"].startswith("mensch:"):
        raise kern.Verweigert("p1_ohne_vorgang", ziel=ziel, ersatz="Einen Zielvorgang eröffnen und den Entwurf dazu melden.")


def _nie_der_stab():
    """S-549: In P1 vertritt der Stab nie. Durch kommt nur, wer im eigenen Terminal oder unter der Vollmacht des Architekten handelt."""
    k = kern.kontext()
    if kern.ist_stab(k["agent"]) or kern.weg_aus_kontext(k) not in WEGE_P1:
        raise kern.Verweigert("nur_gruender_terminal")


def erteilung_pruefen(db, ziel, freigabe):
    """Zu einem Ziel mit Vorgang wirkt nur der letzte Antrag der Plattform, nie durch den Stab (S-549) und nie ohne den `k2_hash` der wirksamen Datei (S-557)."""
    zeile = zu_ziel(db, ziel)
    if zeile is None:
        return
    if zeile["antrag"] != freigabe:
        raise kern.Verweigert("p1_fremder_antrag", vorgang=zeile["id"])
    _nie_der_stab()
    antrag = db.execute("SELECT gegenstand FROM freigaben WHERE id = ?", (freigabe,)).fetchone()
    gegenstand = json.loads(antrag["gegenstand"]) if antrag is not None else {}
    _k2_regel(db, ziel, gegenstand)
    k10.pruefen(gegenstand)  # S-558
    _k10_unveraendert(freigabe)


def _k10_unveraendert(freigabe):
    """S-559: Vor der Wirkung rechnet die Plattform den Wert der Fähigkeiten-Tabelle neu und vergleicht ihn mit dem aus dem Nachweis ihres Antrags. Ohne diesen
    Wert keine Wirkung (`k10_gerechnet_fehlt`). Der Referenzwert des Gründers ist das nicht."""
    beim_antrag = next((z["daten"].get("k10_gerechnet") for z in reversed(kern.nachweise_lesen())
                        if z.get("art") == "zielphase.antrag_stellen" and z.get("ergebnis") == "DECIDED" and z["daten"].get("freigabe") == freigabe), None)
    if not beim_antrag:
        raise kern.Verweigert("k10_gerechnet_fehlt", freigabe=freigabe, ersatz="Ablehnen; nach einer neuen passenden Runde stellt die Plattform den Antrag neu.")
    gerechnet = k10.hash_rechnen()
    if gerechnet != beim_antrag:
        raise kern.Verweigert("k10_hash_abweichend", gerechnet=gerechnet, beim_antrag=beim_antrag)


def nach_freigabe(db, ziel):
    """Wirkung der Zielfreigabe: P1 ist abgeschlossen, die Plattform meldet es Gruender. Danach darf die Planung starten."""
    zeile = zu_ziel(db, ziel)
    if zeile is None:
        return
    db.execute("UPDATE ziel_vorgaenge SET stand = 'freigegeben' WHERE id = ?", (zeile["id"],))
    _auftrag_schliessen(db, zeile)  # ein Auftrag aus der Zeit vor der Freigabe zählt nach einem Impuls nicht
    nachricht = bus.plattform_senden(db, ABSENDER, "gruender", bus.meldung_code("gruender"), zeile["id"], f"P1 abgeschlossen: {ziel} ist freigegeben. Die Planung kann starten.")
    kern.nachweis("zielphase.nach_freigabe", {"id": zeile["id"], "ziel": ziel, "freigabe": zeile["antrag"], "nachricht": nachricht}, db=db)


def _geendet_mit_abnahme(db, ziel, freigabe):
    """S-554: der Vorgang, den `nach_ende` beendet hat, sonst None. Sein Antrag ist die eben zurückgenommene Freigabe oder noch erteilt; nach `beenden` ist er
    leer oder abgelehnt, denn `beenden` verlangt ein Ziel im Entwurf."""
    return db.execute("SELECT v.* FROM ziel_vorgaenge v JOIN freigaben f ON f.id = v.antrag WHERE v.ziel = ? AND v.stand = 'beendet' AND (f.id = ? OR f.status = 'erteilt') "
                      "ORDER BY v.rowid DESC LIMIT 1", (ziel, freigabe)).fetchone()


def wieder_offen(db, ziel, freigabe=""):
    """S-552, S-553 (k2-Zeilen 2.2 und 3.3; Rücknahme und Impuls der Art ziele): Ein freigegebenes Ziel mit Vorgang ist wieder Entwurf: P1 ist wieder offen, die alte Freigabe trägt keinen Start mehr. Weiter geht es
    mit neuem Prüflauf, neuer Runde und neuem Antrag der Plattform. `freigabe` ist die zurückgenommene; mit ihr lebt auch der Vorgang eines abgenommenen Ziels wieder auf
    (S-554), sonst ginge das Ziel an den Toren vorbei. Ohne Vorgang oder bei anderem Stand ohne Wirkung."""
    zeile = zu_ziel(db, ziel) or _geendet_mit_abnahme(db, ziel, freigabe)
    if zeile is None or zeile["stand"] not in ("freigegeben", "beendet") or zielpruefung.ziel_status(db, ziel) != "entwurf":
        return
    db.execute("UPDATE ziel_vorgaenge SET stand = 'entwurf', antrag = '' WHERE id = ?", (zeile["id"],))
    kern.nachweis("zielphase.wieder_offen", {"id": zeile["id"], "ziel": ziel, "freigabe": zeile["antrag"]}, db=db)


def nach_entfernen(db, ziel, planung):
    """S-555 (KA-Planung): Das Ziel ist aus der Planung genommen und weiter freigegeben: P1 bleibt abgeschlossen, die Plattform meldet Gruender, dass die Planung wieder
    starten kann. Ohne Vorgang oder bei einem Ziel, das nicht mehr bereit ist, ohne Wirkung."""
    zeile = zu_ziel(db, ziel)
    if zeile is None or zeile["stand"] != "freigegeben" or zielpruefung.ziel_status(db, ziel) != "bereit":
        return
    nachricht = bus.plattform_senden(db, ABSENDER, "gruender", bus.meldung_code("gruender"), zeile["id"], f"{ziel} ist aus {planung} genommen und bleibt freigegeben. Die Planung kann wieder starten.")
    kern.nachweis("zielphase.nach_entfernen", {"id": zeile["id"], "ziel": ziel, "planung": planung, "nachricht": nachricht}, db=db)


def _p1_offen(db, ziele):
    """Die Ziele mit Vorgang, deren P1 nicht abgeschlossen ist: Vorgang nicht `freigegeben` oder sein Antrag nicht erteilt. Ziele ohne Vorgang zählen nicht."""
    offen = []
    for ziel in ziele:
        zeile = zu_ziel(db, ziel)
        if zeile is None:
            continue
        erteilt = db.execute("SELECT 1 FROM freigaben WHERE id = ? AND status = 'erteilt'", (zeile["antrag"],)).fetchone() is not None
        if zeile["stand"] != "freigegeben" or not erteilt:
            offen.append(ziel)
    return offen


PLANUNG_ERSATZ = ("P1 dieser Ziele ist wieder offen (Impuls der Art ziele oder Rücknahme einer Zielfreigabe). Erst nach der neuen Zielfreigabe des Antrags der "
                  "Plattform geht dieser Schritt der Planung; ein Go vorab zurücknehmen geht immer.")


def planung_pruefen(db, ziele, schritt):
    """S-555 (KA-Planung, P1.12-Teil): Go vorab setzen und Zurückstellen nach dem Start gehen nur, solange P1 jedes Ziels der Planung mit Vorgang abgeschlossen
    ist, wie beim Start (`start_pruefen`). Sonst `p1_offen` {ziele, schritt, ersatz}. Unabhängig vom Schalter wie die übrigen Tore an einem Ziel mit Vorgang;
    Ziele ohne Vorgang wie bisher. Wer den Schritt tun darf, regeln die Verben selbst (nur Gruender im eigenen Terminal), hier wird nichts weiter."""
    offen = _p1_offen(db, ziele)
    if offen:
        raise kern.Verweigert("p1_offen", ziele=offen, schritt=schritt, ersatz=PLANUNG_ERSATZ)


def start_pruefen(db, ziele):
    """P1.12: Jedes Ziel mit Vorgang braucht die erteilte Freigabe der Plattform, sonst startet keine Planung. Der Status allein reicht nicht."""
    offen = _p1_offen(db, ziele)
    if offen:
        raise kern.Verweigert("p1_offen", ziele=offen)
    if any(zu_ziel(db, ziel) is not None for ziel in ziele):
        _nie_der_stab()
