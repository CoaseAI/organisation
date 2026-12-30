"""S-403 (G-59; Z-38 A-k20): Is-alive, Zustandserkennung je Story. Die Plattform erhebt drei Signale selbst, kein Agent meldet sie:

- lebt: Ein Lauf der Story hat einen lebenden Prozess (`prozess.json` des Launchers, PID mit Startzeit). RS-17 ergänzt einen Fall, ohne das umzudeuten:
  Ein Prüf- oder Messlauf des Takts nimmt keine Story-Sperre und hat keinen Lauf des Launchers. Trägt er eine Marke unter `laufzeit/takt_arbeit/` (art
  prueflauf mit der Story als Gegenstand, art messlauf mit einem Messlauf der Story) und lebt ihr Prozess (`einspielen.arbeit_lesen`), lebt die Story auch.
- bewegt: Die letzte Bewegung ist höchstens `stillstand_min` alt (Start und Werkzeugaufrufe der lebenden Läufe, Eintrag, Bericht, Nachricht eines Agenten
  zur Story, Messlauf). RS-17: Eine lebende Marke wie oben ist Bewegung zum Zeitpunkt der Prüfung, nur solange sie lebt; die Story läuft dann. Ohne lebende
  Marke gilt alles wie vorher, auch die Frist eines offenen Messlaufs. Eine tote Marke zählt nicht und bleibt liegen (aufräumen tut `laufende_arbeit`).
- erwartet: der nächste Akteur laut Übergangstabelle (`uebergaenge.json`) und, wenn gewartet wird, die Begründung als Daten.

Zustände: laeuft (lebt und bewegt), wartet (Begründung innerhalb ihrer Frist, ohne bewegten Prozess), haengt (lebt, bewegt sich nicht, keine gültige
Begründung), steht (lebt nicht, keine gültige Begründung). Schwellen, Akteure und Gründe stehen in `is_alive.json`, die Fristen für Außenschritt und Termin
in `uebergaenge_warten.json`. Das Modul liest nur, git ruft es nie in einer Transaktion (`hauptzweig_weiter`). Wecken und Neustart macht `is_alive_wecken` (S-404).

Nicht erfasst: Ausgabe und CPU-Zeit eines laufenden Messlaufs speichert die Plattform nicht; ein offener Messlauf ist darum eine Begründung mit Frist.

S-1720: Im Durchgang (`einmal_lesen`) liest Is-alive die laufenden Läufe und die auf Menschen wartenden Stories je einmal, vor seiner ersten
Schreibtransaktion. Bevor es handelt, liest es nach (`nachlesen`): Auf dem alten Stand allein wird nichts beendet.
"""
import contextlib
import contextvars
import json
import subprocess
from datetime import timedelta
from pathlib import Path

import aussen
import detail
import etappenlauf
import fristuhr
import integration
import kern
import konsequenzautomat
import launcher
import menschwarten
import mergequeue
import messlauf
import planung
import prueflauf
import rahmen
import uebergaenge
import uebergaenge_warten

DATEI = Path(__file__).with_name("is_alive.json")
ZUSTAENDE = ("laeuft", "wartet", "haengt", "steht")
# S-599, Nachbesserung Befund 2: Arten, bei denen der Stillstand eines lebenden Laufs ruht. Ohne `zielmittel`: Die Sperre der Zielmittel beendet keinen
# laufenden Prozess (anders als `./firma stop`), ein Lauf unter ihr kann arbeiten; hängt er, gilt er als `haengt`. Fristen ohne lebenden Lauf ruhen weiter.
STILLSTAND_RUHT = tuple(art for art in fristuhr.HALT if art != "zielmittel")


def laden():
    return json.loads(DATEI.read_text(encoding="utf-8"))


def _spaeteste(zeiten):
    gelesen = [kern.zeit_lesen(z) for z in zeiten if z]
    return max(gelesen) if gelesen else None


_STAND = contextvars.ContextVar("is_alive_stand", default=None)  # S-1720: {"laeufe", "mensch"} des Durchgangs, sonst None


