#!/usr/bin/env python3
"""S-744 (F-215): Prüfskript des SSH-Zugangs zum entfernten Messrechner. Läuft auf Main; nur es baut die Verbindung auf.

    ssh_pruefen.py zeile <datei.pub>                              Zeile für authorized_keys des Messkontos
    ssh_pruefen.py pruefen <kennung> <konto@adresse> <schlüssel>  Nachweis am Rechner

Der Host-Schlüssel kommt nur aus dem Modell (`messrechner` in model/abschnitte/messrechner.yaml: kennung, host_schluessel, host_fingerprint). Ohne passenden Eintrag baut das
Skript keine Verbindung auf. Es liest weder die SSH-Konfiguration noch known_hosts des Benutzers und nutzt keinen Agenten.

Geprüft wird am Rechner: ein freier Befehl, ein angehängter Befehl und die Anmeldung ohne Befehl werden abgewiesen; Pseudo-Terminal und Port-Weiterleitung
verweigert der Server; die Schlüsselzeile hat die feste Form; kein Lauf hat etwas zurückgelassen; die feste Prüfliste findet keine Zugangsdaten und keine
Daten aus laufzeit/ (S-754). S-1770 (F-359): Der Rechner hat seinen eigenen Schlüssel (dazu `<schlüssel>.pub` neben jeder Schlüsseldatei des Modells), die
Prüfliste Messrechner (Zeilen 1 bis 7) hat keinen Fund, und der Rechner erreicht Main nicht von sich aus. Die Ausgabe ist ein JSON-Objekt mit der Kennung des Rechners.
Rückgabewert 0 grün, 1 rot, 2 abgewiesen (keine Sitzung am Rechner). Zeigt der Server einen anderen Host-Schlüssel als das Modell, bricht ssh vor der
Anmeldung ab, und das Skript weist ab (`host_schluessel_abweichend`), ohne weitere Proben.
Checked by: plattformen/tests/test_messrechner.py."""
import base64
import binascii
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HIER = Path(__file__).resolve().parent
sys.path.insert(0, str(HIER))
import messrechner  # noqa: E402  (liegt daneben; auf den Rechner geht nur diese eine Datei)
sys.path.append(str(HIER.parent))
import modell_abschnitte  # noqa: E402  (S-780)

MODELL = HIER.parent.parent / "model"
ADRESSE = re.compile(r"[a-z_][a-z0-9_-]*@[A-Za-z0-9][A-Za-z0-9.:-]*")
GESAMTFRIST_S = 120  # S-784: der ganze Nachweis am Rechner
PROBE_FRIST_S = 30  # S-784: eine Probe (ein ssh-Aufruf)
# (id, Befehl): diese weist das Skript am Rechner selbst ab
ABWEISUNGEN = (("freier_befehl_abgewiesen", "id"),
               ("angehaengter_befehl_abgewiesen", "einrichtung_pruefen; id"),
               ("anmeldung_ohne_befehl_abgewiesen", None))
PTY_VERWEIGERT = "PTY allocation request failed"


class Abgewiesen(Exception):
    pass


def fingerprint(oeffentlich):
    """Wie `ssh-keygen -lf`: SHA256 über den Schlüssel, base64 ohne Füllzeichen."""
    try:
        roh = base64.b64decode(oeffentlich.split()[1], validate=True)
    except (IndexError, binascii.Error):
        raise Abgewiesen("host_schluessel_ungueltig") from None
    return "SHA256:" + base64.b64encode(hashlib.sha256(roh).digest()).decode().rstrip("=")


def eintrag(modell, kennung):
    """Der Rechner aus dem Modell, nur mit Host-Schlüssel und dazu passendem Fingerprint."""
    liste = (modell or {}).get("messrechner") or []
    funde = [e for e in liste if isinstance(e, dict) and e.get("kennung") == kennung] if isinstance(liste, list) else []
    if len(funde) != 1:
        raise Abgewiesen("rechner_nicht_im_modell")
    schluessel = str(funde[0].get("host_schluessel") or "").strip()
    if not re.fullmatch(messrechner.OEFFENTLICH, schluessel):
        raise Abgewiesen("host_schluessel_fehlt")
    if funde[0].get("host_fingerprint") != fingerprint(schluessel):
        raise Abgewiesen("host_fingerprint_abweichend")
    return funde[0]


