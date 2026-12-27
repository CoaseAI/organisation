"""Der Messplan je Story als Pflichtfeld der Planung (S-539, Z-39 B-k12; A-k24 Teil 2, T-96). Wie eine Story im Bau misst, steht in `messlauf.messplan`.

`eintraege.messplan` hält JSON: `stufen` (je Zeitpunkt die Testmenge), `neue_tests` (die das Team schreiben will), `kriterien` (je Schlüssel seine Tests), `grund`
und, nur von der Plattform geschrieben, `vorschlag` und `basis`. Ein Test ist eine Testdatei, ein Knoten darin oder `pruefung:<id>` einer benannten Prüfung. Den Vorschlag
leitet die Plattform aus Testkarte und Kriterien ab; weicht der Messplan davon ab, steht ein Grund dabei. `basis` ist die Prüfsumme über `aendert` und die Fassungen
der Kriterien: Ändert sich eines, ist der Messplan veraltet.

Ein genannter Test liegt auf dem Hauptzweig oder steht in `neue_tests`, und jeder neue Test steht in einer Stufe. Ob es einen Knoten in einer vorhandenen Datei gibt
und ob ein neuer Test später entsteht, prüft hier niemand.

Das Tor (`tor`) verweigert an `team_fertig`, Planantrag und Planfreigabe eine Story ohne Messplan und ein Kriterium ohne Test; für nachgeplante
Stories prüft dasselbe `bereit_setzen` (`bereit_pruefen`). Was danach noch veraltet, hält das Ziehen auf (`ziehen_sperrt`). Es liest nur die Datenbank; git und
YAML laufen allein beim Setzen (`vorbereiten`), vor der Transaktion.
Schalter: `tor` in messplan.json ist `aus`; solange er aus ist, bekommt jede neue Planung `planungen.messplan` = alt, das Einschalten trifft sie nie. Unlesbar oder
unbekannt: verweigert `messplan_daten_ungueltig`.
Checked by: tests/test_b_k12_messplan.py.
"""
import fnmatch
import hashlib
import json
import re
from pathlib import Path

import kern

DATEI = Path(__file__).resolve().parent / "messplan.json"
VERSION = 1
SCHALTER = ("aus", "an")
ZEITPUNKTE = ("je_commit", "vor_bericht", "vor_pruefung")
SPALTE = "messplan"
VORSCHLAG = "vorschlag"  # Wert des Arguments, mit dem das Team den Vorschlag unverändert übernimmt
EINGABE = frozenset({"stufen", "neue_tests", "kriterien", "grund"})
FELDER = EINGABE | {"vorschlag", "basis"}
VERGLICHEN = ("stufen", "neue_tests", "kriterien")
TEST = re.compile(r"(?:(?!\.{1,2}/)[A-Za-z0-9_.-]+/)*test_[A-Za-z0-9_]+\.py(?:::[A-Za-z0-9_\[\]-]+)*")
PRUEFUNG = "pruefung:"


# --- Daten und Schalter ------------------------------------------------------

def laden():
    return json.loads(DATEI.read_text(encoding="utf-8"))


def schalter():
    """`aus` oder `an`; jede andere Datei verweigert."""
    try:
        daten = laden()
        gueltig = (set(daten) == {"version", "tor", "zeitpunkte", "quelle"} and type(daten["version"]) is int and daten["version"] == VERSION
                   and daten["tor"] in SCHALTER and daten["zeitpunkte"] == list(ZEITPUNKTE))
    except (OSError, ValueError, KeyError, TypeError):
        gueltig = False
    if not gueltig:
        raise kern.Verweigert("messplan_daten_ungueltig")
    return daten["tor"]


def neue_planung():
    """Wert von `planungen.messplan` beim Start einer Planung: alt nur, solange das Tor ausdrücklich aus ist; sonst pflicht."""
    try:
        return "alt" if schalter() == "aus" else "pflicht"
    except kern.Verweigert:
        return "pflicht"


