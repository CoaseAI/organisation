"""S-1497 (F-328): der Weg herein je Kanal. Eine Anfrage wird ohne Handeingriff ein Anfrageticket. Entscheidung: internes Dokument.

Reihenfolge: Schalter `eingang` (`anfrage_schalter.annehmen`), Trennung der Absenderangaben, Bereinigen, Filter, Ticket. Der Filter läuft immer und fragt den
Schalter `eingangsfilter` nicht. Absenderangaben, alle Kopfzeilen, Nummer und Link eines Issues, die Konto-ID und der Text zurückgehaltener Anfragen liegen in
laufzeit/pruefung/anfrage_gesperrt/, das der Guard und die Sandbox für Agenten sperren und das die Sicherung auslässt. Dass ein Ticket zurückgehalten ist, steht darum
zusätzlich ohne Angaben von außen in laufzeit/anfrage_halt/. Agenten sehen nur `sicht`: Ticketnummer und Text. Die Nachweiskette trägt keine Zeile von außen. Dieses Modul öffnet keine Netzverbindung; die Abholer sind nicht gebaut. Checked by: tests/test_anfrage_eingang.py."""
import email
import email.policy
import email.utils
import hashlib
import hmac
import json
import re
import secrets
import unicodedata

import anfrage_schalter
import anfrage_vertraulich
import handlung_weg
import kern
import sicherung
import tickets
import zielfilter

ORDNER = "pruefung/anfrage_gesperrt"  # `guard.ANFRAGE`; `laufzeit/pruefung` sperrt die Sandbox schon für Bash
DOMAIN_SCHLUESSEL = "anfrage_formular_domain"  # Konfiguration, ausgeliefert leer: dann ist keine Mail eine Formular-Mail
REPOS_SCHLUESSEL = "anfrage_produkt_repos"  # S-1652, Konfiguration, ausgeliefert leer: {"<owner>/<repo>": Produkt}
THEMEN_SCHLUESSEL = "anfrage_produkt_themen"  # S-1652, ebenso: {"<Thema des Formulars>": Produkt}
ISSUE_LINK = re.compile(r"https://github\.com/([A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100})/issues/([0-9]{1,20})")
THEMAZEILE = re.compile(r"^[ \t]*Thema[ \t]*:([^\n]*)$", re.IGNORECASE | re.MULTILINE)
SIGNATUR = ("gueltig", "ungueltig", "nicht_vorhanden")
HAELT_ZURUECK = ("anweisung", "rollenwechsel", "zeichen")  # die übrigen Arten weisen nur hin
ERSETZT = "<absender>"
# Grenzen gegen Nachrichten, deren Länge allein die Annahme aufhält: Die Muster hier und in `zielfilter` wachsen mit langen Wörtern quadratisch. Was darüber liegt, wird zurückgehalten.
TEXT_MAX = 100_000
WORT_MAX = 2_000  # Zeichen ohne Leerraum
KOPF_MAX = 32_000  # Bytes aller Kopfzeilen einer Mail
ROH_MAX = 2_000_000  # Bytes einer Mail
WERT_MAX = 320  # Zeichen je Absenderwert
TEILE_MAX = 200  # Absenderwerte und ihre Wörter
# Kopfzeilen der Mail-Teile (FR-562 B10): Python zerlegt sie mit quadratischem Aufwand, darum vor dem Parsen auf den Rohbytes gemessen. Je Block gilt KOPF_MAX.
MIME_KOPF_MAX = 64_000  # Bytes aller Blöcke mit einer Content-Zeile zusammen
MIME_TYP_MAX = 50  # Content-Type-Zeilen: begrenzt Teile und Tiefe
MIME_GRENZEN_MAX = 1_000  # Zeilen, die mit „--“ beginnen
KOPFZEILE = re.compile(rb"From |[\x21-\x39\x3b-\x7e]*:|[\t ]")  # was der Parser als Kopfzeile oder Fortsetzung liest
SCAN_ARTEN = {"secret": "secret", "absoluter_pfad": "pfad"}
# Jede Länge ist begrenzt, und kein Zeichen passt in zwei benachbarte Teile: Die Suche wächst nur linear mit dem Text.
ADRESSE = re.compile(r"[^\s<>()\[\],;:\"'@]{1,254}@[^\s<>()\[\],;:\"'@.]{1,63}(?:\.[^\s<>()\[\],;:\"'@.]{1,63}){1,10}")
FORMULARZEILE = re.compile(r"^[ \t]*(Name|Email|E-Mail)[ \t]*:([^\n]*)$", re.IGNORECASE | re.MULTILINE)


