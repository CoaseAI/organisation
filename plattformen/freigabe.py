"""Freigaben (L1, L2): Agenten stellen Anfragen, nur der Mensch im eigenen Terminal entscheidet. Die Wirkung läuft beim Erteilen deterministisch.

Schweigen ist keine Zustimmung: Es gibt keine Frist und keinen Ablauf. Bei Uneinigkeit zählt Gruender (N14).
"""
import hashlib
import json
import re

import backlog
import bus
import controlling
import detail
import fachtabellen
import gruenderbeleg
import handlung_weg
import kern
import planlinter
import planpruefung
import planung
import rahmen
import teilfreigabe
import vollmacht
import zielphase
import zielrunden

ARTEN = ("ziel", "planung", "rahmen", "budget", "kosten", "aktion", "regel", "architekt", "organisation", "kriterium")
# Eintrag 052 (E1, E2): Einen Auftrag an den Architekten und eine Version der Organisation außerhalb des Rahmens erteilt nur Gruender, auch nicht das Sparring.
# Ablehnen dürfen beide: restriktiv gewinnt (Invariante 2). 0.13.0, Block 3: ebenso ein ersetztes Kriterium (Art kriterium); eine Version lässt sich nicht zurücknehmen.
NUR_GRUENDER_ERTEILT = ("architekt", "organisation", "kriterium")
STRUKTUR = re.compile(r"[A-Z][0-9]{0,2}")  # Kennung einer Einheit (O) oder eines Teams (O2), wie der Dateiname unter model/units/ und model/teams/
# 0.15.0, Baustein a (A1): Arten, deren Bescheid „erteilt“ den Antragsteller nicht weckt (`bus.mitteilung`), weil der Takt die Arbeit danach aus dem Zustand
# fortsetzt: planung (die erste Etappe beginnt, Stories gehen an die T-UT), budget (Arbeit, die an budget, zielbudget oder zielbudget_fehlt stand, startet).
# Erzwingt: Jede andere Art weckt weiter, auch „abgelehnt“ jeder Art und eine Erteilung, die eine frühere Entscheidung umkehrt. Checked by: tests/test_mitteilungen.py.
ERTEILT_OHNE_WECKEN = ("planung", "budget")


def _antragsrecht(art, wer, m):
    kennung = wer["id"]
    tandem = kern.einheit_des_tandems(kennung, m) is not None
    if art == "aktion":
        return True
    if art in ("ziel", "planung"):
        return kern.ist_stab(kennung)
    if art == "rahmen":
        return kern.ist_stab(kennung) or kern.ist_architekt(kennung)
    if art == "budget":
        return kern.ist_stab(kennung) or kern.einheit_des_po(kennung, m) is not None
    if art == "kosten":
        return kern.ist_stab(kennung) or kern.team_von(kennung, m) == "Q1"
    if art == "architekt":  # Eintrag 052: Der Stab stellt Gruenders Auftrag an den Architekten zur Freigabe.
        return kern.ist_stab(kennung)
    if art in ("organisation", "kriterium"):  # Den Antrag legen nur `zustimmung.zustimmen` und `backlog.kriterium_zustimmen` (Block 3) an, nie dieses Werkzeug.
        return False
    return kern.ist_stab(kennung) or kern.ist_architekt(kennung) or tandem


LINTER_GRUEN = ("maschinenpruefung_gruen", "rollentests_gruen")  # Zustände des Antrags (paketlinter.zustand), in denen die Erteilung zählt
ANTRAG_ZIEL = "unumstoesslich.yaml"


def _regel_antrag(gegenstand):
    """S-910 (Z-44 k7, BF-472): Eine Regel zu `unumstoesslich.yaml` nennt ihren Antrag als `antrag` (Pfad der Datei). `antrag_sha256` setzt nur die Plattform aus
    den Bytes der Datei (siehe `_regel_antrag_setzen`); ein mitgegebener Wert verweigert `antrag_sha256_nur_plattform`. Der Antrag muss lesbar sein und als Ziel
    genau unumstoesslich.yaml nennen (`antrag_ziel_falsch`). Ohne `antrag` bleibt die Regel wie bisher."""
    if "antrag_sha256" in gegenstand:
        raise kern.Verweigert("antrag_sha256_nur_plattform")
    if "antrag" not in gegenstand:
        return None
    import paketlinter  # spät: paketlinter lädt kern, nicht freigabe
    pfad = gegenstand["antrag"]
    if not isinstance(pfad, str) or not pfad.strip():
        raise kern.Verweigert("antrag_datei_fehlt")
    roh = paketlinter._antrag_lesen(pfad)
    try:
        ziel = json.loads(roh.decode("utf-8")).get("ziel")
    except (ValueError, UnicodeDecodeError, AttributeError):
        ziel = None
    if ziel != ANTRAG_ZIEL:
        raise kern.Verweigert("antrag_ziel_falsch", erwartet=ANTRAG_ZIEL)
    return hashlib.sha256(roh).hexdigest()


def _regel_antrag_setzen(gegenstand):
    summe = _regel_antrag(gegenstand)
    return {**gegenstand, "antrag_sha256": summe} if summe else gegenstand