def gilt(db, planung):
    """Gilt das Tor für diese Planung? Nie für eine aus dem Bestand und nie, solange der Schalter aus ist."""
    import planung as planungsmodul
    return planungsmodul.regel_gilt(db, planung, SPALTE) and schalter() == "an"


# --- Form --------------------------------------------------------------------

def _tests(wert):
    return (isinstance(wert, list) and all(isinstance(t, str) and (TEST.fullmatch(t) or (t.startswith(PRUEFUNG) and len(t) > len(PRUEFUNG))) for t in wert)
            and len(set(wert)) == len(wert))


def form_fehler(plan):
    """Alle Fehler der Form als Texte; leer heißt gültig. Geprüft werden nur die Felder des Teams."""
    if not isinstance(plan, dict) or not set(VERGLICHEN) <= set(plan):
        return ["felder"]
    fehler, stufen = [], plan["stufen"]
    if not (isinstance(stufen, list) and all(isinstance(s, dict) and set(s) == {"zeitpunkt", "tests"} and _tests(s["tests"]) and s["tests"] for s in stufen)):
        return ["stufen"]
    zeitpunkte = [s["zeitpunkt"] for s in stufen]
    if any(z not in ZEITPUNKTE for z in zeitpunkte):
        fehler.append("zeitpunkt_unbekannt")
    elif zeitpunkte != [z for z in ZEITPUNKTE if z in zeitpunkte]:  # je Zeitpunkt eine Stufe, in fester Folge
        fehler.append("zeitpunkt_folge")
    if not _tests(plan["neue_tests"]):
        fehler.append("neue_tests")
    if not (isinstance(plan["kriterien"], dict) and all(_tests(t) for t in plan["kriterien"].values())):
        fehler.append("kriterien")
    if not isinstance(plan.get("grund", ""), str):
        fehler.append("grund")
    if not fehler:
        in_stufen = {t for s in stufen for t in s["tests"]}
        fehler += [f"test_ohne_stufe:{t}" for t in sorted({t for liste in plan["kriterien"].values() for t in liste} - in_stufen)]
        fehler += [f"neuer_test_ohne_stufe:{t}" for t in sorted(plan["neue_tests"]) if not {t, _datei(t)} & in_stufen]  # er liefe sonst nie
    return fehler


def _datei(test):
    return test.partition("::")[0]


def _fest(plan):
    """Die verglichenen Felder in fester Form: Testmengen sind Mengen."""
    return {"stufen": [{"zeitpunkt": s["zeitpunkt"], "tests": sorted(s["tests"])} for s in plan["stufen"]], "neue_tests": sorted(plan["neue_tests"]),
            "kriterien": {k: sorted(t) for k, t in sorted(plan["kriterien"].items())}}


def basis(story, kriterien):
    inhalt = json.dumps([story["aendert"], sorted([k["schluessel"], k["version"]] for k in kriterien)], ensure_ascii=False)
    return hashlib.sha256(inhalt.encode("utf-8")).hexdigest()


# --- Vorschlag ---------------------------------------------------------------

def quellen(team, m):
    """Je Produkt des Teams mit Repo: {produkt, karten, dateien, suiten} vom Hauptzweig. Ruft git auf, also nie in einer Transaktion; was nicht lesbar ist,
    verweigert (`messplan_unlesbar`), auch ein Produkt ohne Repo oder Hauptzweig: Anders als im Bau steht hier kein Tor davor. Ohne Testkarte ist `karten` leer; dann
    verlangt `fertigen` einen Grund."""
    import integration
    import messlauf
    import prueflauf
    import zustimmung
    suiten, liste = prueflauf.vor_zustimmung(m), []
    for produkt in m["teams"].get(team, {}).get("produkte") or []:
        ordner = integration._repo(produkt)
        zweig = integration.hauptzweig(produkt) if ordner.is_dir() else None
        if not zweig:
            raise kern.Verweigert("messplan_unlesbar", ursache="kein_hauptzweig", produkt=produkt)
        baum = {"produkt": produkt, "ordner": ordner, "commit": f"refs/heads/{zweig}"}
        texte = messlauf._karten(baum, zweig)[:1]  # hier sind Hauptzweig und Commit derselbe Stand
        karten = zustimmung._yaml_lesen(texte) if texte else []
        if karten is None:
            raise kern.Verweigert("messplan_unlesbar", ursache="kein_yaml", produkt=produkt)
        liste.append({"produkt": produkt, "karten": karten, "dateien": messlauf._blobs(baum), "suiten": list(suiten.get(produkt, []))})
    return liste