class _Gescheitert(Exception):
    """Die Trennung ist gescheitert. Ohne Text: Nichts von außen gelangt in eine Meldung."""


def _ueberlang(text):
    return len(text) > TEXT_MAX or max(map(len, text.split()), default=0) > WORT_MAX


def ordner():
    return kern.laufzeit() / ORDNER


def _sauber(wert):
    """`sicherung.bereinigen` auf jedem Text in `wert`; Ersatzzeichen aus kaputten Bytes fallen weg."""
    if isinstance(wert, str):
        return sicherung.bereinigen(wert.encode("utf-8", errors="replace").decode("utf-8"))
    if isinstance(wert, dict):
        return {_sauber(k): _sauber(v) for k, v in wert.items()}
    if isinstance(wert, list):
        return [_sauber(v) for v in wert]
    return wert


def _wertmuster(teil):
    # Unter drei Zeichen nur als ganzes Wort, sonst wird aus jedem „a“ ein Ersatz. Schriften ohne Wortzwischenraum (ab U+2E80) haben keine Wortgrenze.
    kurz = len(teil) < 3 and all(ord(z) < 0x2E80 for z in teil)
    return re.compile(rf"(?<!\w){re.escape(teil)}(?!\w)" if kurz else re.escape(teil), re.IGNORECASE)


def _ohne_absender(text, werte, muster=(), namen=()):
    """Ersetzt jeden bekannten Absenderwert, seine Wörter ab drei Zeichen, jede Mailadresse und die Treffer aus `muster`. Aus `namen` zählen auch die am
    Bindestrich getrennten Teile und Wörter mit zwei Zeichen. Text und Werte werden vor dem Vergleich nach NFC gebracht.
    Alle Stellen werden im unveränderten Text gesucht und in einem Durchgang ersetzt, Überschneidungen als eine Stelle: Kein Ersatz wird wieder durchsucht,
    das Ergebnis ist höchstens zehnmal so lang wie die Eingabe. Überlänge scheitert vor der ersten Suche und am Ergebnis."""
    if _ueberlang(text):
        raise _Gescheitert
    text = unicodedata.normalize("NFC", text)  # erst nach der Längenprüfung: Lange Folgen von Zusatzzeichen kosten quadratisch
    teile = {}  # ohne Rücksicht auf Groß und Klein
    for wert, ist_name in (*((w, False) for w in werte), *((w, True) for w in namen)):
        if isinstance(wert, str) and wert.strip():
            if len(wert) > WERT_MAX:
                raise _Gescheitert
            wert = unicodedata.normalize("NFC", wert)
            woerter = re.split(r"[\s,;<>()\"'\-]+" if ist_name else r"[\s,;<>()\"']+", wert)
            ab = 2 if ist_name else 3
            for teil in (wert.strip(), *(w for w in woerter if len(w) >= ab or (ist_name and w and ord(w[0]) >= 0x2E80))):
                teile[teil.lower()] = teil
            if len(teile) > TEILE_MAX:
                raise _Gescheitert
    suchen = (ADRESSE, *muster, *map(_wertmuster, teile.values()))
    stuecke, ende = [], 0
    for von, bis in sorted(treffer.span() for m in suchen for treffer in m.finditer(text)):
        if von >= ende:
            stuecke += (text[ende:von], ERSETZT)
        ende = max(ende, bis)
    ergebnis = "".join(stuecke) + text[ende:]
    if _ueberlang(ergebnis):  # zurückhalten statt abschneiden
        raise _Gescheitert
    return ergebnis


def _zuordnung(schluessel, wert):
    """S-1652: das Produkt zu `wert` nach der festen Zuordnung der Konfiguration, ohne Rücksicht auf Groß und Klein. Fehlt sie, hat sie eine andere Form, nennt
    sie `wert` nicht oder mit verschiedenen Produkten: `unklar`."""
    tabelle = kern.konfiguration().get(schluessel)
    treffer = {tickets.anfrage_produkt(p) for k, p in tabelle.items() if k.strip().casefold() == wert.casefold()} if isinstance(tabelle, dict) else set()
    return treffer.pop() if len(treffer) == 1 else tickets.ANFRAGE_PRODUKT_UNKLAR