def _gegenstand_pruefen(db, art, gegenstand, wer, m):
    """Prüft schon bei der Anfrage, was beim Erteilen gelten muss: Ein Mensch soll nichts freigeben, das nicht wirken kann.
    Bei art planung liefert sie die geprüfte Zurückstellungsliste (S-488)."""
    if art == "ziel":
        backlog.ziel_pruefen_fuer_freigabe(db, gegenstand.get("eintrag"))
    elif art == "planung":
        return planung.antrag_pruefen(db, gegenstand.get("planung"), gegenstand.get("zurueckstellungen"), gegenstand)
    elif art == "rahmen":
        if "verben" in gegenstand:
            rahmen.verben_pruefen(gegenstand["verben"], m)
    elif art == "budget":
        controlling.plan_daten_pruefen(gegenstand.get("ebene"), gegenstand.get("id", ""), gegenstand.get("topf"), gegenstand.get("betrag"), m)
        eigene = kern.einheit_des_po(wer["id"], m)
        if eigene:
            bezug = gegenstand.get("id")
            einheit = bezug if gegenstand["ebene"] == "einheit" else m["teams"].get(bezug, {}).get("unit")
            if einheit != eigene:
                raise kern.Verweigert("ausserhalb_einheit")
    elif art == "kosten":
        controlling.kosten_daten_pruefen(gegenstand)
    elif art == "aktion":
        if gegenstand.get("wirkung") == "restrict_aufheben":
            zeile = db.execute("SELECT status FROM einschraenkungen WHERE id = ?", (gegenstand.get("einschraenkung"),)).fetchone()
            if zeile is None or zeile["status"] != "aktiv":
                raise kern.Verweigert("einschraenkung_unbekannt")
        elif gegenstand.get("wirkung") == "messrechner_entsperren":  # S-748
            import messlauf  # spät, wie andere Module, die freigabe selbst laden
            messlauf.entsperrung_pruefen(db, gegenstand.get("rechner"))
    elif art == "regel":
        kern.pflicht(regel=gegenstand.get("regel"), gilt_fuer=gegenstand.get("gilt_fuer"))
        _regel_antrag(gegenstand)
    elif art == "architekt":
        kern.pflicht(auftrag=gegenstand.get("auftrag"))
        strukturen = gegenstand.get("strukturen", [])
        if not isinstance(strukturen, list) or not all(isinstance(s, str) and STRUKTUR.fullmatch(s) for s in strukturen):
            raise kern.Verweigert("strukturen_ungueltig", erwartet="Liste von Kennungen wie O oder O2")


@kern.werkzeug(
    "Freigabe bei Gruender und dem Sparring anfragen. art: ziel {eintrag}, planung {planung, zurueckstellungen optional: Liste aus kriterium, grund und traeger; ohne Angabe trägt die Plattform sie ein} (nur Stab, aus der Vorlage, nur ohne unbeantworteten Impuls), rahmen {verben optional}, "
    "budget {ebene, id, topf, betrag}, "
    "kosten {posten, art, jahreswert} oder {eur_je_usd}, aktion {frei, oder wirkung restrict_aufheben, einschraenkung, oder wirkung messrechner_entsperren, rechner}, regel {regel, gilt_fuer}, "
    "architekt {auftrag, strukturen optional} (nur Stab, erteilen nur Gruender). "
    "Alle Textfelder Pflicht. Schweigen ist keine Zustimmung."
)
@detail.ohne_zitat
def freigabe_anfragen(art: str, was: str, warum: str, risiko: str, rollback: str, nachweis: str, gegenstand: dict = None):
    m = kern.modell()
    wer = kern.ich(m)
    if art not in ARTEN:
        raise kern.Verweigert("art_ungueltig", erlaubt=list(ARTEN))
    if not _antragsrecht(art, wer, m):
        raise kern.Verweigert("anfrage_nicht_erlaubt", art=art)
    kern.pflicht(was=was, warum=warum, risiko=risiko, rollback=rollback, nachweis=nachweis)
    gruenderbeleg.pruefen(warum, "freigabe.freigabe_anfragen")  # OPL-213
    gegenstand = gegenstand or {}
    with kern.transaktion() as db:
        geprueft = _gegenstand_pruefen(db, art, gegenstand, wer, m)
        if art == "ziel":  # S-541, S-543: der Hash des Kontextpakets und die Runde, wenn das Ziel einen Prüflauf hat; `k2_hash` nachgerechnet
            zielphase.anfrage_pruefen(db, gegenstand.get("eintrag"))  # S-545: zu einem Ziel mit Vorgang stellt nur die Plattform den Antrag (bei Schalter an braucht jedes neue einen)
            gegenstand = zielrunden.antrag_ergaenzen(db, gegenstand)
        if art == "planung":  # 0.16.6, OPL-51 (Prüfung Befund 5): Bündel und abweichende Prüfarten stehen immer unter risiko
            # S-488: Die Zurückstellungen gehören zum Planinhalt und damit zum Hash; ohne Zurückstellung bleiben Gegenstand und Hash wie bisher.
            gegenstand = {**{k: v for k, v in gegenstand.items() if k != "zurueckstellungen"}, **({"zurueckstellungen": geprueft} if geprueft else {})}
            risiko = planung.risiko_der_abdeckung(db, gegenstand["planung"], risiko, gegenstand)
            # S-435 (G-38 Teil): Der Antrag hält den Plan-Hash samt Messbefehlen fest. Die Plattform rechnet ihn, ein mitgegebener Wert zählt nicht.
            gegenstand = {**gegenstand, "plan_hash": planung.plan_hash(db, gegenstand["planung"], m, **planung.mit_listen(gegenstand))["sha256"]}
            # S-489 (A-k7, H-24): Der Antrag hält den Stand des Hauptzweigs je Produkt der Planung fest; die Erteilung bindet daran. Ohne Produkt kein Feld
            # (keine Migration, gegenstand-JSON).
            stand = planung.hauptzweig_stand(db, gegenstand["planung"], m)
            if stand:
                gegenstand = {**gegenstand, "hauptzweig_stand": stand}
        if art == "regel":  # S-910: die Prüfsumme des Antrags rechnet die Plattform
            gegenstand = _regel_antrag_setzen(gegenstand)
        kennung = antrag_einfuegen(db, art, gegenstand, was, warum, risiko, rollback, nachweis, wer["id"])
        daten = {"id": kennung, "art": art, "was": was}
        if art == "planung":
            # Ab jetzt eingefroren, bis Gruender oder das Sparring entschieden hat. Eintrag 046: Der Antrag schließt die offenen Impulse.
            daten["impulse"] = planung.beantragt(db, gegenstand["planung"], kennung)
            daten["plan_hash"] = gegenstand["plan_hash"]
        kern.nachweis("freigabe.freigabe_anfragen", daten, db=db)
    return {"id": kennung, "status": "offen"}


