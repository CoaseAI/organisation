#!/usr/bin/env python3
"""Geteiltes Register k11-widerruf (S-478, Z-38 A-k11, E-10 Option A): je Story ein Teil `k11-widerruf.d/S-<n>.yaml`. Das Register ist die Vereinigung der
Teile, sortiert nach der Nummer der Story; sie wird bei jedem Lesen gerechnet und nirgends gespeichert. U15b: Eine Story des Umzugs ohne S-Nummer hat ihren
Teil `U<n><Buchstaben>.yaml` (etwa `internes Dokument`, höchstens drei Kleinbuchstaben); die U-Teile stehen vor allen S-Teilen. O168: Eine Story des Betriebs auf
Main (Ticket OPL-<n>) hat ihren Teil `O<n>.yaml`, nach den U- und vor den S-Teilen. So schreiben zwei Stories auch auf zwei Zweigen nie
dieselbe Datei. `k11-widerruf.yaml` trägt nur das Schema. Ein Teil hat die Listen `eintraege` (Pflicht), `ausgenommen` (Kettentypen ohne widerrufbare
Handlung) und `unaufgeloest` (R-start3: unaufgelöste Stellen ohne widerrufbare Handlung, je {stelle, grund, quelle}).

`pruefen` verweigert abweichende Doppelregister: eine Liste in `k11-widerruf.yaml`, die nicht genau die Vereinigung ist (`register_weicht_ab`), eine Handlung
in zwei Einträgen (`handlung_doppelt`), einen Eintrag, dessen `quelle` eine andere Story nennt als sein Teil (`quelle_fremd`), einen doppelten Schlüssel
(`schluessel_doppelt`) und eine fremde Datei neben den Teilen (`teil_unbekannt`). `eintragen` hängt unter einer exklusiven Sperre auf dem Ordner der Teile an
und schreibt den Teil als Ganzes; parallele Schreiber im selben Arbeitsbaum verlieren nichts. Zwischen Arbeitsbäumen wirkt die Sperre nicht; dort trennt die
Datei je Story, und dieselbe Handlung auf zwei Zweigen verweigert `pruefen` nach dem Zusammenführen.

Build-time, kein Teil der Plattform. Braucht yaml, kein Netz. Checked by: internes Dokument."""
import argparse
import contextlib
import fcntl
import json
import os
import re
import sys
import tempfile
from pathlib import Path

REGISTER = "operator/werkzeuge/k11-widerruf.yaml"
TEILE = "operator/werkzeuge/k11-widerruf.d"
# U15b: auch Stories des Umzugs ohne S-Nummer (U<n> mit Kleinbuchstaben, etwa U15b) haben einen Teil; sie stehen vor allen S-Teilen.
# O166s: ebenso Stories aus der Liste der offenen Punkte (O<n> mit Kleinbuchstaben, etwa O166s); sie stehen nach den U-Teilen und vor allen S-Teilen.
STORY = re.compile(r"S-([1-9][0-9]{0,8})|U([1-9][0-9]{0,3})([a-z]{0,3})(?![A-Za-z0-9])|O([1-9][0-9]{0,3})([a-z]{0,3})(?![A-Za-z0-9])")
FELDER = ("handlung", "widerruf", "quelle")
LISTEN = ("eintraege", "ausgenommen", "unaufgeloest")
STELLE_FELDER = ("stelle", "grund", "quelle")  # R-start3: unaufgelöste Stelle ohne widerrufbare Handlung, je Teil der Story, die sie eingeführt hat


class RegisterFehler(ValueError):
    """Benannter Grund, aus dem ein Register nicht gelesen oder nicht geschrieben wird."""


def _lesen(datei):
    import yaml
    try:
        text = Path(datei).read_text(encoding="utf-8")
        daten, knoten = yaml.safe_load(text), yaml.compose(text, Loader=yaml.SafeLoader)
    except (OSError, ValueError, yaml.YAMLError):
        raise RegisterFehler("register_unlesbar") from None
    if not isinstance(daten, dict):
        raise RegisterFehler("register_unlesbar")
    schluessel = [k.value for k, _ in knoten.value]
    if len(schluessel) != len(set(map(str, schluessel))):  # safe_load nähme still den letzten
        raise RegisterFehler("schluessel_doppelt")
    for name in LISTEN:
        liste = daten.get(name, [])
        if not isinstance(liste, list) or not all(isinstance(e, dict) for e in liste):
            raise RegisterFehler("register_unlesbar")
    return daten


def teile(wurzel):
    """{Story: Inhalt ihres Teils}, sortiert nach der Nummer der Story."""
    gefunden = {}
    try:
        dateien = sorted((Path(wurzel) / TEILE).iterdir())
    except OSError:
        raise RegisterFehler("teile_fehlen") from None
    for datei in dateien:
        if datei.name.startswith(".neu-"):  # Rest eines abgebrochenen Schreibens, nie gültig
            continue
        story = datei.name.removesuffix(".yaml")
        if story == datei.name or not STORY.fullmatch(story):
            raise RegisterFehler(f"teil_unbekannt:{datei.name}")
        gefunden[story] = _lesen(datei)
        if "eintraege" not in gefunden[story]:
            raise RegisterFehler("register_unlesbar")
    return dict(sorted(gefunden.items(), key=lambda paar: _reihenfolge(paar[0])))


def _reihenfolge(story):
    """U-Teile (U15b) zuerst nach Nummer und Buchstaben, dann die O-Teile (O166s) ebenso, danach die S-Teile nach ihrer Nummer; so bleibt ein neuer S-Teil
    mit hoher Nummer der letzte."""
    treffer = STORY.fullmatch(story)
    if treffer.group(1):
        return (2, int(treffer.group(1)), "")
    if treffer.group(4):
        return (1, int(treffer.group(4)), treffer.group(5))
    return (0, int(treffer.group(2)), treffer.group(3))