@contextlib.contextmanager
def einmal_lesen(daten=None):
    """S-1720: Ein Durchgang liest `aktive_laeufe` und `menschen_warten` je einmal, außerhalb jeder Schreibtransaktion. Liefert, ob hier gelesen wurde: nein,
    wenn schon ein Stand gilt (verschachtelt) oder Is-alive keine Story zu prüfen hat."""
    if _STAND.get() is not None:
        yield False
        return
    geprueft = list((daten or laden())["erwartet"])
    with kern.lesen() as db:
        stories = db.execute(f"SELECT 1 FROM eintraege WHERE ebene = 'story' AND status IN ({', '.join('?' * len(geprueft))}) LIMIT 1", geprueft).fetchone()
        stand = {"laeufe": launcher.aktive_laeufe(), "mensch": mergequeue.menschen_warten(db)} if stories else None
    token = _STAND.set(stand)
    try:
        yield stand is not None
    finally:
        _STAND.reset(token)


@contextlib.contextmanager
def nachlesen():
    """S-1720: Innerhalb gilt kein gemerkter Stand, jede Abfrage liest frisch. Für die Stellen, an denen Is-alive handelt."""
    token = _STAND.set(None)
    try:
        yield
    finally:
        _STAND.reset(token)


def gemerkt():
    """S-1720: Gilt gerade ein gemerkter Stand? Ohne ihn ist jedes Urteil schon frisch gelesen."""
    return _STAND.get() is not None


def _aktive_laeufe():
    stand = _STAND.get()
    return launcher.aktive_laeufe() if stand is None else stand["laeufe"]


def _menschen_warten(db):
    stand = _STAND.get()
    return mergequeue.menschen_warten(db) if stand is None else stand["mensch"]


def lebende_laeufe(story):
    """Läufe der Story mit lebendem Kind oder Launcher, mit gleicher Startzeit und gleicher Boot-ID (U4a, über `_kind_lebt`/`_launcher_lebt`). Eine
    `prozess.json` ohne lebenden Prozess (verwaist) zählt nicht."""
    return [lauf for lauf in _aktive_laeufe() if lauf.get("story") == story and (
        (lauf.get("kind_pid") and launcher._kind_lebt(lauf)) or (lauf.get("launcher_pid") and launcher._launcher_lebt(lauf)))]


KLAERUNG = "isalive:klaerung:"  # S-1647: Marke in `takt_versuche`, zustand {"bis": Ende oder ""}; geschrieben von `is_alive_wecken`
HAUPTZWEIG = "hauptzweig_reserviert"  # S-1337: Wartegrund in is_alive.json, derselbe Code wie der Übersprung des Takts
MESSLAUF_GEGENSTAND = "messlauf:"  # RS-17: Gegenstand der Arbeit messlauf im Takt (`takt.faellige_arbeit`): messlauf:<ML-n>


def takt_arbeit(db, story, marken=None):
    """RS-17: [{art, gegenstand}] der lebenden Marken des Takts, die für die Story zählen: prueflauf mit der Story als Gegenstand, messlauf mit einem
    Messlauf dieser Story (`messlaeufe.story`). `marken` aus `einspielen.arbeit_lesen`, sonst hier gelesen. Liest nur, löscht nichts."""
    if marken is None:
        import einspielen  # erst hier: einspielen zieht beim Laden sicherung, zustimmung und deren Kette; so bleibt Is-alive frei von einem Importzyklus
        marken = einspielen.arbeit_lesen()
    zaehlt = []
    for marke in marken:
        art, gegenstand = marke.get("art"), marke.get("gegenstand") or ""
        if art == "prueflauf" and gegenstand == story:
            zaehlt.append({"art": art, "gegenstand": gegenstand})
        elif art == "messlauf" and gegenstand.startswith(MESSLAUF_GEGENSTAND):
            zeile = db.execute("SELECT story FROM messlaeufe WHERE id = ?", (gegenstand[len(MESSLAUF_GEGENSTAND):],)).fetchone()
            if zeile is not None and zeile["story"] == story:
                zaehlt.append({"art": art, "gegenstand": gegenstand})
    return zaehlt


def werkzeugaufrufe(jetzt):
    """{Lauf: Zeit des letzten Werkzeugaufrufs} aus dem Detailprotokoll von heute und gestern (UTC)."""
    letzte = {}
    for tag in (jetzt - timedelta(days=1), jetzt):
        datei = detail.tagesdatei(tag.date().isoformat())
        if not datei.exists():
            continue
        with datei.open(encoding="utf-8", errors="replace") as zeilen:
            for zeile in zeilen:
                try:
                    satz = json.loads(zeile)
                    run, zeit = satz["run"], kern.zeit_lesen(satz["ts"])
                except (ValueError, KeyError, TypeError, kern.Verweigert):
                    continue  # eine halb geschriebene oder fremde Zeile ist keine Bewegung
                if run and (run not in letzte or zeit > letzte[run]):
                    letzte[run] = zeit
    return letzte