def antrag_einfuegen(db, art, gegenstand, was, warum, risiko, rollback, nachweis, von):
    """Legt die Anfrage in der laufenden Transaktion an, ohne Nachweis, und liefert ihre Kennung. Auch für `zustimmung.zustimmen` (Art organisation, Eintrag 052)."""
    roh = json.dumps(gegenstand, ensure_ascii=False, sort_keys=True)
    doppelt = db.execute("SELECT id FROM freigaben WHERE art = ? AND gegenstand = ? AND was = ? AND status = 'offen'", (art, roh, was)).fetchone()
    if doppelt:
        raise kern.Verweigert("duplikat", freigabe_id=doppelt["id"])
    kennung = kern.neue_id(db, "A")
    db.execute(
        "INSERT INTO freigaben (id, art, gegenstand, was, warum, risiko, rollback, nachweis, von, status, erstellt, antrag_akteur, antrag_herkunft) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'offen', ?, ?, ?)",
        (kennung, art, roh, was, warum, risiko, rollback, nachweis, von, kern.jetzt_iso(), fachtabellen.akteur("freigaben", "antrag_akteur", "freigabe.freigabe_anfragen"),
         fachtabellen.herkunft("freigaben", "antrag_herkunft", "freigabe.freigabe_anfragen")),
    )
    return kennung


def _zeile_aussen(zeile):
    daten = dict(zeile)
    daten["gegenstand"] = json.loads(daten["gegenstand"])
    daten.pop("vorher", None)
    return daten


@kern.werkzeug("Stand einer Anfrage lesen.", liest=True)
def freigabe_status(freigabe_id: str):
    kern.ich()
    with kern.lesen() as db:
        zeile = db.execute("SELECT * FROM freigaben WHERE id = ?", (freigabe_id,)).fetchone()
    if zeile is None:
        raise kern.Verweigert("freigabe_unbekannt")
    return _zeile_aussen(zeile)


def _liste(status):
    with kern.lesen() as db:
        reihe = db.execute("SELECT * FROM freigaben WHERE (? = '' OR status = ?) ORDER BY erstellt, id", (status, status)).fetchall()
    return {"freigaben": [_zeile_aussen(z) for z in reihe]}


@kern.werkzeug("Anfragen auflisten, Standard offen. Status leer: alle.", liest=True)
def freigaben_liste(status: str = "offen"):
    kern.ich()
    return _liste(status)


WERKZEUGE = [freigabe_anfragen, freigabe_status, freigaben_liste]


# --- Nur für den Menschen über `firma freigabe` (kein MCP) ---------------

@kern.antwortet
def liste_mensch(status="offen"):
    """Für die CLI: braucht keine Agentenidentität."""
    return _liste(status)


def _wirken(db, zeile, akteur):
    """Führt die Wirkung aus und liefert, was eine Rücknahme braucht."""
    art = zeile["art"]
    gegenstand = json.loads(zeile["gegenstand"])
    if art == "ziel":
        backlog.ziel_pruefen_fuer_freigabe(db, gegenstand["eintrag"])
        zielrunden.freigabe_pruefen(db, gegenstand)  # S-544, S-1678
        zielphase.erteilung_pruefen(db, gegenstand["eintrag"], zeile["id"])  # S-545
        zielrunden.verbrauchen(db, gegenstand["eintrag"], zeile["id"])  # S-548: nach der Freigabe beginnt der Zähler neu
        backlog.ziel_status_setzen(db, gegenstand["eintrag"], "bereit")
        zielphase.nach_freigabe(db, gegenstand["eintrag"])  # S-545
        planung.nach_zielfreigabe(db, gegenstand["eintrag"])
        return {"status": "entwurf"}
    if art == "planung":
        return planung.freigeben(db, gegenstand["planung"], zeile["id"], akteur)
    if art == "rahmen":
        return {"rahmen": rahmen.festlegen(akteur, gegenstand.get("verben"))}
    if art == "budget":
        # 0.13.0, Block 7b: Ein Zielbudget gilt je Planung. Die Rücknahme trifft dieselbe Planung, deshalb steht sie in `vorher`.
        planung_id = controlling.budget_planung(db, gegenstand.get("id", "")) if gegenstand["ebene"] == "ziel" else None
        if gegenstand["ebene"] == "ziel":  # S-455 (A7): Zielmittel unter dem Verbrauch des Topfs erteilt niemand
            controlling.zielmittel_unter_verbrauch_pruefen(db, gegenstand.get("id", ""), planung_id, gegenstand["topf"], gegenstand["betrag"])
        vorher = controlling.plan_schreiben(db, gegenstand["ebene"], gegenstand.get("id", ""), gegenstand["topf"], gegenstand["betrag"], akteur, planung=planung_id)
        return {"betrag": vorher, **({"planung": planung_id} if planung_id is not None else {})}
    if art == "kosten":
        if "eur_je_usd" in gegenstand:
            alt = kern.konfiguration()["eur_je_usd"]
            kern.konfiguration_setzen(eur_je_usd=gegenstand["eur_je_usd"])
            return {"eur_je_usd": alt}
        return {"zeile": controlling.kosten_schreiben(db, gegenstand["posten"], gegenstand["art"], gegenstand["jahreswert"], akteur)}
    if art == "regel":
        kennung = kern.neue_id(db, "RG")
        db.execute(
            "INSERT INTO regeln VALUES (?, ?, ?, ?, ?, 'gilt', ?)",
            (kennung, gegenstand["regel"], gegenstand["gilt_fuer"], akteur, zeile["von"], kern.jetzt_iso()),
        )
        return {"regel_id": kennung}
    if art == "architekt":  # Eintrag 052: nur ein Vermerk; der Launcher und `zustimmen` lesen die erteilte Zeile.
        return {}
    if art == "organisation":
        return _organisation_freigeben(db, gegenstand, akteur)
    if art == "kriterium":  # 0.13.0, Block 3: Die neue Version kommt aus dem Antrag, nicht aus dem Text im Gegenstand.
        return backlog.kriterium_freigabe_wirken(db, zeile["id"], gegenstand.get("antrag"))
    if gegenstand.get("wirkung") == "restrict_aufheben":
        rahmen.einschraenkung_status(db, gegenstand["einschraenkung"], "aufgehoben", akteur)
    elif art == "aktion" and gegenstand.get("wirkung") == "messrechner_entsperren":  # S-748: der einzige Weg aus der Sperre
        import messlauf
        messlauf.entsperren(db, gegenstand.get("rechner"), zeile["id"], akteur)
    return {}