def vereinigung(gelesen):
    """{eintraege, ausgenommen, unaufgeloest} aus allen Teilen; verweigert doppelte Handlungen, doppelte Stellen und fremde Quellen. R-start3: Ein Eintrag
    in `unaufgeloest` hat `stelle`, `grund` und `quelle` (nicht leer), seine Quelle nennt die Story des Teils, und jede Stelle steht nur einmal."""
    ganz, gesehen, stellen = {name: [] for name in LISTEN}, set(), set()
    for story, daten in gelesen.items():
        if set(daten) - set(LISTEN):
            raise RegisterFehler(f"feld_unbekannt:{story}")
        for eintrag in daten.get("unaufgeloest", []):
            if not all(isinstance(eintrag.get(f), str) and eintrag[f].strip() for f in STELLE_FELDER):
                raise RegisterFehler(f"eintrag_unvollstaendig:{story}")
            if STORY.match(eintrag["quelle"]) is None or STORY.match(eintrag["quelle"]).group() != story:
                raise RegisterFehler(f"quelle_fremd:{story}")
            if eintrag["stelle"] in stellen:
                raise RegisterFehler(f"stelle_doppelt:{story}:{eintrag['stelle']}")
            stellen.add(eintrag["stelle"])
            ganz["unaufgeloest"].append(eintrag)
        for name in ("eintraege", "ausgenommen"):
            for eintrag in daten.get(name, []):
                handlung = eintrag.get("handlung")
                if not isinstance(handlung, str) or not handlung.strip():
                    raise RegisterFehler(f"eintrag_unvollstaendig:{story}")
                handlung = " ".join(handlung.split())
                if handlung in gesehen:
                    raise RegisterFehler(f"handlung_doppelt:{story}:{handlung}")
                gesehen.add(handlung)
                if name == "eintraege":
                    if not all(isinstance(eintrag.get(f), str) and eintrag[f].strip() for f in FELDER):
                        raise RegisterFehler(f"eintrag_unvollstaendig:{story}")
                    if STORY.match(eintrag["quelle"]) is None or STORY.match(eintrag["quelle"]).group() != story:
                        raise RegisterFehler(f"quelle_fremd:{story}")
                ganz[name].append(eintrag)
    return ganz


def _abgleich(wurzel):
    ganz, daten = vereinigung(teile(wurzel)), _lesen(Path(wurzel) / REGISTER)
    if any(name in daten for name in LISTEN) and any(daten.get(name, []) != ganz[name] for name in LISTEN):
        raise RegisterFehler("register_weicht_ab")
    return {**daten, **ganz}


def pruefen(wurzel):
    """Das Register: das Schema und die gerechnete Vereinigung der Teile, wenn kein Doppelregister abweicht; sonst RegisterFehler. Schreibt nichts."""
    with _sperre(wurzel, fcntl.LOCK_SH):
        return _abgleich(wurzel)


@contextlib.contextmanager
def _sperre(wurzel, art=fcntl.LOCK_EX):
    """Sperre auf dem Ordner selbst: keine Sperrdatei, die der Arbeitsbaum als unverfolgt zeigt. Lesen und Schreiben sehen nie einen halben Stand."""
    try:
        griff = os.open(Path(wurzel) / TEILE, os.O_RDONLY)
    except OSError:
        raise RegisterFehler("teile_fehlen") from None
    try:
        fcntl.flock(griff, art)
        yield
    finally:
        os.close(griff)


def _ersetzen(ziel, text, ordner):
    griff, neu = tempfile.mkstemp(dir=ordner, prefix=".neu-")
    try:
        with os.fdopen(griff, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(neu, 0o644)
        os.replace(neu, ziel)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(neu)
        raise


def _text(daten):
    import yaml
    return yaml.safe_dump({k: v for k, v in daten.items() if v or k == "eintraege"}, allow_unicode=True, sort_keys=False, width=200)


def eintragen(wurzel, story, eintrag):
    """Hängt einen Eintrag an den Teil der Story; keine andere Datei ändert sich. Verweigert vor dem Schreiben, was `pruefen` verweigern würde."""
    if not isinstance(story, str) or not STORY.fullmatch(story):
        raise RegisterFehler("story_ungueltig")
    if not isinstance(eintrag, dict) or set(eintrag) != set(FELDER):
        raise RegisterFehler(f"eintrag_unvollstaendig:{story}")
    with _sperre(wurzel):
        _abgleich(wurzel)
        gelesen = teile(wurzel)
        teil = gelesen.get(story, {"eintraege": []})
        gelesen[story] = {**teil, "eintraege": [*teil["eintraege"], dict(eintrag)]}
        vereinigung(gelesen)
        _ersetzen(Path(wurzel) / TEILE / f"{story}.yaml", _text(gelesen[story]), Path(wurzel) / TEILE)
    return dict(eintrag)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    unter = p.add_subparsers(dest="befehl", required=True)
    for name, felder in (("pruefen", ()), ("eintragen", ("story", *FELDER))):
        t = unter.add_parser(name)
        for feld in ("repo", *felder):
            t.add_argument(f"--{feld}", required=True)
    a = p.parse_args(argv)
    try:
        if a.befehl == "eintragen":
            antwort = eintragen(a.repo, a.story, {f: getattr(a, f) for f in FELDER})
        else:
            antwort = pruefen(a.repo)
    except (RegisterFehler, OSError) as fehler:
        print(f"REFUSED {fehler}", file=sys.stderr)
        return 1
    print(json.dumps(antwort, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