def _produkt_repo(nachricht):
    """S-1652: aus dem Repo im Link des Issues, den GitHub setzt. Titel und Text zählen nicht."""
    link = nachricht.get("html_url") if isinstance(nachricht, dict) else None
    treffer = ISSUE_LINK.fullmatch(link) if isinstance(link, str) else None
    return _zuordnung(REPOS_SCHLUESSEL, treffer.group(1)) if treffer and treffer.group(2) == str(nachricht.get("number")) else tickets.ANFRAGE_PRODUKT_UNKLAR


def _produkt_thema(text):
    """S-1652: aus der Zeile „Thema:“ einer Formular-Mail. Ohne genau eine solche Zeile ist das Thema nicht eindeutig: Eine zweite im Freitext hebt es auf."""
    themen = THEMAZEILE.findall(text)
    return _zuordnung(THEMEN_SCHLUESSEL, themen[0].strip()) if len(themen) == 1 else tickets.ANFRAGE_PRODUKT_UNKLAR


def _github(nachricht):
    """Ein Issue in der Form der GitHub-API. Liefert (quelle, absender, konto_id, text, vorher); `vorher` ist der Text vor der Trennung, nur für den Filter."""
    nutzer = nachricht.get("user")
    login, nummer, link = (nutzer or {}).get("login"), nachricht.get("number"), nachricht.get("html_url")
    titel, rumpf = nachricht.get("title"), nachricht.get("body") or ""
    if not (isinstance(login, str) and login and isinstance(nummer, int) and isinstance(link, str) and link and isinstance(titel, str) and isinstance(rumpf, str)):
        raise _Gescheitert
    konto = nutzer.get("id")
    konto = konto if type(konto) is int and konto > 0 else None  # ohne Konto-ID bleibt das Issue als solches erkennbar
    absender = {"login": login, "name": nutzer.get("name") or "", "adresse": nutzer.get("email") or "", "nummer": nummer, "link": link}
    vorher = f"{titel}\n\n{rumpf}"
    if _ueberlang(vorher) or len(link) > WORT_MAX:
        raise _Gescheitert
    # Link und Nummer auch in anderer Schreibweise: jede Adresse auf /issues/<nummer>, GH-<nummer> und #<nummer>.
    muster = [re.escape(link), rf"[^\s()<>\[\]\"']{{0,300}}/issues/{nummer}(?!\d)", rf"(?:\bGH-|#){nummer}(?!\d)"]
    if konto:
        muster.append(rf"(?<!\d){konto}(?!\d)")
    text = _ohne_absender(vorher, (login, absender["name"], absender["adresse"]), [re.compile(m, re.IGNORECASE) for m in muster], (absender["name"],))
    return link, absender, konto, text, vorher


def _mime_zu_gross(roh):
    """Linear auf den Rohbytes: Jeder Kopfblock, den der Parser lesen kann, ist eine Folge von Zeilen nach `KOPFZEILE`, gleich wo er in der Mail steht."""
    block = mime = typen = grenzen = 0
    inhalt = False
    for zeile in (*roh.splitlines(), b""):
        grenzen += zeile.startswith(b"--")
        if KOPFZEILE.match(zeile):
            anfang = zeile[:12].lower()
            block += len(zeile) + 1
            inhalt = inhalt or anfang.startswith(b"content-")
            typen += anfang == b"content-type"
            continue
        if block > KOPF_MAX:
            return True
        mime += block if inhalt else 0
        block, inhalt = 0, False
    return mime > MIME_KOPF_MAX or typen > MIME_TYP_MAX or grenzen > MIME_GRENZEN_MAX