def _organisation_freigeben(db, gegenstand, akteur):
    """Eintrag 052: Gruender gibt eine Version außerhalb des Rahmens frei. Auch nach einer Ablehnung durch das Sparring (N14). Keine Wirkung auf geruest/."""
    import zustimmung  # zustimmung braucht freigabe, also erst hier
    zeile = db.execute("SELECT ergebnis, auftrag FROM zustimmungen WHERE id = ?", (gegenstand.get("zustimmung"),)).fetchone()
    if zeile is None or zeile["ergebnis"] not in ("ausserhalb", "abgelehnt"):
        raise kern.Verweigert("zustimmung_unbekannt", ergebnis=zeile["ergebnis"] if zeile else None)
    zustimmung.auftrag_frei(db, zeile["auftrag"], ausser=gegenstand["zustimmung"])
    db.execute("UPDATE zustimmungen SET ergebnis = 'freigegeben', mensch = ?, entschieden = ? WHERE id = ?", (akteur.split(":", 1)[1], kern.jetzt_iso(), gegenstand["zustimmung"]))
    return {"ergebnis": zeile["ergebnis"]}


def _zuruecknehmen(db, zeile, vorher):
    art = zeile["art"]
    gegenstand = json.loads(zeile["gegenstand"])
    if art == "ziel":
        if db.execute("SELECT status FROM eintraege WHERE id = ?", (gegenstand["eintrag"],)).fetchone()["status"] == "verworfen":
            # Eintrag 048: Ein verworfenes Ziel wird durch eine Rücknahme nicht wieder Entwurf. Für ein abgenommenes bleibt ablauf-7 offen.
            raise kern.Verweigert("status_falsch", status="verworfen", verwerfung=(backlog.verwerfungen(db).get(gegenstand["eintrag"]) or {}).get("id"))
        laufend = db.execute("SELECT p.id FROM planung_ziele z JOIN planungen p ON p.id = z.planung WHERE z.ziel = ? AND p.status NOT IN ('abgeschlossen', 'verworfen')",
                             (gegenstand["eintrag"],)).fetchone()
        if laufend:  # Sonst liefe die Planung mit einem Ziel im Entwurf weiter.
            raise kern.Verweigert("ziel_in_planung", planung=laufend["id"], ersatz="./firma planung impuls oder ./firma planung entfernen")
        backlog.ziel_status_setzen(db, gegenstand["eintrag"], vorher["status"])
        teilfreigabe.wiederherstellen(db, gegenstand["eintrag"], zeile["id"])  # S-546
    elif art == "rahmen":
        rahmen.wiederherstellen(vorher["rahmen"])
    elif art == "budget":
        planung_alt = vorher.get("planung")
        if gegenstand["ebene"] == "ziel" and "planung" not in vorher:
            # Prüfung zu 0.13.0 (R3-3): Eine Erteilung von vor 0.13.0 kennt ihre Planung nicht. Die Migration hat das Budget an die Planung gelegt, in der das Ziel
            # zuletzt geplant war (`kern._zielbudgets_umziehen`); dieselbe Regel hier, sonst träfe die Rücknahme bei abgeschlossener Planung die nächste.
            zeile = (db.execute("SELECT planung FROM planung_ziele WHERE ziel = ?", (gegenstand.get("id", ""),)).fetchone()
                     or db.execute("SELECT planung FROM planung_ziele_verlauf WHERE ziel = ? ORDER BY ts DESC, rowid DESC LIMIT 1", (gegenstand.get("id", ""),)).fetchone())
            planung_alt = zeile["planung"] if zeile else ""
        if vorher["betrag"] is None:
            controlling.plan_loeschen(db, gegenstand["ebene"], gegenstand.get("id", ""), gegenstand["topf"], planung=planung_alt)
        else:
            if gegenstand["ebene"] == "ziel":  # Q-5 (D-1831): Eine Rücknahme geht nie unter den Verbrauch
                controlling.zielmittel_unter_verbrauch_pruefen(db, gegenstand.get("id", ""), planung_alt, gegenstand["topf"], vorher["betrag"])
            controlling.plan_schreiben(db, gegenstand["ebene"], gegenstand.get("id", ""), gegenstand["topf"], vorher["betrag"], "ruecknahme", planung=planung_alt)
    elif art == "kosten":
        if "eur_je_usd" in gegenstand:
            kern.konfiguration_setzen(eur_je_usd=vorher["eur_je_usd"])
        elif vorher["zeile"] is None:
            controlling.kosten_loeschen(db, gegenstand["posten"])
        else:
            controlling.kosten_schreiben(db, gegenstand["posten"], vorher["zeile"]["art"], vorher["zeile"]["jahreswert_eur"], "ruecknahme")
    elif art == "regel":
        db.execute("UPDATE regeln SET status = 'aufgehoben' WHERE id = ?", (vorher["regel_id"],))
    elif art == "kriterium":  # Nur theoretisch erreichbar wie bei organisation: Eine Version eines Kriteriums bleibt, ein neuer Antrag ersetzt sie.
        raise kern.Verweigert("kriterium_nicht_ruecknehmbar", ersatz="neuer Antrag mit kriterium_aendern_beantragen")
    elif art == "organisation":  # Nur theoretisch erreichbar: Erteilen darf bei dieser Art nur Gruender (`nur_gruender`), und seine Entscheidung ändert niemand (N14).
        db.execute("UPDATE zustimmungen SET ergebnis = ?, mensch = NULL, entschieden = NULL WHERE id = ?", (vorher["ergebnis"], gegenstand["zustimmung"]))
    elif gegenstand.get("wirkung") == "restrict_aufheben":
        rahmen.einschraenkung_status(db, gegenstand["einschraenkung"], "aktiv", "ruecknahme")
    elif art == "aktion" and gegenstand.get("wirkung") == "messrechner_entsperren":  # S-748
        import messlauf
        messlauf.entsperrung_zuruecknehmen(db, zeile["id"], "ruecknahme")