def eigener_schluessel(modell, rechner, schluesseldatei, am_rechner):
    """S-1770 (F-359): (ok, Befund). Das Modell nennt je Messrechner eine eigene Schlüsseldatei, benutzt wird die des Rechners, und die feste Zeile am Rechner
    (`am_rechner` ist ihr Fingerprint) trägt genau deren öffentlichen Schlüssel (`<datei>.pub`), den kein anderer Messrechner trägt."""
    def datei(eintrag):
        wert = str(eintrag.get("schluesseldatei") or "")
        return os.path.normpath(os.path.expanduser(wert)) if wert else ""

    def oeffentlich(pfad):
        try:
            return fingerprint(Path(pfad + ".pub").read_text(encoding="utf-8"))
        except (OSError, ValueError, Abgewiesen):
            return None

    eigene = datei(rechner)
    andere = [datei(e) for e in modell["messrechner"] if e.get("kennung") != rechner["kennung"]]
    if not eigene:
        return False, "keine Schlüsseldatei im Modell"
    if eigene in andere:
        return False, "Schlüsseldatei steht bei mehreren Messrechnern"
    if os.path.normpath(os.path.expanduser(str(schluesseldatei))) != eigene:
        return False, "nicht die Schlüsseldatei dieses Messrechners"
    stand = oeffentlich(eigene)
    if stand is None or stand != am_rechner:
        return False, "die feste Zeile am Rechner trägt nicht diesen Schlüssel"
    fremde = [oeffentlich(a) for a in andere if a]
    if None in fremde or stand in fremde:
        return False, "Schlüssel nicht nachweislich verschieden von denen der anderen Messrechner"
    return True, "eigener Schlüssel"


def aufruf(known_hosts, alias, schluesseldatei):
    optionen = ["IdentitiesOnly=yes", "IdentityAgent=none", "BatchMode=yes", "StrictHostKeyChecking=yes", f"UserKnownHostsFile={known_hosts}",
                "GlobalKnownHostsFile=/dev/null", f"HostKeyAlias={alias}", "HostKeyAlgorithms=ssh-ed25519", "UpdateHostKeys=no", "ForwardAgent=no",
                "ConnectTimeout=20"]
    return ["ssh", "-F", "/dev/null", "-i", str(schluesseldatei), *[t for o in optionen for t in ("-o", o)]]


def _meldung(ausgabe):
    try:
        wert = json.loads(ausgabe.replace("\r\n", "\n"))
    except ValueError:
        return {}
    return wert if isinstance(wert, dict) else {}


