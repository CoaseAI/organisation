"""Bedarf einer Story aus ihrem Pflichtfeld `aendert` (S-463; G-53 Teil, Z-38 A-k10). Nur lesend.

Ein Pfad, den Profil oder Guard eines T-UT des Teams nicht schreiben lassen, ergibt einen Bedarf an Rechten. Ein Pfad, der eine Pfadregel aus
`platforms.fachreviews` trifft, ergibt einen Bedarf an Fachreviewern (für G-14). Die Angaben des Teams (`eintraege.faehigkeiten`, `voraussetzungen`) werden
dagegen geprüft und nie übernommen: Was sie nicht decken, steht als Lücke in der Lückenliste. Ein Bedarf an Rechten gilt nie durch eine Angabe als gedeckt.
Nicht hier: argv der Prüfbefehle und Kandidatenliste (G-53 Rest), Vorbereitungsschritte (S-464).
Checked by: tests/test_bedarf_aendert.py.
"""
import fnmatch
import posixpath
import re

import kern
import profile

KEINE = "keine"
TRENNER = re.compile(r"[\n;,]")
KENNUNG = re.compile(r"[A-Z]{1,3}-[1-9][0-9]*(?::[a-z][a-z0-9_]*)?")
TESTKNOTEN = re.compile(r"\S+\.py(?:::\S+)+|::\S+|test_\w+(?:\[\w+\])?")
CODE = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)+")
JOKER = re.compile(r"[*?\[]")


def _art(wert):
    if re.search(r"\s", wert):
        return "unklar"
    if KENNUNG.fullmatch(wert):
        return "kennung"
    if TESTKNOTEN.fullmatch(wert):
        return "testknoten"
    if re.fullmatch(r"[a-z_]+\.[a-z_]+", wert) and wert.split(".")[0] in profile.PLATTFORMEN:
        return "verb"
    if "/" in wert or "." in wert or JOKER.search(wert):
        return "pfad"
    return "code" if CODE.fullmatch(wert) else "unklar"


def _teile(text):
    return [t for t in (t.strip() for t in TRENNER.split(text.replace("`", ""))) if t]


def leer(text):
    """Steht keine Angabe da? „keine“ ist eine, bloße Trenner sind keine."""
    return not _teile(text)


def zerlegen(text):
    """[{art, wert}] je Angabe, art pfad, testknoten, verb, code, kennung oder unklar. Getrennt wird an Zeilenumbruch, `;` und `,`; Backticks fallen weg.
    „keine“ und ein leerer Text ergeben []."""
    teile = _teile(text)
    if teile in ([], [KEINE]):
        return []
    return [{"art": _art(t), "wert": t} for t in teile]


PROBEDATEI = "probe_s1211.txt"


def pfad_muster(pfad):
    """`x/` gilt als `x/*`."""
    return pfad + "*" if pfad.endswith("/") else pfad


def probepfad(pfad):
    """Der Pfad, mit dem die Schreibrechte geprüft werden (OPL-272): Eine Datei prüft sich selbst. Ein Ordner (`x/`) oder der ganze Baum (`.`, `*`) wird mit einer
    gültigen Probedatei im Ordner geprüft, nie mit dem Stern: Die Namenssperre des Guards verweigert ihn."""
    if pfad.endswith("/"):
        return pfad + PROBEDATEI
    if normal(pfad) == "*":
        return PROBEDATEI
    return pfad


def trifft(pfad, muster):
    """Trifft die Angabe das Muster einer Pfadregel (`fnmatchcase` wie `fachreview.regeln`)? Nennt sie einen Ordner oder trägt sie selbst einen Joker, genügt,
    dass sie hineinreichen kann: Im Zweifel besteht der Bedarf."""
    pfad = pfad_muster(pfad)
    if fnmatch.fnmatchcase(pfad, muster) or muster.startswith(pfad.rstrip("/") + "/"):
        return True
    if not JOKER.search(pfad):
        return False
    a, b = JOKER.split(pfad)[0], JOKER.split(muster)[0]
    return a.startswith(b) or b.startswith(a)


def normal(pfad):
    """Der Pfad für den Vergleich: `\\` als `/`, ohne `./`, doppelte `/` und auflösbare `..` (wie der Guard). Der ganze Arbeitsbaum (`.`) gilt als `*`."""
    text = pfad.replace("\\", "/")
    kurz = posixpath.normpath(text)
    if kurz == ".":
        return "*"
    return kurz + "/" if text.endswith("/") and not kurz.endswith("/") else kurz


def regel_trifft(pfad, regel):
    """Trifft der Pfad eine Pfadregel, mit oder ohne vorangestelltes Produkt? Das Produkt allein ist sein ganzer Baum."""
    ganz = normal(pfad)
    ohne = "*" if ganz.rstrip("/") == regel["produkt"] else ganz.removeprefix(regel["produkt"] + "/")
    return any(trifft(p, muster) for p in {ganz, ohne} for muster in regel["pfade"])