# --- E1-c2 (k11-33 Nr. 3, Entscheidung des Gründers 04.12.): Rücknahme einer eigenen Planfreigabe durch den Architekten ----------------------------------
# Quelle: z35neu-ziel.md, k7 („Er lehnt ab (Pflicht --impuls-art, 2.9) und nimmt eigene Erteilungen zurück“), Träger k7-D17. Der Weg ist der bestehende
# `freigabe ablehnen` auf dem Weg des Architekten, mit derselben Wirkung wie die Rücknahme einer Erteilung des Sparrings durch Gruender (Impuls an die Planung).
# Eigen heißt: Freigabe der Art planung, Status erteilt, Akteur der Erteilung `unternehmensarchitekt`, Aufrufer der Architekt auf seinem Weg. Die Bindung des
# Wegs (`handlung_weg.architektenweg_pruefen`, unter Vollmacht `vollmacht.WIRKSAM`) bleibt davor unverändert; kein neuer Weg, kein Verb, kein Mandat.
# Ausgeliefert aus (`planfreigabe_ruecknahme_schalter` leer): dann bleibt alles wie vorher (`bereits_entschieden`). Eine Erteilung des Gründers oder des
# Sparrings nimmt der Architekt nie zurück. Schalten nur der Gründer im eigenen Terminal (`./firma planpruefer ruecknahme-einschalten --grund … --mensch gruender`).
# Checked by: tests/test_widerruf.py (GruenderNimmtRuecknahmeZurueck).
RUECKNAHME_EIGENE = "eigene_planfreigabe"
RUECKNAHME_AN, RUECKNAHME_AUS = "an", "aus"
RUECKNAHME_ERSATZ = "Einschalten nur der Gründer: ./firma planpruefer ruecknahme-einschalten --grund … --mensch gruender"


def ruecknahme_an(db):
    """Kennung der jüngsten Zeile, wenn der Schalter an ist, sonst None (ohne Zeile, anderer Stand als genau an, Tabelle unlesbar: aus)."""
    try:
        zeile = db.execute("SELECT id, stand FROM planfreigabe_ruecknahme_schalter ORDER BY rowid DESC LIMIT 1").fetchone()
    except Exception:  # fail closed
        return None
    return zeile["id"] if zeile is not None and zeile["stand"] == RUECKNAHME_AN else None


def _eigene_ruecknahme(db, zeile):
    """Die Kennung des Schalters, wenn dieser Aufruf die Rücknahme einer eigenen Planfreigabe durch den Architekten ist und der Schalter an ist, sonst None."""
    if zeile["art"] != "planung" or zeile["status"] != "erteilt":
        return None
    if not kern.architekt_auftrag() or not kern.ist_architekt(kern.agent_id()) or (zeile["akteur"] or "") != kern.agent_id():
        return None
    return ruecknahme_an(db)


def _ruecknahme_schalten(mensch, grund, stand):
    handlung_weg.nur_gruender_terminal(mensch, "planpruefer.ruecknahme-einschalten" if stand == RUECKNAHME_AN else "planpruefer.ruecknahme-ausschalten")
    akteur = kern.mensch_pruefen(mensch)
    if not isinstance(grund, str) or not grund.strip():
        raise kern.Verweigert("pflichtfeld_leer:grund")
    with kern.transaktion() as db:
        kennung = kern.neue_id(db, "PRS")
        db.execute("INSERT INTO planfreigabe_ruecknahme_schalter (id, stand, grund, mensch, ts) VALUES (?, ?, ?, ?, ?)",
                   (kennung, stand, grund, mensch, kern.jetzt_iso()))
        kern.nachweis("freigabe.ruecknahme_einschalten" if stand == RUECKNAHME_AN else "freigabe.ruecknahme_ausschalten",
                      {"id": kennung, "grund_sha256": hashlib.sha256(grund.encode("utf-8")).hexdigest()}, akteur=akteur, db=db)
    return {"id": kennung, "stand": stand}


@kern.antwortet
def ruecknahme_einschalten_mensch(mensch, grund):
    """Nur der Gründer im eigenen Terminal (`nur_gruender_terminal`): nicht auf dem Weg des Architekten, nicht in einer Stab-Sitzung, nicht in einem Lauf."""
    return _ruecknahme_schalten(mensch, grund, RUECKNAHME_AN)


@kern.antwortet
def ruecknahme_ausschalten_mensch(mensch, grund):
    """Auf demselben Weg wie das Einschalten. Danach verweigert die Rücknahme des Architekten wieder (`bereits_entschieden`), Widerruf k11-33 Nr. 3."""
    return _ruecknahme_schalten(mensch, grund, RUECKNAHME_AUS)


def _entscheidung_pruefen(zeile, mensch, neu):
    """Offen: jeder von beiden. Danach ändert nur noch Gruender eine Entscheidung des Sparrings (N14)."""
    if zeile["status"] == "offen":
        return
    if zeile["status"] == neu:
        raise kern.Verweigert("bereits_entschieden", status=zeile["status"], mensch=zeile["mensch"])
    if zeile["mensch"] == "gruender" and mensch != "gruender":
        raise kern.Verweigert("gruender_hat_entschieden", status=zeile["status"])
    if not (zeile["mensch"] == "sparring" and mensch == "gruender"):
        raise kern.Verweigert("bereits_entschieden", status=zeile["status"], mensch=zeile["mensch"])