def _im_produkt(pfad, q, produkte):
    """Der Pfad im Produkt `q`, das Produkt darf davorstehen; None, wenn er zu einem anderen Produkt des Teams gehört."""
    kopf, _, rest = pfad.partition("/")
    if pfad in q["dateien"]:
        return pfad
    if kopf == q["produkt"]:
        return rest or "*"  # das Produkt allein ist sein ganzer Baum, wie in `storyfelder.regel_trifft`
    return None if kopf in produkte else pfad


def _genannt(story):
    """Was `aendert` nennt, als Pfade: dieselbe Quelle wie der Bedarf (`storyfelder.pfade`), im Zweifel zählt ein einzelnes Wort als Pfad."""
    import storyfelder
    return {storyfelder.normal(p) for p in storyfelder.pfade(story)}


def _treffer(pfad, dateien):
    """Die vorhandenen Dateien zu einer Angabe: sie selbst, ein Muster, alles unter einem Ordner; ein Name ohne Ordner auch in jedem Ordner."""
    ordner = pfad.rstrip("/") + "/*"
    return {d for d in dateien if fnmatch.fnmatchcase(d, pfad) or fnmatch.fnmatchcase(d, ordner) or ("/" not in pfad and d.rpartition("/")[2] == pfad)}


def vorschlag(story, kriterien, stand, bekannt):
    """Der Vorschlag der Plattform aus Testkarte und Kriterien, nur aus den übergebenen Daten. `je_commit`: was die Testkarte zu `aendert` verlangt und was ein
    Kriterium an Testdateien nennt. `vor_bericht`: jede Suite aus `vor_zustimmung` der Produkte. `vor_pruefung`: die benannten Prüfungen der Kriterien. Ein Kriterium
    ohne genannten Test bleibt ohne Test: Zuordnen muss das Team."""
    import messlauf
    import prueflauf
    je_commit, vor_bericht, vor_pruefung, neue, je_kriterium = set(), set(), set(), set(), {}
    produkte, genannt = {q["produkt"] for q in stand}, _genannt(story)
    for q in stand:
        pfade = {p for p in (_im_produkt(g, q, produkte) for g in genannt) if p}
        geaendert = pfade.union(*(_treffer(p, q["dateien"]) for p in pfade))  # eine genannte Datei zählt auch, wenn es sie noch nicht gibt
        vor_bericht |= {PRUEFUNG + s for s in q["suiten"] if s in bekannt}
        for karte in q["karten"]:
            muster = messlauf.karte_auswahl(karte, geaendert)
            if muster is None:
                raise kern.Verweigert("messplan_unlesbar", ursache="testkarte_form", produkt=q["produkt"])
            je_commit |= {d for d in q["dateien"] if any(messlauf._trifft(d, x) for x in muster)}
        je_commit |= {d for d in geaendert & q["dateien"] if messlauf.PLAN_TESTDATEI.fullmatch(d)}

    def zuordnen(pfad):
        """(Pfade im Produkt, gibt es schon): über alle Produkte, zu denen der Pfad gehören kann; vorhandene gehen vor."""
        orte = [(q, p) for q in stand for p in [_im_produkt(pfad, q, produkte)] if p]
        da = {d for q, p in orte for d in _treffer(p, q["dateien"]) if d == p or "/" not in p}
        return (da, True) if da else ({p for _, p in orte} or {pfad}, False)

    for pfad in genannt:
        ziele, da = zuordnen(pfad)
        neue |= set() if da else {p for p in ziele if TEST.fullmatch(p)}
    for k in kriterien:
        tests = set()
        for t in TEST.findall(k["messbar"] or ""):
            datei, trenner, knoten = t.partition("::")
            if "/" not in datei:
                continue  # ein bloßer Name ist kein Pfad; den ordnet das Team zu
            ziele, da = zuordnen(datei)
            ziele = {p + trenner + knoten for p in ziele}
            tests |= ziele
            neue |= set() if da else ziele
        je_commit |= tests
        if k["pruefart"] in prueflauf.MECHANISCH and k["pruefung"] in bekannt:
            tests.add(PRUEFUNG + k["pruefung"])
            vor_pruefung.add(PRUEFUNG + k["pruefung"])
        je_kriterium[k["schluessel"]] = sorted(tests)
    je_commit = {t for t in je_commit | neue if TEST.fullmatch(t)}
    return {"stufen": [{"zeitpunkt": z, "tests": sorted(t)} for z, t in zip(ZEITPUNKTE, (je_commit, vor_bericht, vor_pruefung)) if t],
            "neue_tests": sorted(neue), "kriterien": je_kriterium}