def produktregeln(story, m):
    """Die Fachreview-Regeln der Produkte des Teams; ohne Produkte am Team alle."""
    import fachreview  # fachreview importiert über integration planung, und planung dieses Modul
    produkte = m["teams"].get(story["team"] or "", {}).get("produkte") or []
    return [r for r in fachreview.regeln(m).values() if not produkte or r["produkt"] in produkte]


def pfade(story):
    """Die Pfade aus `aendert`; ein Testknoten `datei.py::…` ändert seine Datei. Ein einzelnes Wort, das wie ein Verb, ein Code oder nach nichts aussieht
    (`freigabe.py`, `src_neu`, `Makefile`), kann eine Datei oder ein Ordner sein: Im Zweifel zählt es als Pfad. Nur Prosa und Kennungen sind nie einer."""
    gefunden = []
    for angabe in zerlegen(story["aendert"]):
        wert = angabe["wert"]
        if angabe["art"] == "testknoten":
            wert = re.split(r"::|\[", wert)[0]
        if angabe["art"] != "kennung" and wert not in ("", KEINE) and not re.search(r"\s", wert):
            gefunden.append(wert)
    return list(dict.fromkeys(gefunden))


def umsetzer(story, m):
    """Die aktiven T-UT des Teams."""
    return [a for a in m["teams"].get(story["team"] or "", {}).get("umsetzung") or [] if a in m["agents"] and m["agents"][a].get("status") != "archiviert"]


def bauende(story, m):
    """Die Rollen, gegen die abgeglichen wird: der eingetragene `bauend` der Story, ohne Eintrag alle T-UT des Teams. Wer eingetragen ist, aber kein aktiver T-UT
    des Teams ist, deckt nichts ([]). Das Feld und das Verb `story besetzen` bringt S-459; bis dahin ist nie jemand eingetragen."""
    bauend = (story["bauend"] if "bauend" in story.keys() else "") or ""
    alle = umsetzer(story, m)
    return [a for a in alle if a == bauend] if bauend else alle


def darf_schreiben(agent, story_id, pfad, produkte, m):
    """Lassen Profil und Guard diesen T-UT den Pfad im Arbeitsbaum der Story schreiben? Absolut, mit `~` oder `..` ist er außerhalb. Alles Unerwartete heißt
    nein (fail-closed)."""
    import guard  # der Guard ist ein Hook; hier zählt nur seine Prüfung, sie schreibt nichts
    if pfad.startswith(("/", "~", "\\")) or ".." in re.split(r"[/\\]", pfad):
        return False
    name = kern.profil_von(m["agents"][agent], m)
    if name not in profile.PROFILE or not {"Write", "Edit"} <= set(profile.PROFILE[name]["eingebaut"]):
        return False
    try:
        pruefung = guard.Pruefung({**m["agents"][agent], "id": agent}, m, None)
        pruefung.story_vorgabe = story_id
        for produkt in produkte or ["produkt"]:
            pruefung.werkzeug("Write", {"file_path": f"werkstatt/{story_id}/{produkt}/{probepfad(pfad)}"})
    except Exception:
        return False
    return True


def bedarf(story, m):
    """Der Bedarf der Story aus `aendert`: [{art: recht | fachreviewer | unklar, wert, …}]. `unklar` ist nie „kein Bedarf“."""
    produkte = m["teams"].get(story["team"] or "", {}).get("produkte") or []
    ergebnis = [{"art": "unklar", "wert": a["wert"]} for a in zerlegen(story["aendert"]) if a["art"] == "unklar"]
    agenten = bauende(story, m)
    for pfad in pfade(story):
        ohne = [a for a in agenten if not darf_schreiben(a, story["id"], pfad, produkte, m)]
        if ohne or not agenten:
            ergebnis.append({"art": "recht", "wert": pfad, "agenten": ohne})
        for regel in produktregeln(story, m):
            if regel_trifft(pfad, regel):
                ergebnis.append({"art": "fachreviewer", "wert": pfad, "regel": regel["id"], "faehigkeit": regel["faehigkeit"]})
    return ergebnis


def _gedeckt(eintrag, story, m):
    """Deckt die Angabe des Teams den Bedarf? Nur ein Fachreviewer: Das Team nennt die Fähigkeit, und jemand im Team hat sie wirklich."""
    import fachreview  # spät wie in `bedarf`
    if eintrag["art"] != "fachreviewer":
        return False
    genannt = {a["wert"] for a in zerlegen(story["faehigkeiten"])}
    return eintrag["faehigkeit"] in genannt and bool(fachreview.faehige(story["team"], eintrag["faehigkeit"], m))


def luecken(story, m):
    """Der abgeleitete Bedarf, den die Angaben des Teams nicht decken, je Zeile mit der Story."""
    return [{"story": story["id"], **b} for b in bedarf(story, m) if not _gedeckt(b, story, m)]


def lueckenliste(db, planung_id, m):
    """Die Lückenliste einer Planung: die Lücken jeder Story, die nicht am Ende ist."""
    import planung  # planung ruft dieses Modul
    stories = planung._stories(db, [f["id"] for f in planung._features(db, planung_id)])
    return [z for s in stories if s["status"] not in planung.ENDE for z in luecken(s, m)]