def _laden(db, freigabe_id):
    zeile = db.execute("SELECT * FROM freigaben WHERE id = ?", (freigabe_id,)).fetchone()
    if zeile is None:
        raise kern.Verweigert("freigabe_unbekannt")
    return zeile


def _dauerwort_pruefen(db, zeile):
    """U17s (k2 a, Vereinbarungen Abschnitt 8.4): Mit einem Dauerwort als Klausel (`kern.dauerwort_aktiv`) erteilt der Aufruf nur eine Freigabe der Art kriterium,
    deren Antrag (`kriterium_antraege`, Kennung `gegenstand.antrag`, Freigabe genau diese) an einer Story steht und dem der E-PO zugestimmt hat, so wie die
    Plattform es festhält (`e_po` und `e_po_ts`, geschrieben von `backlog.kriterium_zustimmen`). Sonst REFUSED `dauerwort_ausserhalb_8_4` mit `fall`, vor jeder
    Wirkung. Ohne Dauerwort ohne Wirkung. Die Entscheidung des Architekten sieht die Plattform nicht (OFFEN U17s-2)."""
    if not kern.dauerwort_aktiv():
        return
    antrag = eintrag = None
    if zeile["art"] == "kriterium":
        kennung = json.loads(zeile["gegenstand"]).get("antrag")
        antrag = db.execute("SELECT eintrag, e_po, e_po_ts, freigabe FROM kriterium_antraege WHERE id = ?", (kennung if isinstance(kennung, str) else "",)).fetchone()
        if antrag is not None:
            eintrag = db.execute("SELECT ebene FROM eintraege WHERE id = ?", (antrag["eintrag"],)).fetchone()
    if zeile["art"] != "kriterium":
        fall = "art"
    elif antrag is None or antrag["freigabe"] != zeile["id"]:
        fall = "antrag_fehlt"
    elif eintrag is None or eintrag["ebene"] != "story":
        fall = "nur_story"
    elif not (antrag["e_po"] or "").strip() or not (antrag["e_po_ts"] or "").strip():
        fall = "ohne_zustimmung_e_po"
    else:
        return
    kern.dauerwort_verweigern("freigabe.erteilen", art=zeile["art"], fall=fall, **({"ebene": eintrag["ebene"]} if eintrag is not None else {}))


def _beschliessen(db, zeile, status, mensch, grund, vorher):
    handlung = "freigabe.erteilen" if status == "erteilt" else "freigabe.ablehnen"
    db.execute(
        "UPDATE freigaben SET status = ?, mensch = ?, grund = ?, vorher = ?, entschieden = ?, weg = ?, akteur = ?, herkunft = ? WHERE id = ?",
        (status, mensch, grund, json.dumps(vorher, ensure_ascii=False), kern.jetzt_iso(), kern.entscheidungsweg(),
         fachtabellen.akteur("freigaben", "akteur", handlung), fachtabellen.herkunft("freigaben", "herkunft", handlung), zeile["id"]),
    )
    text = f"Freigabe {zeile['id']} ({zeile['art']}): {status}."
    if status == "erteilt" and zeile["art"] in ERTEILT_OHNE_WECKEN and zeile["status"] == "offen":  # `zeile` ist der Stand vor der Entscheidung
        bus.mitteilung(db, f"mensch:{mensch}", zeile["von"], "info.system.notice", zeile["id"], text, akteur="kern")  # S-556: keine zweite Handlung
    elif status == "abgelehnt" and zeile["art"] == "ziel" and zielphase.fuehrt_antrag(db, zeile["id"]):  # S-553: den Auftrag mit dem Grund gibt der Takt
        bus.mitteilung(db, f"mensch:{mensch}", zeile["von"], "info.system.notice", zeile["id"], text, akteur="kern")
    else:
        bus.systemnachricht(db, f"mensch:{mensch}", zeile["von"], bus.meldung_code(zeile["von"]), zeile["id"], text)


def _selbsterteilung_pruefen(zeile):
    """VZ-1c (S-384): Eine Freigabe der Art organisation erteilt sich niemand selbst. „Selbst“ heißt Antragsteller gleich Erteilender, je Kennung:
    `freigaben.von` gleich dem Agenten des handelnden Kontexts (auch `stabs-agent` in der Stab-Sitzung, `unternehmensarchitekt` auf dem Architektenweg).
    Die Erteilung durch Gruender im eigenen Terminal für den Antrag eines anderen Antragstellers bleibt möglich. Checked by: tests/test_selbsterteilung.py."""
    if zeile["art"] != "organisation":
        return
    k = kern.kontext_oder_none() or {}
    agent = k.get("agent") or kern.agent_aus_umgebung()
    if agent and agent == zeile["von"]:
        raise kern.Verweigert("selbsterteilung", art=zeile["art"], antragsteller=zeile["von"], weg=kern.entscheidungsweg())