# --- Setzen (über `backlog.eintrag_aendern`) ------------------------------------

def ohne_test(plan, kriterien):
    """Die Schlüssel der Kriterien, zu denen der Messplan keinen Test nennt."""
    return [k["schluessel"] for k in kriterien if not plan["kriterien"].get(k["schluessel"])]


def fertigen(text, story, kriterien, vorlage, bekannt, dateien=frozenset(), ohne_karte=()):
    """Der Feldwert zum Text des Teams. `dateien`: was auf den Hauptzweigen liegt; `ohne_karte`: Produkte ohne Testkarte, deren Vorschlag zu klein sein kann, darum
    braucht dort auch der übernommene einen Grund. Ein Vorschlag in falscher Form verweigert `messplan_unlesbar`. Verweigert sonst
    `messplan_ungueltig` (mit fehler), `messplan_kriterium_ohne_test` und `messplan_grund_fehlt`; die beiden
    letzten nennen den Vorschlag."""
    if form_fehler(vorlage):  # gespeichert läse ihn das Tor nie
        raise kern.Verweigert("messplan_unlesbar", ursache="vorschlag_form", fehler=form_fehler(vorlage), vorschlag=vorlage)
    if text.strip() == VORSCHLAG:
        plan = {**vorlage, "grund": ""}
    else:
        try:
            plan = json.loads(text)
        except ValueError:
            raise kern.Verweigert("messplan_ungueltig", fehler=["json"], vorschlag=vorlage) from None
        fehler = form_fehler(plan) if not isinstance(plan, dict) or set(plan) <= EINGABE else ["felder"]
        if fehler:
            raise kern.Verweigert("messplan_ungueltig", fehler=fehler, vorschlag=vorlage)
    fremd = sorted(set(plan["kriterien"]) - {k["schluessel"] for k in kriterien})
    unbekannt = sorted({t for s in plan["stufen"] for t in s["tests"] if t.startswith(PRUEFUNG) and t.removeprefix(PRUEFUNG) not in bekannt})
    bestand = set(dateien) | {_datei(t) for t in plan["neue_tests"]}
    fehlt = sorted({t for s in plan["stufen"] for t in s["tests"] if not t.startswith(PRUEFUNG) and _datei(t) not in bestand})
    if fremd or unbekannt or fehlt:
        raise kern.Verweigert("messplan_ungueltig", fehler=[f"kriterium_unbekannt:{k}" for k in fremd] + [f"pruefung_unbekannt:{p}" for p in unbekannt]
                              + [f"test_unbekannt:{t}" for t in fehlt], vorschlag=vorlage,
                              ersatz="Ein Test liegt auf dem Hauptzweig (Pfad im Produkt, ohne das Produkt davor) oder steht in neue_tests.")
    leer = ohne_test(plan, kriterien)
    if leer or not kriterien:
        raise kern.Verweigert("messplan_kriterium_ohne_test", kriterien=leer, vorschlag=vorlage,
                              ersatz="Jedes Kriterium der Story braucht mindestens einen Test im Messplan. Nimm den Vorschlag, ergänze je Kriterium die Tests (auch in "
                                     "einer Stufe) und nenne den grund.")
    plan = {**_fest(plan), "grund": plan.get("grund", "").strip()}
    if _fest(plan) != _fest(vorlage) and not plan["grund"]:
        raise kern.Verweigert("messplan_grund_fehlt", vorschlag=vorlage, ersatz="Der Messplan weicht vom Vorschlag der Plattform ab: grund nennen oder den Vorschlag übernehmen.")
    if ohne_karte and not plan["grund"]:
        raise kern.Verweigert("messplan_grund_fehlt", vorschlag=vorlage, ohne_testkarte=list(ohne_karte),
                              ersatz="Ohne Testkarte auf dem Hauptzweig kennt der Vorschlag nur die Suiten und was die Story nennt: als JSON mit grund setzen.")
    return json.dumps({**plan, "vorschlag": _fest(vorlage), "basis": basis(story, kriterien)}, ensure_ascii=False, sort_keys=True)