def _letzte_bewegung(db, story, laeufe, aufrufe, m):
    kennung = story["id"]
    zeiten = [story["geaendert"]] + [lauf.get("start") for lauf in laeufe]
    zeiten += [z["ts"] for z in db.execute("SELECT ts FROM berichte WHERE eintrag = ?", (kennung,))]
    # Nur Agenten: Ein Weckruf der Plattform zur Story ist keine Bewegung, sonst hielte das Wecken eine stehende Story am Leben.
    zeiten += [z["erstellt"] for z in db.execute("SELECT von, erstellt FROM nachrichten WHERE vorgang = ?", (kennung,)) if z["von"] in m["agents"]]
    for z in db.execute("SELECT angefordert, begonnen, beendet FROM messlaeufe WHERE story = ?", (kennung,)):
        zeiten += [z["angefordert"], z["begonnen"], z["beendet"]]
    zeiten += [aufrufe[lauf["run"]].isoformat() for lauf in laeufe if lauf["run"] in aufrufe]
    return _spaeteste(zeiten)


def hauptzweig_weiter(nur=None):
    """{Story: steckt ein Hauptzweig nicht in ihrem Zweig?} für die berichteten Stories unter dem Merge-Stopp, bei denen es zählt (`_nach_bericht`). Ruft git, nie in
    einer Transaktion: Wer `pruefen` in einer Transaktion ruft, holt das Ergebnis vorher. Gibt git keine Antwort, fehlt nur diese Story (unbekannt)."""
    stufen = [s for s in mergequeue.STUFEN if s != "geprueft_aussen"]
    with kern.lesen() as db:
        if not etappenlauf.stopps(db):
            return {}
        stories = [z["id"] for z in db.execute(f"SELECT * FROM eintraege WHERE ebene = 'story' AND bericht_fertig = 1 AND status IN "
                                               f"({', '.join('?' * len(stufen))}) ORDER BY id", stufen).fetchall()
                   if nur in (None, z["id"]) and etappenlauf.gestoppt(db, z, integration.berichtet(db, z))]
    ergebnis = {}
    for kennung in stories:
        try:
            baeume = prueflauf.koepfe(kennung)
            if not any(b["grund"] == "git_fehlt" for b in baeume):
                ergebnis[kennung] = bool(integration.veraltet(baeume))
        except (kern.Verweigert, OSError, subprocess.SubprocessError):
            continue
    return ergebnis