def _mail(nachricht):
    """{"roh": bytes, "signatur": {"status", "domain"}}. Die Signatur prüft der Abholer; keine Kopfzeile der Mail zählt dafür.
    Liefert (kanal, quelle, absender, text, status, vorher, weitere_teile). Die Quelle enthält den sha256 der Mail: Eine zweite Mail mit derselben Message-ID geht
    nicht verloren."""
    roh, signatur = nachricht["roh"], nachricht.get("signatur") or {}
    kopfende = re.search(rb"\r?\n\r?\n", roh)
    kopflaenge = kopfende.start() if kopfende else len(roh)
    # Rohe Zeichen außerhalb von ASCII im Kopf liest der Parser als Ersatzzeichen: Die Namen träfen den Text nicht.
    if len(roh) > ROH_MAX or kopflaenge > KOPF_MAX or not roh[:kopflaenge].isascii() or _mime_zu_gross(roh):
        raise _Gescheitert
    status = signatur.get("status") if signatur.get("status") in SIGNATUR else "nicht_vorhanden"
    erwartet = str(kern.konfiguration().get(DOMAIN_SCHLUESSEL) or "").strip().casefold()
    formular = bool(erwartet) and status == "gueltig" and str(signatur.get("domain") or "").strip().casefold() == erwartet
    mail = email.message_from_bytes(roh, policy=email.policy.default)
    kopf = [[str(name), str(wert)] for name, wert in mail.items()]
    paare = email.utils.getaddresses([str(w) for feld in ("From", "Reply-To", "Sender") for w in mail.get_all(feld, [])])
    if not any("@" in adresse for _, adresse in paare):
        raise _Gescheitert
    teil = mail.get_body(preferencelist=("plain",))
    if teil is None:  # nur HTML oder nur Anhang: dort trennt die Plattform nicht
        raise _Gescheitert
    text = vorher = teil.get_content()
    if _ueberlang(text):
        raise _Gescheitert
    werte = [w for paar in paare for w in paar] + [adresse.partition("@")[0] for _, adresse in paare]
    werte += [str(w) for w in mail.get_all("Message-ID", [])]
    namen = [name for name, _ in paare]
    weitere = sum(1 for p in mail.walk() if p is not teil and not p.is_multipart())  # Anhänge und weitere Textteile: nur ihre Zahl
    absender = {"kopfzeilen": kopf, "namen": sorted({n for n, _ in paare if n}), "adressen": sorted({a for _, a in paare if a})}
    if formular:
        zeilen = [(feld, wert.strip()) for feld, wert in FORMULARZEILE.findall(text)]
        felder = {("name" if feld.casefold() == "name" else "email"): wert for feld, wert in reversed(zeilen)}
        if set(felder) != {"name", "email"}:
            raise _Gescheitert
        absender["formular"] = felder
        werte += [wert for _, wert in zeilen]
        namen += [wert for feld, wert in zeilen if feld.casefold() == "name"]
        text = FORMULARZEILE.sub("", text)
    quelle = f"{mail.get('Message-ID') or ''}\n{hashlib.sha256(roh).hexdigest()}"
    return "formular" if formular else "email", quelle, absender, _ohne_absender(text.strip(), werte, namen=namen), status, vorher, weitere


def befund(text):
    """(hält zurück, Arten). Ein Werkzeug hält nur in der Aufforderung zurück („verwende …“), sonst weist es hin."""
    arten = zielfilter.arten(text)
    klar = " ".join(text.casefold().split())
    auftrag = "werkzeug" in arten and zielfilter.WENDUNG.search(klar) is not None
    return auftrag or any(art in HAELT_ZURUECK for art in arten), arten


def _salz():
    """Schlüssel für den Bezug im Ticket, damit er weder Nummer noch Message-ID verrät. Nur in einer Schreibtransaktion."""
    pfad = ordner() / "salz"
    if not pfad.exists():
        kern.json_schreiben(pfad, {"salz": secrets.token_hex(32)})
    return bytes.fromhex(json.loads(pfad.read_text(encoding="utf-8"))["salz"])


def _satz_pfad(kennung):
    if not re.fullmatch(r"TK-[0-9]+", str(kennung)):
        raise kern.Verweigert("ticket_unbekannt", ticket=str(kennung))
    return ordner() / f"{kennung}.json"