@kern.antwortet
def erteilen(freigabe_id, mensch):
    """Erteilt und führt die Wirkung aus. Nur im eigenen Terminal. 0.16.6, Teil 3: Auf dem Weg des Architekten unter einem Dauerauftrag gilt nur die Art
    „Planfreigabe bis Betrag“ (`dauerauftrag.planfreigabe_pruefen`, vor der Wirkung); die Rechnung steht im Nachweis unter `dauerauftrag` und in
    `planfreigaben_dauerauftrag` für die tägliche Meldung an Stab und Gruender (`takt._planfreigaben_melden`).
    S-487: Auf dem Weg Option b (`dauerauftrag.als_architekt_option_b`) gelten statt der Bindung E16-01 die Bedingungen von `planpruefung.option_b_pruefen`;
    unter Vollmacht verlangt eine Planfreigabe, für die der Planprüfer gilt, `planpruefung.bedingungen_pruefen` (Entscheidung E1). Prüfung und Plan-Hash stehen
    dann im Nachweis.
    S-691 (Z36-k6): Erteilt der Architekt eine Freigabe der Art kriterium bei Schalter an, gelten die Bedingungen von `planpruefung.k6_erteilung_pruefen`; der
    Nachweis trägt Grundlage, Prüfung und Plan-Hash vorher und nachher, danach folgt `planung.freigabe_fortgeschrieben`.
    S-692: Eine Zwischenfreigabe der Art kriterium (`planpruefung.zwischen_bereich`) trägt im Nachweis `zwischenfreigabe` (architekt oder gruender)."""
    import dauerauftrag  # spät: dauerauftrag braucht freigabe nicht, aber cli lädt beide
    with kern.transaktion() as db:  # VZ-1c (S-384): vor allem anderen, auch vor mensch_pruefen, auf jedem Weg
        vorab = db.execute("SELECT * FROM freigaben WHERE id = ?", (freigabe_id,)).fetchone()
        if vorab is not None:  # eine unbekannte Kennung melden die späteren Prüfungen wie bisher (freigabe_unbekannt)
            _selbsterteilung_pruefen(vorab)
    akteur = kern.mensch_pruefen(mensch)
    auftrag = kern.architekt_auftrag() or {}
    with kern.transaktion() as db:
        zeile = _laden(db, freigabe_id)
        _dauerwort_pruefen(db, zeile)  # U17s: vor jeder anderen Prüfung der Freigabe und vor der Wirkung; ohne Dauerwort ohne Wirkung
        # S-487 (R-11b): Auf dem Weg Option b gelten zuerst ihre Bedingungen samt bestandener blinder Prüfung; nur dann wird die Bindung E16-01 für genau diesen
        # Aufruf übergangen. Ohne Option b bleibt alles wie bisher.
        option_b = planpruefung.option_b_pruefen(db, zeile, auftrag) if auftrag.get("art") == planpruefung.OPTION_B else None
        if option_b is None:
            handlung_weg.architektenweg_pruefen("freigabe.erteilen", zeile["art"])  # VZ-1a (kd): die Bindung je Art vor `bereits_entschieden` und vor allem anderen
        vollmacht.freigabe_pruefen(zeile["art"], [zeile["was"], zeile["warum"]], json.loads(zeile["gegenstand"]), db=db)  # S-697: Ausnahmen unter Vollmacht; S-667: dann der Beleg
        if zeile["art"] in NUR_GRUENDER_ERTEILT and mensch != "gruender":
            raise kern.Verweigert("nur_gruender", art=zeile["art"])
        rechnung =dauerauftrag.planfreigabe_pruefen(db, auftrag.get("id", ""), zeile) if auftrag.get("art") == "dauerauftrag" else None
        _entscheidung_pruefen(zeile, mensch, "erteilt")
        if zeile["art"] == "regel":  # S-910: Eine Regel mit Antrag zu unumstoesslich.yaml wird erst im grünen Zustand des Antrags erteilt
            summe = json.loads(zeile["gegenstand"]).get("antrag_sha256")
            if summe:
                import paketlinter  # spät
                if paketlinter.zustand(summe) not in LINTER_GRUEN:
                    raise kern.Verweigert("antrag_nicht_gruen", antrag_sha256=summe)
        pruefvermerk = option_b or {}
        if zeile["art"] == "planung":
            kennung_planung = json.loads(zeile["gegenstand"])["planung"]
            if auftrag.get("art") == vollmacht.GRUNDLAGE and planpruefung.gilt(db, kennung_planung):  # S-487, Entscheidung E1: auch unter Vollmacht
                pruefvermerk = planpruefung.bedingungen_pruefen(db, kennung_planung)
            planpruefung.erteilung_pruefen(db, kennung_planung, mensch)  # S-483: Antrag mit Listen
            planung.stand_pruefen(db, kennung_planung, json.loads(zeile["gegenstand"]))  # S-489 (A-k7, H-24): Plan an Stand gebunden
        vorher = _wirken(db, zeile, akteur)
        if zeile["art"] == "planung":  # S-489, Befund 2: nach den Gründen der Wirkung; eine Weigerung rollt sie mit der Transaktion zurück
            planung.hash_pruefen(db, json.loads(zeile["gegenstand"])["planung"], json.loads(zeile["gegenstand"]),
                                 zurueckstellungen_abweichend=vorher.get("zurueckstellungen_abweichend") or ())
        k6 = vorher.get("k6") if zeile["art"] == "kriterium" else None  # S-691 (Z36-k6): Erteilung des Architekten mit Prüfbericht, Planfreigabe fortgeschrieben
        if k6:
            planung.go_vorab_fortschreibung_pruefen(db, k6)  # S-720 (SV-06): Pflichtfelder der Fortschreibung des Go vorab vor jedem Nachweis
        _beschliessen(db, zeile, "erteilt", mensch, zeile["grund"], vorher)
        if rechnung:
            db.execute("INSERT INTO planfreigaben_dauerauftrag (freigabe, dauerauftrag, planung, einheit, betrag_usd, hoechst_usd, rechnung, ts) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       (freigabe_id, rechnung["dauerauftrag"], rechnung["planung"], rechnung["einheit"], rechnung["betrag_usd"], rechnung["hoechst_usd"],
                        json.dumps(rechnung, ensure_ascii=False, sort_keys=True), kern.jetzt_iso()))
        kern.nachweis("freigabe.erteilen", {"id": freigabe_id, "art": zeile["art"],
                                            "gegenstand": planung.gegenstand_fuer_kette(json.loads(zeile["gegenstand"])),
                                            **({"zurueckstellungen_abweichend": vorher["zurueckstellungen_abweichend"]}
                                               if zeile["art"] == "planung" and "zurueckstellungen_abweichend" in vorher else {}),
                                            **({"dauerauftrag": rechnung} if rechnung else {}), **pruefvermerk,
                                            **(planpruefung.k6_erteilung_daten(k6) if k6 else {}),
                                            # S-692 (E2): Zwischenfreigabe der Art kriterium, architekt (Weg k6) oder gruender (Terminal, Notweg ohne Prüfbericht)
                                            **({"zwischenfreigabe": vorher["zwischenfreigabe"]}
                                               if zeile["art"] == "kriterium" and vorher.get("zwischenfreigabe") else {})}, akteur=akteur, db=db)
        if k6:
            planpruefung.fortschreibung_nachweisen(db, k6)
            planung._go_vorab_fortschreiben(db, k6)  # S-711 (a): nach der Fortschreibung der Planfreigabe, bei gleichem go-Hash; Schalter aus: nichts
    return {"id": freigabe_id, "status": "erteilt", "art": zeile["art"], **({"dauerauftrag": rechnung} if rechnung else {})}