def _wartekandidaten(db, story, lebt, bewegung, weiter):
    """[(Grund, worauf, seit, Frist-Schlüssel)] aus den Tabellen der Plattform, in der Reihenfolge, in der sie zählen. `seit` ist ein Zeitpunkt.
    `weiter`: aus `hauptzweig_weiter`."""
    kennung = story["id"]
    kandidaten = []
    if kennung in rahmen.zurueckgestellt(db):  # S-1318 (OPL-331): dieselbe Antwort wie der Takt, vor allen anderen Gründen und auch bei lebendem Lauf
        kandidaten.append(("zurueckgestellt", "", bewegung, None))
    # S-1647: An einer gesperrten Story rechtfertigt sonst nur die kurze Übergabe das Warten. Offener Termin, offene Adhoc-Aufgabe (Kante) und alles Weitere
    # ohne lebenden Lauf sind Stillstand; lebende Läufe zur Klärung zählt `pruefen` als Bewegung.
    if konsequenzautomat.sperrlage(db, story):
        return kandidaten + ([] if lebt else [("uebergabe", "", bewegung, None)])
    for z in db.execute("SELECT * FROM aussenschritte WHERE bezug = ? AND status IN ('anfrage', 'in_arbeit') ORDER BY rowid", (kennung,)).fetchall():
        if aussen.ruht(db, z):  # S-527: kein Wartegrund während der Nacharbeit
            continue
        kandidaten.append(("aussenschritt", z["id"], *_aussen_seit_frist(db, z)))
    for z in db.execute(f"SELECT id, angefordert FROM messlaeufe WHERE story = ? AND zustand IN ({', '.join('?' * len(messlauf.OFFEN))}) ORDER BY rowid",
                        (kennung, *messlauf.OFFEN)):
        kandidaten.append(("messlauf", z["id"], kern.zeit_lesen(z["angefordert"]), None))
    for z in db.execute("SELECT id, zeitpunkt FROM termine WHERE story = ? AND status = 'angefragt' ORDER BY rowid", (kennung,)):
        kandidaten.append(("termin", z["id"], kern.zeit_lesen(z["zeitpunkt"]), "angefragt"))
    if story["status"] in ("bereit", "zurueck"):
        darf, grund = planung.ziehbar(db, story)
        if not darf:
            offen = {"vorgaenger_offen": planung.vorgaenger_offen, "abhaengigkeit_offen": planung.feature_abhaengig_offen}.get(grund)
            if grund == "etappenlauf_offen":  # S-473: mit dem letzten Fortschritt des Laufs, nicht der Story; ein lebender Lauf der Story wartet nicht darauf
                kandidaten += [] if lebt else [(g, auf, seit or bewegung, None) for g, auf, seit in etappenlauf.wartelage_ziehen(db, story)]
            else:
                seit = planung.ziehsperre_seit(db, kennung, grund) if grund in planung.ZIEHEN_ERSATZ else None  # ab der Sperre, nicht ab der Story
                kandidaten.append((grund, ", ".join(offen(db, kennung)) if offen else "", max(seit, bewegung) if seit else bewegung, None))
    elif not lebt and (haelt := planung.kante_haelt(db, story)):  # S-505 (G-3); ein lebender Lauf bleibt unter Aufsicht
        kandidaten.append((haelt[0], ", ".join(haelt[1]), bewegung, None))
    if not lebt and story["bericht_fertig"] and story["status"] in mergequeue.STUFEN:
        kandidaten += _nach_bericht(db, story, bewegung, weiter)
        halter = hauptzweig_halter(db, story)  # S-1337: wer auf den Hauptzweig wartet, steht nicht still; ob der Halter trägt, urteilt `begruendung`
        if halter:
            kandidaten.append((HAUPTZWEIG, ", ".join(sorted({h["story"] for h in halter})), bewegung, None))
    if not lebt:
        # Eine gültige Sperre ohne Lauf eines Agenten: Die Plattform selbst arbeitet an der Story (etwa Prüflauf). Verwaiste Läufe zählen nicht.
        agentenlaeufe = {lauf.get("run") for lauf in _aktive_laeufe()}
        for z in db.execute("SELECT run FROM sperren WHERE gegenstand = ? AND ablauf > ? ORDER BY run", (kennung, kern.jetzt_iso())):
            if z["run"] not in agentenlaeufe:
                kandidaten.append(("plattformarbeit", z["run"], bewegung, None))
        # Zwischen zwei Akteuren läuft kein Prozess. Das ist nur kurz begründet.
        kandidaten.append(("uebergabe", "", bewegung, None))
    return kandidaten


def _nach_bericht(db, story, bewegung, weiter):
    """S-471, S-473: worauf der Takt nach dem fertigen Bericht wartet (dieselben Regeln wie `takt._nachmessung_rot`, `takt._nach_dem_bericht` und die Abnahme).
    Eine offene Nachmessung ist ein Messlauf der Story und steht schon da. Ist unbekannt, ob der Hauptzweig weiter ist, begründet der Merge-Stopp das Warten nur
    mit Frist ab der letzten Bewegung: Bleibt git ohne Antwort, fällt die Story auf."""
    lage, was = messlauf.nachmessung_stand(db, kern.modell(), story) or ("", None)
    produkte = integration.berichtet(db, story)
    if lage == "rot":
        halt = etappenlauf.klaert_rot(db, story, produkte)
    else:
        halt = etappenlauf.gestoppt(db, story, produkte)
        zaehlt = lage == "fehlt" or story["status"] == "geprueft_aussen" or weiter.get(story["id"])
        if halt and zaehlt is None:
            return [("etappenlauf_offen", ", ".join(sorted(set(halt.values()))), bewegung, None)]
        if halt and not zaehlt:
            halt = {}  # die Prüfung geht auch unter dem Merge-Stopp: Auf sie zu warten begründet er nicht
    kandidaten = [(grund, auf, seit or bewegung, None) for grund, auf, seit in etappenlauf.wartelage_zusammenfuehren(db, story, halt)]
    if lage == "fehlt" and not halt:
        kandidaten.append(("nachmessung", ", ".join(f"{f['produkt']}/{f['pruefung']}" for f in was), messlauf.nachmessung_wartet_seit(db, story, was), None))
    return kandidaten