def vorbereiten(story, kriterien, text, m):
    """Vor der Transaktion: liest die Quellen mit git, baut den Vorschlag und liefert den Feldwert."""
    import prueflauf
    bekannt = prueflauf.pruefungen(m)
    stand = quellen(story["team"], m)
    return fertigen(text, story, kriterien, vorschlag(story, kriterien, stand, bekannt), bekannt, set().union(*(q["dateien"] for q in stand)),
                    [q["produkt"] for q in stand if not q["karten"]])


# --- Prüfen und Tor -----------------------------------------------------------

def _lesen(text):
    """Der gespeicherte Messplan oder None, wenn er nicht die Form hat, die nur `fertigen` schreibt."""
    try:
        plan = json.loads(text)
    except (TypeError, ValueError):
        return None
    if not isinstance(plan, dict) or set(plan) != FELDER or form_fehler(plan) or form_fehler({**plan["vorschlag"]} if isinstance(plan["vorschlag"], dict) else None):
        return None
    return plan


def story_luecken(story, kriterien):
    """[(code, stelle)] einer Story, leer heißt vollständig."""
    if not (story["messplan"] or "").strip():
        return [("messplan_fehlt", story["id"])]
    plan = _lesen(story["messplan"])
    if plan is None:
        return [("messplan_ungueltig", story["id"])]
    fund = [("messplan_kriterium_ohne_test", f"{story['id']}:{s}") for s in ohne_test(plan, kriterien)]
    if plan["basis"] != basis(story, kriterien):
        fund.append(("messplan_veraltet", story["id"]))
    if _fest(plan) != _fest(plan["vorschlag"]) and not plan["grund"].strip():
        fund.append(("messplan_grund_fehlt", story["id"]))
    return fund


def zaehlen(story, kriterien):
    """{Schlüssel: Zahl der Tests im Messplan} für die Planprüfung; ohne gültigen Messplan überall 0."""
    plan = _lesen(story["messplan"])
    return {k["schluessel"]: len(plan["kriterien"].get(k["schluessel"], [])) if plan else 0 for k in kriterien}