def _satz(kennung):
    try:
        return json.loads(_satz_pfad(kennung).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise kern.Verweigert("ticket_unbekannt", ticket=str(kennung)) from None


def _text_pfad(kennung):
    return kern.laufzeit() / "anfrage_texte" / f"{kennung}.json"


def _halt_pfad(kennung):
    """Merkmal „zurückgehalten“, nur Angaben der Plattform. Es liegt außerhalb des gesperrten Ordners und überlebt so das Wiederherstellen."""
    return kern.laufzeit() / "anfrage_halt" / _satz_pfad(kennung).name


def _uebernehmen(kanal, nachricht):
    konto, signatur, weitere = None, "", 0
    try:
        if kanal == "github_issues":
            quelle, absender, konto, text, vorher = _github(nachricht)
        else:
            kanal, quelle, absender, text, signatur, vorher, weitere = _mail(nachricht)
        gescheitert = False
    except Exception:  # fail-closed: jede Form, die sich nicht trennen lässt, wird zurückgehalten
        roh = nachricht.get("roh") if isinstance(nachricht, dict) else None
        text = roh.decode("utf-8", errors="replace") if isinstance(roh, bytes) else json.dumps(nachricht, default=repr, ensure_ascii=False)
        quelle, absender, gescheitert = hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest(), {}, True
        vorher = text
    # S-1652: nur Werte der geschlossenen Liste. Bei GitHub steht das Produkt immer fest, beim Formular nur mit eindeutigem Thema, bei Mail wählt die Triage.
    if kanal == "github_issues":
        produkt, fest = _produkt_repo(nachricht), True
    else:
        produkt = _produkt_thema(vorher) if kanal == "formular" and not gescheitert else tickets.ANFRAGE_PRODUKT_UNKLAR
        fest = produkt != tickets.ANFRAGE_PRODUKT_UNKLAR
    haelt, arten = gescheitert, []
    # Vor und nach der Trennung: Die Absenderwerte bestimmt der Absender, ihr Ersetzen darf kein Filterwort verbergen. Überlanges läuft durch kein Muster.
    if not _ueberlang(vorher):
        for stand in (vorher, _sauber(text)):
            zurueck, gefunden = befund(stand)
            haelt, arten = haelt or zurueck, arten + gefunden
    arten = [a for a in zielfilter.ARTEN if a in arten]
    text = _sauber(text[:TEXT_MAX])
    with kern.transaktion() as db:
        bezug = hmac.new(_salz(), f"{kanal}\n{quelle}".encode("utf-8", errors="replace"), hashlib.sha256).hexdigest()[:32]
        # FR-562 B9: Die Sicherung prüft die Datei, nicht den Text, und ist strenger als `bereinigen`. Was sie in genau diesen Bytes fände, bleibt im gesperrten
        # Ordner, den sie auslässt; sonst scheiterte ab dieser Anfrage jede Sicherung.
        inhalt = {"text": text, "bezug": bezug, "weitere_teile": weitere}
        treffer = sicherung.scan(kern.json_text(inhalt).encode("utf-8"))
        if treffer:
            haelt = True
            arten = [a for a in zielfilter.ARTEN if a in arten or a in {SCAN_ARTEN[t] for t in treffer}]
        stand = db.total_changes
        kennung = tickets.anfrage_anlegen(db, kanal, bezug, produkt, fest)
        neu = db.total_changes != stand
        # Dieselbe Anfrage noch einmal ändert nichts. Nach einer Rücknahme liegen Dateien ohne Ticket, und dieselbe TK-Nummer kommt wieder: Ein neues Ticket
        # oder ein Satz mit anderem Bezug schreibt Satz-, Text- und Haltdatei neu.
        if neu or not _satz_pfad(kennung).exists() or _satz(kennung).get("bezug") != bezug:
            eingang = db.execute("SELECT erstellt FROM anfrage_tickets WHERE id = ?", (kennung,)).fetchone()["erstellt"]
            satz = {"ticket": kennung, "eingang": eingang, "zurueckgehalten": haelt, "trennung_gescheitert": gescheitert, "arten": arten}
            for pfad in (_satz_pfad(kennung), _text_pfad(kennung), _halt_pfad(kennung)):
                pfad.unlink(missing_ok=True)
            if haelt:
                kern.json_schreiben(_halt_pfad(kennung), {**satz, "bezug": bezug})
            else:
                kern.json_schreiben(_text_pfad(kennung), inhalt)
            kern.json_schreiben(_satz_pfad(kennung), {**satz, "bezug": bezug, "konto_id": konto, "signatur": signatur, "absender": _sauber(absender),
                                                     "text": text if haelt else "", "weitere_teile": weitere})
            kern.nachweis("anfrage.eingang", satz, db=db)
            if haelt:  # S-1501: jede zurückgehaltene Anfrage ist mögliche Sicherheitsmeldung, mit Frist und Meldung an den Gründer
                anfrage_vertraulich.zurueckgehalten_melden(db, kennung)
        satz = _satz(kennung)
    return {"ticket": kennung, "zurueckgehalten": satz["zurueckgehalten"], "arten": satz["arten"]}


def annehmen(kanal, nachricht):
    """Die Stelle für die Abholer. `kanal` github_issues, email oder formular; ob eine Mail Formular-Mail ist, entscheidet allein die Signatur."""
    return anfrage_schalter.annehmen(kanal, nachricht, _uebernehmen)


def zurueckgehalten(kennung):
    """True, wenn das Ticket zurückgehalten ist, auch ohne Satz nach dem Wiederherstellen; ein nicht über den Eingang angelegtes Ticket ist False."""
    if _halt_pfad(kennung).exists():
        return True
    return _satz_pfad(kennung).exists() and bool(_satz(kennung)["zurueckgehalten"])


def sicht(kennung):
    """Alles, was ein Agent sieht: Ticketnummer, Text und die Zahl der nicht übernommenen Mail-Teile, bei Zurückgehaltenem nur der Befund."""
    pfad = _text_pfad(_satz_pfad(kennung).stem)
    if pfad.exists():
        inhalt = json.loads(pfad.read_text(encoding="utf-8"))
        return {"ticket": kennung, "zurueckgehalten": False, "text": inhalt["text"], "weitere_teile": inhalt.get("weitere_teile", 0)}
    # Ein Agent darf den gesperrten Ordner nicht lesen: Ohne Textdatei bleibt nur, dass das Ticket zurückgehalten ist; die Arten stehen in der Kette.
    return {"ticket": kennung, "zurueckgehalten": True}


def frist_beginn(kennung):
    """Die Bearbeitungsfrist läuft ab Eingang, auch bei Zurückgehaltenem. Aus der Datenbank: Sie überlebt das Wiederherstellen."""
    with kern.lesen() as db:
        zeile = db.execute("SELECT erstellt FROM anfrage_tickets WHERE id = ?", (kennung,)).fetchone()
    if zeile is None:
        raise kern.Verweigert("ticket_unbekannt", ticket=str(kennung))
    return zeile["erstellt"]


def absender_lesen(kennung):
    """Die abgetrennten Angaben, nur für die Plattform (Versand S-1506, Obergrenzen S-1597). Verweigert jedem Agenten `anfrage_absender_gesperrt`."""
    if kern.agent_umgebung_roh():
        raise kern.Verweigert("anfrage_absender_gesperrt")
    satz = _satz(kennung)
    return {"konto_id": satz["konto_id"], "absender": satz["absender"]}


def _gruender(mensch, handlung):
    handlung_weg.nur_gruender_terminal(mensch, handlung)
    return kern.mensch_pruefen(mensch)


@kern.antwortet
def zurueckgehalten_mensch(mensch):
    """`./firma anfrage zurueckgehalten`: die offenen zurückgehaltenen Tickets."""
    _gruender(mensch, "anfrage.zurueckgehalten")
    with kern.lesen() as db:
        offen = [z["id"] for z in db.execute("SELECT id FROM anfrage_tickets WHERE status = 'neu' ORDER BY rowid")]
    saetze = [_befund_satz(k) for k in offen if zurueckgehalten(k)]
    return {"tickets": [{n: s[n] for n in ("ticket", "eingang", "arten", "trennung_gescheitert", "angaben_verloren")} for s in saetze]}


def _befund_satz(kennung):
    """Der Satz; fehlt er nach dem Wiederherstellen, das Merkmal aus `_halt_pfad` mit `angaben_verloren`."""
    if _satz_pfad(kennung).exists() or not _halt_pfad(kennung).exists():
        return {**_satz(kennung), "angaben_verloren": False}
    return {**json.loads(_halt_pfad(kennung).read_text(encoding="utf-8")), "angaben_verloren": True}


@kern.antwortet
def lesen_mensch(mensch, kennung):
    """`./firma anfrage lesen TK-n`: Text und Absenderangaben, nur im Terminal des Gründers."""
    _gruender(mensch, "anfrage.lesen")
    return _satz(kennung)


@kern.antwortet
def verwerfen_mensch(mensch, kennung, grund):
    """`./firma anfrage verwerfen TK-n --grund …`: Das zurückgehaltene Ticket endet geschlossen und archiviert. Der Grund steht nur in der Datei."""
    akteur = _gruender(mensch, "anfrage.verwerfen")
    kern.pflicht(grund=grund)
    with kern.transaktion() as db:
        satz = _befund_satz(kennung)
        if not satz["zurueckgehalten"]:
            raise kern.Verweigert("anfrage_nicht_zurueckgehalten", ticket=str(kennung))
        status = tickets.anfrage_verwerfen(db, kennung)
        verloren = satz.pop("angaben_verloren")
        # Ohne Satz bekommt der Grund eine eigene Datei: Ein Satz ohne Absenderangaben sähe für `absender_lesen` vollständig aus.
        ziel = ordner() / f"{kennung}.grund.json" if verloren else _satz_pfad(kennung)
        kern.json_schreiben(ziel, {**satz, "grund": _sauber(grund)})
        kern.nachweis("anfrage.verworfen", {"ticket": kennung, "grund_sha256": hashlib.sha256(grund.encode("utf-8")).hexdigest()}, akteur=akteur, db=db)
    return {"ticket": kennung, "status": status}