def hauptzweig_halter(db, story, m=None):
    """OPL-202 (k5): Hält eine andere Story einen Hauptzweig, den diese berichtete Story braucht, steht sie still: `abnehmen` und das Einarbeiten verweigern
    `hauptzweig_reserviert` (`mergequeue.verlangen`). Liefert je Produkt den Halter {story, runde, produkt, bis} und, wenn der Halter auf einen Menschen
    wartet (`mergequeue.menschen_warten`), `aussenschritte`. [] ohne fertigen Bericht, außerhalb der Stufen der Queue oder ohne Halter. Nachbesserung N2:
    gelesen direkt aus `merge_reservierungen`, nie über `mergequeue.plan` (dort ruft `_release` über `_arbeitsbaeume` git), denn Is-alive ruft es in der
    Schreibtransaktion von `is_alive_wecken._bei_steht`. Liest nur, ohne git. S-1337: Als Wartegrund zählt das erst mit `_halter_traegt`. `m` bleibt für die
    Aufrufer, gebraucht wird es nicht."""
    if not story["bericht_fertig"] or story["status"] not in mergequeue.STUFEN:
        return []
    produkte = integration.berichtet(db, story)
    if not produkte:
        return []
    reserviert = {z["produkt"]: z for z in db.execute("SELECT produkt, story, runde, bis FROM merge_reservierungen WHERE story != ? ORDER BY produkt",
                                                       (story["id"],))}
    belegt = [reserviert[p] for p in sorted(produkte) if p in reserviert]
    if not belegt:
        return []
    mensch = _menschen_warten(db)
    return [{"story": z["story"], "runde": z["runde"], "produkt": z["produkt"], "bis": z["bis"],
             **({"aussenschritte": mensch[z["story"]]} if z["story"] in mensch else {})} for z in belegt]


def _halter_traegt(db, story, m, jetzt, daten, aufrufe, weiter, marken, gesehen):
    """S-1337 (ADR 145): Trägt jeder Halter des Hauptzweigs das Warten der Story? Nein, sobald einer selbst hängt oder steht, auf einen Menschen wartet, von
    Is-alive nicht geprüft wird, seine Reservierung abgelaufen ist (S-599: ohne die Ruhe) oder die Halter im Kreis aufeinander warten. Dann bleibt der Alarm
    an der wartenden Story, wie ohne diesen Grund. `gesehen`: die Stories, deren Warten gerade geprüft wird."""
    gesehen = gesehen | {story["id"]}
    halter = hauptzweig_halter(db, story)
    for h in halter:
        if h["story"] in gesehen or h.get("aussenschritte"):
            return False
        res = db.execute("SELECT ts, bis FROM merge_reservierungen WHERE produkt = ? AND story = ?", (h["produkt"], h["story"])).fetchone()
        if res is None:
            return False
        try:
            if kern.zeit_lesen(res["bis"]) + mergequeue._ruhe(db, res["ts"], jetzt, h["story"]) <= jetzt:
                return False
        except kern.Verweigert:
            return False
        zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (h["story"],)).fetchone()
        befund = zeile and pruefen(db, zeile, m, jetzt, daten, aufrufe, weiter, marken, gesehen)
        if not befund or befund["zustand"] in ("haengt", "steht"):
            return False
    return bool(halter)