def luecken(db, kennung, team=None, ohne=()):
    """Über alle offenen Stories der Planung, mit `team` nur dessen; `ohne` (Verwerfliste samt allem darunter) zählt nicht."""
    import backlog
    import planung
    features = [f["id"] for f in planung._features(db, kennung) if f["status"] not in planung.ENDE]
    return [l for s in planung._stories(db, features, team) if s["status"] not in planung.ENDE and s["id"] not in ohne
            for l in story_luecken(s, backlog._kriterien_aktuell(db, s["id"]))]


def tor(db, kennung, team=None, ohne=()):
    """Verweigert mit dem Code der ersten Lücke, alle unter `luecken`. Aufrufer: `team_fertig` (je Team), Planantrag und Wirkung der Planfreigabe."""
    if not gilt(db, kennung):
        return
    fund = luecken(db, kennung, team, ohne)
    if fund:
        weg = ("Der T-UT oder T-PO setzt den Messplan mit eintrag_aendern (messplan: „vorschlag“ oder JSON)." if team else
               f"In der Vorlage ändert niemand mehr eine Story. Melde es Gruender mit dem Verb escalate.gruender; er oder das Sparring gibt die Vorlage mit "
               f"`./firma planung impuls {kennung} --grund … --art schnitt` an die Einheiten zurück.")
        raise kern.Verweigert(fund[0][0], luecken=[f"{code}:{stelle}" for code, stelle in fund], ersatz=weg)


def bereit_pruefen(db, story, kriterien):
    """Vor `bereit_setzen` einer Story in einer freigegebenen Planung: Nach der Planfreigabe sieht kein anderes Tor eine nachgeplante Story."""
    import planung
    zeile = planung.planung_von(db, story["id"])
    if zeile is None or zeile["status"] != "freigegeben" or not gilt(db, zeile["id"]):
        return
    fund = story_luecken(story, kriterien)
    if fund:
        raise kern.Verweigert(fund[0][0], luecken=[f"{code}:{stelle}" for code, stelle in fund],
                              ersatz="Der T-UT oder T-PO setzt den Messplan mit eintrag_aendern (messplan: „vorschlag“ oder JSON), dann bereit_setzen.")


def ziehen_sperrt(db, planung_zeile, story):
    """Der Grund, aus dem `planung.ziehbar` eine bereite Story einer freigegebenen Planung nicht vergibt, sonst None. Nach der Planfreigabe macht eine Änderung
    (`eintrag_aendern` an `aendert`, ein neues Kriterium) den Messplan veraltet, und kein Tor liefe mehr; jede Lücke heißt hier `messplan_veraltet`. Der T-PO
    setzt ihn an der bereiten Story neu. Nach dem Ziehen gilt das nicht mehr: Dort setzt ihn niemand."""
    if story["status"] != "bereit":
        return None
    import backlog
    try:
        if not gilt(db, planung_zeile["id"]):
            return None
    except kern.Verweigert:
        return "messplan_daten_ungueltig"
    return "messplan_veraltet" if story_luecken(story, backlog._kriterien_aktuell(db, story["id"])) else None


def auftrag(db, kennung):
    """Der Satz im Auftrag an das Team; leer, wo das Tor nicht gilt. Wirft nicht an einem unlesbaren Schalter: Verweigern soll das Tor, der Takt läuft weiter."""
    try:
        if not gilt(db, kennung):
            return ""
    except kern.Verweigert:
        pass  # messplan_daten_ungueltig: das Tor verweigert, also gilt der Satz
    return ("Jede Story braucht einen Messplan: `eintrag_aendern` mit messplan „vorschlag“, sobald ihre Kriterien und `aendert` stehen, oder JSON mit stufen, neue_tests, "
            "kriterien und grund. Jedes Kriterium braucht mindestens einen Test; eine Abweichung vom Vorschlag braucht einen grund, die Weigerung nennt den Vorschlag. "
            "Ändern sich danach `aendert` oder ein Kriterium, setze ihn neu (messplan_veraltet). ")