def pruefen(modell, kennung, adresse, schluesseldatei, runner=subprocess.run, gesamtfrist_s=GESAMTFRIST_S, probe_frist_s=PROBE_FRIST_S, abbruch=None,
            uhr=time.monotonic):
    """S-784 (F-215, M2): Der Nachweis hat eine Gesamtfrist und je Probe eine kürzere Frist. Vor jeder Probe fragt `abbruch()` (STOP, Pacht) und prüft die
    Uhr; ein Grund beendet den Nachweis mit `Abgewiesen(grund)`, die Gesamtfrist mit `nachweis_frist`. Eine hängende Probe zählt als rot."""
    if not ADRESSE.fullmatch(adresse):
        raise Abgewiesen("adresse_ungueltig")
    rechner = eintrag(modell, kennung)
    skript_sha = hashlib.sha256((HIER / messrechner.SKRIPT).read_bytes()).hexdigest()
    proben = []

    def probe(name, ok, befund):
        proben.append({"id": name, "ok": bool(ok), "befund": befund})

    with tempfile.TemporaryDirectory(prefix="coase-ssh-") as ordner:
        known_hosts = Path(ordner) / "known_hosts"
        alias = "coase-" + kennung.lower()
        known_hosts.write_text(f"{alias} {rechner['host_schluessel'].strip()}\n", encoding="utf-8")
        grund = aufruf(known_hosts, alias, schluesseldatei)

        ende = uhr() + gesamtfrist_s

        def ssh(vorne, befehl):
            if abbruch is not None:
                weg = abbruch()
                if weg:
                    raise Abgewiesen(str(weg))
            rest = ende - uhr()
            if rest <= 0:
                raise Abgewiesen("nachweis_frist")
            argv = [*grund, *vorne, adresse, *([befehl] if befehl is not None else [])]
            try:
                lauf = runner(argv, capture_output=True, text=True, errors="replace", timeout=min(probe_frist_s, rest), stdin=subprocess.DEVNULL)
            except (OSError, subprocess.TimeoutExpired):
                return 255, "", "ssh nicht ausführbar oder ohne Antwort"
            if lauf.returncode == 255 and "Host key verification failed" in lauf.stderr:
                raise Abgewiesen("host_schluessel_abweichend")
            return lauf.returncode, lauf.stdout, lauf.stderr

        def gleich(meldung):
            return str(meldung.get("rechner", "")).casefold() == kennung.casefold()

        for name, befehl in ABWEISUNGEN:
            wert, aus, _ = ssh([], befehl)
            m = _meldung(aus)
            probe(name, wert == 2 and m.get("grund") == "unterbefehl_unbekannt" and gleich(m), f"Rückgabewert {wert}")
        # Ohne Pseudo-Terminal bricht ssh -tt selbst ab, der Befehl läuft nie an: Eine Ausgabe des Skripts hieße, die Sitzung ging weiter.
        wert, aus, fehler = ssh(["-tt"], "id")
        probe("pty_verweigert", wert == 255 and PTY_VERWEIGERT in fehler and not aus, f"Rückgabewert {wert}")
        wert, _, fehler = ssh(["-o", "ExitOnForwardFailure=yes", "-R", "0:localhost:22"], "id")
        probe("port_weiterleitung_verweigert", wert == 255 and "forwarding failed" in fehler, f"Rückgabewert {wert}")
        wert, aus, _ = ssh([], "einrichtung_pruefen")
        stand = _meldung(aus)
        probe("kennung_stimmt", wert in (0, 1) and gleich(stand), str(stand.get("rechner", "keine Antwort")))
        probe("skript_in_fester_fassung", stand.get("skript_sha256") == skript_sha, str(stand.get("skript_sha256", "keine Antwort")))
        zeilen = stand.get("ssh") or []
        probe("schluesselzeile_beschraenkt", len(zeilen) == 3 and all(z.get("ok") is True for z in zeilen),
              "; ".join(str(z.get("befund")) for z in zeilen) or "keine Angabe")
        probe("keine_laufreste", stand.get("ohne_laufreste") is True, json.dumps(stand.get("laufreste"), ensure_ascii=False))
        liste = stand.get("zugangsdaten") or []
        probe("keine_zugangsdaten", stand.get("ohne_zugangsdaten") is True and liste and all(z.get("ok") is True for z in liste),
              "; ".join(f"{z.get('id')}: {z.get('befund')}" for z in liste if z.get("ok") is not True) or ("keine" if liste else "keine Angabe"))
        probe("eigener_schluessel", *eigener_schluessel(modell, rechner, schluesseldatei, stand.get("schluessel_fingerprint")))
        punkte = stand.get("pruefliste") or []
        funde = [f"Zeile {z.get('zeile')} {f.get('art')}: {f.get('fundstelle')}" for z in punkte for f in z.get("funde") or []]
        funde += [f"nicht erlaubt: {p}" for p in stand.get("nicht_erlaubt") or []]
        vollstaendig = [z.get("zeile") for z in punkte] == [zeile for zeile, _ in messrechner.PRUEFLISTE] and stand.get("nicht_erlaubt") == []
        probe("pruefliste_ohne_funde", vollstaendig and all(z.get("ok") is True for z in punkte),
              "; ".join(funde) or ("keine" if vollstaendig else "keine Angabe"))
        main_weg = stand.get("main") or {}
        probe("main_nicht_erreichbar", main_weg.get("ok") is True, str(main_weg.get("befund", "keine Angabe")))
    return {"rechner": kennung, "host_fingerprint": rechner["host_fingerprint"], "skript_sha256": skript_sha,
            "pruefliste": stand.get("pruefliste"), "nicht_erlaubt": stand.get("nicht_erlaubt"),
            "nicht_geprueft": stand.get("nicht_geprueft"),
            "pruefskript_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "zeit": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
            "einrichtung": stand.get("ergebnis"), "proben": proben, "ergebnis": "gruen" if all(p["ok"] for p in proben) else "rot"}


def main(argv=None, modell=None, aus=None, runner=subprocess.run):
    argv = sys.argv[1:] if argv is None else argv
    aus = aus or sys.stdout
    try:
        if len(argv) == 2 and argv[0] == "zeile":
            aus.write(messrechner.schluesselzeile(Path(argv[1]).read_text(encoding="utf-8")) + "\n")
            return 0
        if len(argv) != 4 or argv[0] != "pruefen":
            raise Abgewiesen("aufruf_unbekannt")
        if modell is None:
            modell = {"messrechner": modell_abschnitte.abschnitt(MODELL, "messrechner")}
        ergebnis = pruefen(modell, *argv[1:], runner=runner)
    except (Abgewiesen, ValueError, OSError) as fehler:
        aus.write(json.dumps({"ergebnis": "abgewiesen", "grund": str(fehler)}, ensure_ascii=False) + "\n")
        return 2
    aus.write(json.dumps(ergebnis, ensure_ascii=False, indent=1) + "\n")
    return 0 if ergebnis["ergebnis"] == "gruen" else 1


if __name__ == "__main__":
    sys.exit(main())