def _aussen_seit_frist(db, zeile):
    """S-472, Nachbesserung Befund 4: (seit, Wartezustand oder Frist in Minuten) eines offenen Außenschritts. Standard ist der Zustand der Tabelle
    (`tabellen.aussenschritt`) ab Anlage bzw. Beginn. Hat der Takt den Schritt in anfrage dem Bediener schon gemeldet (Marke der Stufe sofort von
    `takt._aussen_frist` mit demselben Bediener), zählt Is-alive wie der Takt: die Frist je Bediener (`frist_je_bediener`) ab dieser Meldung. Sonst ließe
    Is-alive eine Story am Schritt des Gründers nach 700 min stehen und eskalieren, vor seiner Frist von 24 h. Ohne Meldung, nach einem Wechsel des Bedieners,
    ohne Datenzeile oder bei ungültiger Zeile bleibt der Standard, wie in `menschwarten`."""
    seit = _spaeteste([zeile["erstellt"], zeile["begonnen"]])
    if zeile["status"] != "anfrage":
        return seit, zeile["status"]
    bediener = aussen.bediener_wirksam(db, zeile)
    # Schlüssel und Inhalt wie `takt._aussen_neu_gemeldet` („<Zeit> <Bediener>“); takt importiert dieses Modul, darum hier gelesen, nicht importiert
    marke = db.execute("SELECT zustand FROM takt_versuche WHERE schluessel = ?", (f"aussen_erinnert:{zeile['id']}:sofort",)).fetchone()
    zeit, _, an = (marke["zustand"] if marke else "").partition(" ")
    if not zeit or an != bediener:
        return seit, zeile["status"]
    try:
        gemeldet = kern.zeit_lesen(zeit)
        frist = uebergaenge_warten.bediener_frist(menschwarten.schluessel(bediener))
    except (kern.Verweigert, uebergaenge_warten.UebergangVerweigert):  # die Weigerung der Zeile steht in der Kette (`takt._aussen_frist`)
        return seit, zeile["status"]
    return (seit, zeile["status"]) if frist is None else (gemeldet, frist[0])


def _frist(regel, wartezustand):
    """Frist in Minuten einer Begründung. `wartezustand` ist der Zustand in `uebergaenge_warten.json` oder, beim gemeldeten Außenschritt, schon die Frist
    je Bediener (`_aussen_seit_frist`)."""
    if "frist_aus" in regel and wartezustand is None:
        return None
    if "frist_aus" in regel and isinstance(wartezustand, int) and not isinstance(wartezustand, bool):
        return wartezustand
    if "frist_aus" in regel:
        return uebergaenge_warten.frist(regel["frist_aus"], wartezustand)[0]
    return regel["frist_min"]


def _nur_beim_architekten(db, abgelaufen, daten):
    """S-472 (A-k23 Teil 6): Der erste abgelaufene Außenschritt, der auf den Architekten wartet, wenn sonst kein Fakt überfällig ist (ein Schritt an einem Menschen,
    Termin, Messlauf), sonst None. Ein go-Schritt hält seine Story nicht (`aussen.wartend`) und zählt hier nicht."""
    erster = None
    for a in abgelaufen:
        if not daten["gruende"][a["grund"]].get("fakt"):
            continue
        z = db.execute("SELECT * FROM aussenschritte WHERE id = ?", (a["auf"],)).fetchone() if a["grund"] == "aussenschritt" else None
        if z is not None and kern.ist_architekt(aussen.bediener_wirksam(db, z)):
            erster = erster or a
        elif z is None or z["art"] != "go":
            return None
    return erster


def begruendung(db, story, lebt, bewegung, jetzt, daten, weiter, halter_traegt=None):
    """(gültige Begründung oder None, abgelaufene Begründungen). Gültig ist die erste, deren Grund in den Daten steht und deren Frist nicht abgelaufen ist.
    S-472: Wartet die Story ohne lebenden Lauf nur noch auf den Architekten, gilt das ohne Frist, auch nach Beginn; sonst eskalierte Is-alive sie an den Stab.
    Einen hängenden Lauf und einen überfälligen Schritt an einem Menschen deckt es nicht. Den liegen gelassenen Schritt zeigen die Erinnerung an den Architekten
    (24 h) und das Lagebild (`menschwarten.signale`).
    S-1337: `hauptzweig_reserviert` gilt nur, wenn `halter_traegt()` wahr ist; sonst, auch ohne Angabe, zählt er als abgelaufen."""
    abgelaufen = []
    for grund, worauf, seit, wartezustand in _wartekandidaten(db, story, lebt, bewegung, weiter):
        regel = daten["gruende"].get(grund)
        if regel is None:
            continue
        frist = _frist(regel, wartezustand)
        eintrag = {"grund": grund, "auf": worauf, "seit": seit.isoformat(timespec="seconds"), "frist_min": frist}
        if grund == HAUPTZWEIG and not (halter_traegt and halter_traegt()):  # S-1337: ohne tragenden Halter bleibt der Alarm
            abgelaufen.append(eintrag)
            continue
        if frist is None or jetzt - seit <= timedelta(minutes=frist + fristuhr.ruhe_min(db, seit, jetzt, story["id"])):  # S-599
            return eintrag, abgelaufen
        abgelaufen.append(eintrag)
    architekt = None if lebt else _nur_beim_architekten(db, abgelaufen, daten)
    if architekt:
        return architekt | {"frist_min": None}, [a for a in abgelaufen if a is not architekt]
    return None, abgelaufen