@kern.antwortet
def ablehnen(freigabe_id, mensch, grund="", impuls_art=None):
    """Lehnt ab. Gruender kann so auch eine Erteilung des Sparrings zurücknehmen, die Wirkung wird dann rückgängig gemacht (N14).
    Bei einer Planung ist Ablehnen der Impuls, Grund Pflicht (Eintrag 038). Eintrag 046: `impuls_art` ziele (Standard) setzt die Ziele zurück auf Entwurf,
    schnitt lässt sie freigegeben und gibt die Vorlage sofort an die Einheiten zurück. Die Art gibt es nur bei einer Planung.
    S-484 (k7-Ablehnen), S-523 (T-18): Gilt der Planprüfer oder der Plan-Linter für die Planung, hat die Art keinen Standard (`impuls_art_fehlt`); sonst bleibt
    ziele der Standard. Nicht angegeben ist None; ein leerer Wert bleibt `impuls_art_ungueltig`."""
    akteur = kern.mensch_pruefen(mensch)
    gruenderbeleg.pruefen(grund, "freigabe.ablehnen")  # OPL-213
    if impuls_art is not None and impuls_art not in planung.IMPULS_ARTEN:
        raise kern.Verweigert("impuls_art_ungueltig", erlaubt=list(planung.IMPULS_ARTEN))
    with kern.transaktion() as db:
        zeile = _laden(db, freigabe_id)
        handlung_weg.architektenweg_pruefen("freigabe.ablehnen", zeile["art"])  # VZ-1a: wie beim Erteilen
        eigene = _eigene_ruecknahme(db, zeile)  # E1-c2 (k11-33 Nr. 3): nur bei Schalter an, sonst wie bisher
        if eigene is None:
            _entscheidung_pruefen(zeile, mensch, "abgelehnt")
        if impuls_art is None and zeile["art"] == "planung" and planlinter.aktiv(db, json.loads(zeile["gegenstand"])["planung"]):
            raise kern.Verweigert("impuls_art_fehlt", erlaubt=list(planung.IMPULS_ARTEN), ersatz="--impuls schnitt oder --impuls ziele angeben")
        if zeile["art"] != "planung" and impuls_art not in (None, "ziele"):
            raise kern.Verweigert("impuls_art_nur_bei_planung", art=zeile["art"])
        if zeile["art"] == "planung" and planpruefung.gilt(db, json.loads(zeile["gegenstand"])["planung"]):
            planpruefung.impuls_art_pruefen(impuls_art)  # S-484 (k7-Ablehnen), S-485 (k7-Impuls-Rueckgabe)
        impuls_art = impuls_art or "ziele"
        zurueck = zeile["status"] == "erteilt"
        impuls_id = None
        if zeile["art"] == "planung":
            kennung = json.loads(zeile["gegenstand"])["planung"]
            if planung.ist_aktuelle_freigabe(db, kennung, zeile["id"]):  # Eine ältere Anfrage abzulehnen, wirkt nicht mehr auf die Planung, auch ihre Art nicht.
                impuls_id = planung.impuls(db, kennung, planpruefung.impuls_grund(db, kennung, grund) if planpruefung.gilt(db, kennung) else grund, akteur,
                                           impuls_art)
        elif zurueck:
            _zuruecknehmen(db, zeile, json.loads(zeile["vorher"]))
        if zeile["art"] == "kriterium":  # 0.13.0, Block 3: Der Antrag ist abgelehnt, der Grund steht dort
            backlog.kriterium_freigabe_abgelehnt(db, zeile["id"], json.loads(zeile["gegenstand"]).get("antrag"), grund, mensch)
        if zeile["art"] == "organisation":  # Eintrag 052: Die Zustimmung trägt das Nein; `freigegeben` stünde hier nur nach einer Erteilung des Sparrings (gibt es nicht).
            db.execute("UPDATE zustimmungen SET ergebnis = 'abgelehnt', mensch = ?, entschieden = ? WHERE id = ? AND ergebnis IN ('ausserhalb', 'freigegeben')",
                       (mensch, kern.jetzt_iso(), json.loads(zeile["gegenstand"]).get("zustimmung")))
        _beschliessen(db, zeile, "abgelehnt", mensch, grund, {})
        kern.nachweis("freigabe.ablehnen", {"id": freigabe_id, "art": zeile["art"], "grund": grund, "zurueckgenommen": zurueck, "impuls": impuls_id,
                                            **({"ruecknahme": RUECKNAHME_EIGENE, "schalter": eigene} if eigene else {})}, akteur=akteur, db=db)
        # S-711 (b): Ändert der Impuls den Planinhalt, erlischt ein gebundenes Go vorab; ohne Bindung leer
        erloschen = planung._go_vorab_erloeschen(db, json.loads(zeile["gegenstand"])["planung"]) if impuls_id else {}
        if zurueck and zeile["art"] == "ziel":  # S-552: nach dem Nachweis der Entscheidung
            zielphase.wieder_offen(db, json.loads(zeile["gegenstand"])["eintrag"], zeile["id"])
    return {"id": freigabe_id, "status": "abgelehnt", "zurueckgenommen": zurueck, **({"impuls": impuls_id} if impuls_id else {}), **erloschen}