def klaerungslaeufe(db, story, m):
    """S-1647: die Kennungen der lebenden Läufe, die an der Sperre der Story arbeiten, erkannt an Läufen und Zeilen der Datenbank, nie an Freitext: ein Lauf
    an der Story, an einer ihrer Adhoc-Aufgaben, in einem Termin zur Story, oder ein von einer Nachricht ausgelöster Lauf ohne Story eines Agenten aus dem
    Tandem der Einheit, dem der Auftrag des Automaten (`konsequenz_schritte`) zur Story beim Start offen vorlag."""
    kennung = story["id"]
    adhocs = {z["id"] for z in db.execute("SELECT id FROM adhoc WHERE blockiert = ?", (kennung,))}
    einheit = m["units"].get(m["teams"].get(story["team"] or "", {}).get("unit") or story["einheit"] or "") or {}
    tandem = set((einheit.get("tandem") or {}).values())
    codes = sorted({s["code"] for s in konsequenzautomat.codes_pruefen()["schritte"].values() if s.get("an")})
    gefunden = []
    for lauf in _aktive_laeufe():
        if not ((lauf.get("kind_pid") and launcher._kind_lebt(lauf)) or (lauf.get("launcher_pid") and launcher._launcher_lebt(lauf))):
            continue
        gegenstand, an = lauf.get("gegenstand") or "", lauf.get("agent")
        if lauf.get("story") == kennung or lauf.get("story") in adhocs:
            gefunden.append(lauf["run"])
        elif gegenstand.startswith("sitzung:"):
            if db.execute("SELECT 1 FROM termine WHERE id = ? AND story = ?", (gegenstand.partition(":")[2], kennung)).fetchone():
                gefunden.append(lauf["run"])
        elif not lauf.get("story") and an in tandem and not str(lauf.get("ausloeser_code") or "takt.").startswith(("takt.", "hand.")):
            if db.execute(f"SELECT 1 FROM nachrichten WHERE vorgang = ? AND an = ? AND von = ? AND code IN ({', '.join('?' * len(codes))}) "
                          "AND erstellt <= ? AND (status = 'offen' OR erledigt_ts >= ?) "
                          "AND EXISTS (SELECT 1 FROM konsequenz_schritte WHERE story = ?)",
                          (kennung, an, konsequenzautomat.ABSENDER, *codes, lauf.get("start") or "", lauf.get("start") or "", kennung)).fetchone():
                gefunden.append(lauf["run"])
    return sorted(gefunden)


def _bewegung_gesperrt(db, story, bewegung, lage, klaerung, jetzt):
    """S-1647: Ab wann zählt der Stillstand einer gesperrten Story? Lebt ein Lauf zur Klärung, jetzt. Sonst ab der spätesten von: letzte Bewegung, Beginn der
    Sperre, Änderung an ihren Adhoc-Aufgaben, Ende des letzten gesehenen Klärungslaufs (Marke `KLAERUNG`, `is_alive_wecken`): Stirbt er, zählt die Zeit neu."""
    if klaerung:
        return jetzt
    zeiten = [bewegung, lage[1]]
    zeiten += [kern.zeit_lesen(z["geaendert"]) for z in db.execute(
        "SELECT e.geaendert FROM adhoc a JOIN eintraege e ON e.id = a.id WHERE a.blockiert = ?", (story["id"],))]
    marke = db.execute("SELECT zustand FROM takt_versuche WHERE schluessel = ?", (KLAERUNG + story["id"],)).fetchone()
    if marke:
        ende = json.loads(marke["zustand"]).get("bis")
        zeiten.append(kern.zeit_lesen(ende) if ende else jetzt)  # ohne Ende: Der Lauf lebte beim letzten Durchgang und ist erst jetzt weg
    return max(z for z in zeiten if z)


def erwartet(story, daten):
    """Nächster Akteur und Ereignis. Das Ereignis muss in der Übergangstabelle aus dem Status der Story hinausführen."""
    regel = daten["erwartet"][story["status"]]
    if story["bericht_fertig"] and "berichtet" in regel:
        regel = regel["berichtet"]
    if not any(z["von"] == story["status"] and z["ereignis"] == regel["ereignis"] for z in uebergaenge.zeilen("story")):
        raise kern.Verweigert("uebergang_nicht_erlaubt", ebene="story", von=story["status"], ereignis=regel["ereignis"])
    return {"ereignis": regel["ereignis"], "akteur": regel["akteur"]}


def einordnen(lebt, bewegt, wartegrund):
    """Der Zustand aus den drei Signalen."""
    if lebt and bewegt:
        return "laeuft"
    if wartegrund:
        return "wartet"
    return "haengt" if lebt else "steht"


def pruefen(db, story, m=None, jetzt=None, daten=None, aufrufe=None, weiter=None, marken=None, gesehen=frozenset()):
    """Signale und Zustand einer Story (Zeile aus `eintraege`). None, wenn Is-alive diesen Status nicht prüft (Entwurf, Ende) oder es keine Story ist.
    `weiter`: aus `hauptzweig_weiter`; ohne Angabe fragt die Prüfung selbst, in einer Transaktion nie (dann unbekannt). `marken`: aus
    `einspielen.arbeit_lesen`, ohne Angabe liest die Prüfung selbst (RS-17)."""
    daten = daten or laden()
    if story["ebene"] != "story" or story["status"] not in daten["erwartet"]:
        return None
    m = m or kern.modell()
    jetzt = jetzt or kern.jetzt()
    aufrufe = werkzeugaufrufe(jetzt) if aufrufe is None else aufrufe
    if weiter is None:
        weiter = {} if db.in_transaction else hauptzweig_weiter(story["id"])
    laeufe = lebende_laeufe(story["id"])
    arbeit = takt_arbeit(db, story["id"], marken)  # RS-17: Prüf- oder Messlauf des Takts mit lebendem Prozess
    lebt = bool(laeufe) or bool(arbeit)
    bewegung = _letzte_bewegung(db, story, laeufe, aufrufe, m)
    if arbeit:
        bewegung = max(bewegung, jetzt)  # RS-17: die lebende Marke ist Bewegung jetzt, nur solange sie lebt
    lage, klaerung = konsequenzautomat.sperrlage(db, story), []
    if lage:  # S-1647
        klaerung = klaerungslaeufe(db, story, m)
        lebt = lebt or bool(klaerung)
        bewegung = _bewegung_gesperrt(db, story, bewegung, lage, klaerung, jetzt)
    # S-599 (D-18): Der Stillstand ruht bei STOP wie jede Frist; ohne Pause unverändert. Nachbesserung, Befund 2: nicht bei Sperre der Zielmittel
    # (`STILLSTAND_RUHT`). `bewegt` zählt nur für einen lebenden Lauf, und den beendet die Sperre nicht: Er kann arbeiten, hängt er, wird er beendet.
    bewegt = jetzt - bewegung <= timedelta(minutes=daten["schwellen"]["stillstand_min"] + fristuhr.ruhe_min(db, bewegung, jetzt, story["id"], STILLSTAND_RUHT))
    wartegrund, abgelaufen = (None, []) if lebt and bewegt else begruendung(
        db, story, lebt, bewegung, jetzt, daten, weiter, lambda: _halter_traegt(db, story, m, jetzt, daten, aufrufe, weiter, marken, gesehen))
    return {"story": story["id"], "zustand": einordnen(lebt, bewegt, wartegrund),
            "lebt": lebt, "gesperrt": bool(lage), "klaerung": klaerung, "laeufe": sorted(lauf["run"] for lauf in laeufe), "takt_arbeit": arbeit, "bewegt": bewegt,
            "letzte_bewegung": bewegung.isoformat(timespec="seconds"), "erwartet": erwartet(story, daten),
            "begruendung": wartegrund, "abgelaufen": abgelaufen}


def pruefen_alle(db, m=None, jetzt=None):
    """Ein Ergebnis je Story, deren Status Is-alive prüft, sortiert nach Kennung."""
    import einspielen  # RS-17: wie in `takt_arbeit`, die Marken einmal für alle Stories
    daten, m, jetzt = laden(), m or kern.modell(), jetzt or kern.jetzt()
    aufrufe, weiter = werkzeugaufrufe(jetzt), {} if db.in_transaction else hauptzweig_weiter()
    marken = einspielen.arbeit_lesen()
    stories = db.execute("SELECT * FROM eintraege WHERE ebene = 'story' ORDER BY id").fetchall()
    ergebnisse = (pruefen(db, story, m, jetzt, daten, aufrufe, weiter, marken) for story in stories)
    return [e for e in ergebnisse if e]
