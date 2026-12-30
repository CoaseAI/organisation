"""Übertragung und Fernlauf auf dem entfernten Messrechner (S-754, F-215): die Seite von Main. Nur er baut die Verbindung auf.

Hinüber gehen je Messlauf genau drei Teile auf der Standardeingabe einer SSH-Sitzung mit dem Befehl `messen`: eine Kopfzeile mit den Feldern
`messrechner.KOPF_FELDER` (Prüfbefehl, Zeitlimit, Image-Digest, die beiden Längen), das Image (`docker save` des Digests aus dem Modell) und das Archiv des
Commits (`git archive`). Keine Datei von `laufzeit/`, kein Git-Verzeichnis, kein Schlüssel; ssh liest keine Konfiguration (`-F /dev/null`), leitet nichts weiter
und bekommt aus der Umgebung nur PATH. Was gesendet wird, steht vorher je Lauf im Protokoll (`protokollieren`).

U18: Vorher fragt Main mit `einrichtung_pruefen` nach den Images des Rechners (`images_am_rechner`, `reste.images`). Hat er den Pin schon, gehen nur
Kopfzeile (`image_bytes` 0, `image_vorhanden` true) und Archiv hinüber, und der Rechner prüft sein lokales Image selbst.

U12b: Ohne Docker auf der Firmenseite (`container_lauf.docker_auf_diesem_rechner`: linux, wsl, unbekannte Betriebsart) geht nie ein Image hinüber und es
läuft kein `docker`. Fehlt der Pin in der Liste des Rechners, endet der Lauf ohne Sitzung als `image_nicht_am_rechner` (`OHNE_IMAGE`); ist die Liste unbekannt,
geht der Lauf ohne Image hinüber, und der Rechner prüft Image-ID und Architektur gegen den Pin (`messrechner._image_am_rechner`, sonst `image_nicht_bereit`
oder `architektur_abweichend`). Unter macos bleibt es bei U18.

S-743: Während der Sitzung meldet der Rechner Lebenszeichen auf der Fehlerausgabe (`messrechner.HERZSCHLAG`), nur über diese von Main geöffnete Sitzung.
`mit_herzschlag` beendet sie als `messrechner_weg`, wenn länger als das Intervall aus dem Modell keines kommt oder die Verbindung abreißt.

Die Vergabe (wann ein Lauf an welchen Rechner geht) liegt nicht hier, sondern in `messlauf` (Pacht). Checked by: plattformen/tests/test_fern_lauf.py,
plattformen/tests/test_messpacht.py."""
import base64
import functools
import hashlib
import importlib.util
import json
import os
import re
import selectors
import shutil
import subprocess
import tarfile
import tempfile
import time
import zlib
from pathlib import Path

import container_lauf

HIER = Path(__file__).resolve().parent
BEFEHL = "messen"  # das Einzige, was auf der Befehlszeile hinübergeht
# Gründe, die kein Urteil über den Commit sind (dazu die von `container_lauf`)
OHNE_ERGEBNIS = ("rechner_nicht_im_modell", "host_schluessel_fehlt", "host_schluessel_ungueltig", "host_fingerprint_abweichend", "host_schluessel_abweichend",
                 "adresse_ungueltig", "archiv_unzulaessig", "image_nicht_bereit", "rechner_nicht_erreichbar", "fern_abgewiesen", "uebertragung_abweichend",
                 "laufreste", "messrechner_weg", "rueckmeldung_feld_fehlt", "fern_zeitlimit", "port_nur_linux_pruefort", "image_nicht_am_rechner")
# U12b: Ohne Docker auf der Firmenseite (`container_lauf.docker_auf_diesem_rechner`, linux, wsl, unbekannt) geht nie ein Image hinüber. Nennt der Rechner seine
# Images (`images_am_rechner`) und fehlt der Pin darin, endet der Lauf ohne Sitzung mit diesem Grund (kein Urteil), statt an `docker save` zu scheitern.
OHNE_IMAGE = "image_nicht_am_rechner"
# U3bb (Festlegung 1): Nur ein Eintrag in `linux_pruefort` darf `port` tragen. Ein Messrechner mit dem Feld wird abgewiesen, ohne Sitzung (kein Urteil).
PORT_NUR_LINUX = "port_nur_linux_pruefort"
WEG = "messrechner_weg"  # S-743: kein Lebenszeichen mehr oder Verbindung abgerissen
FRIST = "fern_zeitlimit"  # S-783: die Uhr von Main ist abgelaufen (Übertragung, Laden, Sitzung); `zeitlimit` nennt nur die Meldung des Messausführers
# S-743: ohne eines dieser Felder ist es keine Rückmeldung, auch kein Rot
ANTWORT_FELDER = ("rechner", "skript_sha256", "commit", "image_digest", "empfangen", "exit_container", "meldung", "aufraeumen")
AUSGABE_MAX = 4 * 1024 * 1024


class Abgebrochen(Exception):
    """Die Sitzung wurde von hier beendet; der Text ist der Grund (`messrechner_weg`, `stop`, `abgeloest`)."""


def mit_herzschlag(argv, herzschlag_s, abbruch=None, stdin=None, env=None, timeout=None, popen=subprocess.Popen, **_):
    """S-743: die SSH-Sitzung unter Aufsicht. Liefert wie `subprocess.run` ein `CompletedProcess`. Nur eine Zeile `messrechner.HERZSCHLAG` auf der
    Fehlerausgabe zählt als Lebenszeichen; die Uhr beginnt mit der Sitzung. Bleibt es länger als `herzschlag_s` aus oder endet ssh mit 255 (Verbindung),
    ist der Rechner weg. `abbruch()` nennt `stop` oder `abgeloest`, `timeout` ist die Frist der Pacht. In jedem dieser Fälle wird ssh beendet."""
    marke = pruefskript().messrechner.HERZSCHLAG.encode()
    prozess = popen(argv, stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, start_new_session=True)
    try:
        beginn = letzter = time.monotonic()
        aus, fehler, rest = bytearray(), bytearray(), b""
        with selectors.DefaultSelector() as wahl:
            wahl.register(prozess.stdout, selectors.EVENT_READ, "aus")
            wahl.register(prozess.stderr, selectors.EVENT_READ, "fehler")
            while wahl.get_map():
                for schluessel, _ in wahl.select(timeout=0.2):
                    stueck = os.read(schluessel.fileobj.fileno(), 1 << 16)
                    if not stueck:
                        wahl.unregister(schluessel.fileobj)
                    elif schluessel.data == "aus":
                        if len(aus) <= AUSGABE_MAX:
                            aus += stueck
                    else:
                        *zeilen, rest = (rest + stueck).split(b"\n")
                        rest = rest[-4096:]
                        for zeile in zeilen:
                            if zeile.strip() == marke:
                                letzter = time.monotonic()
                            else:
                                fehler = (fehler + zeile + b"\n")[-65536:]
                jetzt = time.monotonic()
                grund = abbruch() if abbruch else None
                if grund:
                    raise Abgebrochen(grund)
                if timeout is not None and jetzt - beginn > timeout:
                    raise subprocess.TimeoutExpired(argv, timeout)
                if jetzt - letzter > herzschlag_s:
                    raise Abgebrochen(WEG)
        try:
            code = prozess.wait(timeout=max(1, herzschlag_s))
        except subprocess.TimeoutExpired:
            raise Abgebrochen(WEG) from None
        fehlertext = bytes(fehler + rest).decode("utf-8", errors="replace")
        if code == 255 and "Host key verification failed" not in fehlertext:
            raise Abgebrochen(WEG)
        return subprocess.CompletedProcess(argv, code, bytes(aus).decode("utf-8", errors="replace"), fehlertext)
    finally:
        if prozess.poll() is None:
            prozess.kill()
            prozess.wait()
        prozess.stdout.close()
        prozess.stderr.close()


@functools.cache
def pruefskript():
    """`messrechner/ssh_pruefen.py` (Host-Schlüssel aus dem Modell und ssh-Aufruf, S-744), erst beim Fernlauf geladen: Wer `messlauf` lädt, braucht den
    Unterordner nicht. Sein Attribut `messrechner` ist das Skript des Rechners."""
    spec = importlib.util.spec_from_file_location("ssh_pruefen", HIER / "messrechner" / "ssh_pruefen.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def _teil(art, datei):
    summe = hashlib.sha256()
    with open(datei, "rb") as strom:
        for stueck in iter(lambda: strom.read(1 << 20), b""):
            summe.update(stueck)
    return {"art": art, "bytes": os.path.getsize(datei), "sha256": summe.hexdigest()}


def archiv_pruefen(archiv, commit):
    """Nur das Archiv genau dieses Commits, ohne Git-Verzeichnis und ohne `laufzeit/` an der Wurzel."""
    with tarfile.open(archiv, mode="r:") as tar:
        if tar.pax_headers.get("comment") != commit:
            raise container_lauf.Abgewiesen("archiv_unzulaessig")
        for name in tar.getnames():
            teile = Path(name).parts
            if ".git" in teile or teile[:1] == ("laufzeit",):
                raise container_lauf.Abgewiesen("archiv_unzulaessig")


def _image_speichern(eintrag, ziel, runner):
    if container_lauf.image_id(runner, eintrag) != eintrag["digest"]:
        raise container_lauf.Abgewiesen("image_nicht_bereit")
    if container_lauf.image_architektur(runner, eintrag) != eintrag["architektur"]:  # S-774: ein falsch gepinntes Image geht nicht hinüber
        raise container_lauf.Abgewiesen("architektur_abweichend")
    fertig = runner(["docker", "--context", container_lauf.KONTEXT, "save", "-o", str(ziel), eintrag["digest"]], capture_output=True, text=True,
                    stdin=subprocess.DEVNULL, timeout=600)
    if fertig.returncode != 0:
        raise container_lauf.Abgewiesen("image_nicht_bereit")


def _antwort_pruefen(antwort, kennung, commit, eintrag, teile):
    """None oder der Grund, aus dem die Rückmeldung abgewiesen wird. U18: Weist der Rechner ab, weil sein lokales Image nicht genau den Pin trägt
    (`image_nicht_bereit`), bleibt es dieser Grund."""
    if antwort.get("ergebnis") == "abgewiesen":
        return antwort["grund"] if antwort.get("grund") in ("architektur_abweichend", "image_nicht_bereit") else "fern_abgewiesen"
    if any(feld not in antwort for feld in ANTWORT_FELDER):
        return "rueckmeldung_feld_fehlt"
    if str(antwort.get("rechner", "")).casefold() != kennung.casefold():
        return "rechner_unbekannt"
    if antwort.get("skript_sha256") != hashlib.sha256((HIER / "messrechner" / pruefskript().messrechner.SKRIPT).read_bytes()).hexdigest():
        return "skript_pruefsumme_falsch"
    if antwort.get("commit") != commit:
        return "commit_abweichend"
    if antwort.get("architektur") != eintrag["architektur"]:  # S-774: der Rechner ist nicht, was das Modell von ihm sagt
        return "architektur_abweichend"
    empfangen = antwort.get("empfangen")
    gesendet = {f"{t['art']}_{feld}": t[feld] for t in teile if t["art"] != "kopf" for feld in ("bytes", "sha256")}
    if empfangen != gesendet:
        return "uebertragung_abweichend"
    grund = container_lauf.meldung_pruefen(antwort.get("meldung"), eintrag, antwort.get("image_digest"))
    if grund:
        return grund
    if (antwort.get("aufraeumen") or {}).get("ergebnis") != "gruen":
        return "laufreste"
    return None


JUNIT_MAX = 20_000_000  # S-888: wie `prueflauf.JUNIT_MAX`


def _junit_entpacken(text):
    """S-888: die JUnit-XML aus `junit_zlib_base64` der Rückmeldung (zlib, base64), b'' bei jedem Zweifel (kein Text, kein gültiges base64 oder zlib, über
    JUNIT_MAX entpackt). Was hier ankommt, ist Selbstauskunft des Rechners; gezählt wird erst nach `zaehlung.junit_zahlen` der Plattform."""
    if not isinstance(text, str) or not text:
        return b""
    try:
        roh = base64.b64decode(text.encode("ascii"), validate=True)
        entpacker = zlib.decompressobj()
        daten = entpacker.decompress(roh, JUNIT_MAX + 1)
        return daten if len(daten) <= JUNIT_MAX and entpacker.eof else b""
    except (ValueError, zlib.error):
        return b""


_UEBERSPRUNGEN_GRUND = re.compile(r"^uebersprungen: (.+?): (.*)$", re.MULTILINE)


def uebersprungene_gruende(ausgabe):
    """S-912 (k2): Testname und Skip-Grund je übersprungenem Test aus den Zeilen des Sammlers, sortiert, doppelte entfallen; nur Auskunft zur Abweisung."""
    if not isinstance(ausgabe, str):
        return []
    return [{"test": t, "grund": g.strip()} for t, g in sorted(set(_UEBERSPRUNGEN_GRUND.findall(ausgabe)))]


def _abweisung_belege(antwort, grund):
    """S-912 (k2): Was bei einer Abweisung der Rückmeldung zur Ursachensuche bleibt: Ausgabe, JUnit (nur gültig entpackt), bei `uebersprungene_tests` Testnamen und
    Skip-Gründe. Selbstauskunft des Rechners, nur Auskunft; das Ergebnis bleibt abgewiesen (fail-closed), nie `gruen` oder `rot`, nie ein Digest."""
    meldung = antwort.get("meldung") if isinstance(antwort.get("meldung"), dict) else {}
    ausgabe = meldung.get("ausgabe_ende")
    ausgabe = ausgabe if isinstance(ausgabe, str) else ""
    belege = {"ausgabe": ausgabe}
    junit = _junit_entpacken(antwort.get("junit_zlib_base64"))
    if junit:
        belege["junit"] = junit
    if grund == "uebersprungene_tests":
        belege["uebersprungene"] = container_lauf.uebersprungene(ausgabe)
        belege["uebersprungene_gruende"] = uebersprungene_gruende(ausgabe)
    return belege


ABFRAGE = "einrichtung_pruefen"  # U18: der bestehende, nur lesende Unterbefehl; seine Rückmeldung nennt unter `reste.images` die Images des Rechners


def images_am_rechner(modell, kennung, adresse, schluesseldatei, runner=subprocess.run, abbruch=None, frist_s=None):
    """U18 k1: Vor dem Senden fragt Main den Rechner `kennung`, welche Image-IDs er hat, über `einrichtung_pruefen` (eigene Sitzung, nichts geht
    hinüber, gleicher Host-Schlüssel und gleiche ssh-Optionen wie `messen`). Liefert die sortierte Liste aus `reste.images` oder None, wenn es sich nicht
    feststellen lässt (Abbruch, Adresse, Modell, keine oder fremde Antwort, andere Prüfsumme des Skripts, keine Liste von Digests). Wirft nie.
    Die Antwort entscheidet nur, ob das Image mitgeht; ob ein Lauf mit dem lokalen Image zählt, prüft der Rechner selbst (`_image_am_rechner`), und der
    Mac prüft die Rückmeldung wie immer."""
    ssh_pruefen = pruefskript()
    try:
        if abbruch is not None and abbruch():
            return None
        if not ssh_pruefen.ADRESSE.fullmatch(adresse):
            return None
        rechner = ssh_pruefen.eintrag(modell, kennung)
        if "port" in rechner:  # U3bb: ein Port gehört nur zu `linux_pruefort`; keine Auskunft, keine Sitzung
            return None
        frist = ssh_pruefen.PROBE_FRIST_S if frist_s is None else frist_s
        with tempfile.TemporaryDirectory(prefix="coase-fern-") as ordner:
            known_hosts, alias = Path(ordner) / "known_hosts", "coase-" + kennung.lower()
            known_hosts.write_text(f"{alias} {rechner['host_schluessel'].strip()}\n", encoding="utf-8")
            argv = [*ssh_pruefen.aufruf(known_hosts, alias, schluesseldatei), "-o", "ClearAllForwardings=yes", "-o", "ForwardX11=no", "-T", adresse, ABFRAGE]
            lauf = runner(argv, capture_output=True, text=True, errors="replace", timeout=frist, stdin=subprocess.DEVNULL,
                          env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")})
        if lauf.returncode not in (0, 1):  # 0 grün, 1 rot: beides ist eine Rückmeldung von `einrichtung_pruefen`
            return None
        antwort = ssh_pruefen._meldung(lauf.stdout or "")
        if antwort.get("unterbefehl") != ABFRAGE or str(antwort.get("rechner", "")).casefold() != kennung.casefold():
            return None
        if antwort.get("skript_sha256") != hashlib.sha256((HIER / "messrechner" / ssh_pruefen.messrechner.SKRIPT).read_bytes()).hexdigest():
            return None
        reste = antwort.get("reste")
        images = reste.get("images") if isinstance(reste, dict) else None
        if not isinstance(images, list) or not all(isinstance(i, str) and ssh_pruefen.messrechner.DIGEST.fullmatch(i) for i in images):
            return None
        return sorted(set(images))
    except Exception:  # die Abfrage wirft nie: was hier ankommt, ist keine Auskunft des Rechners, es bleibt beim Senden wie bisher
        return None


def messen(modell, kennung, adresse, schluesseldatei, commit, befehl, zeitlimit_s, archivieren, protokollieren, beginn=None, runner=subprocess.run, jetzt=None,
           sitzung=None, abbruch=None, vorhanden=None):
    """Ein Messlauf am Rechner `kennung`. `modell` ist `platforms.yaml`, `archivieren(datei)` legt das Archiv des Commits ab, `protokollieren(daten)` hält vor dem
    Senden fest, was hinübergeht, `beginn(gestartet)` meldet den Start (False: es wird nichts gesendet). Liefert wie `container_lauf.messen`
    {ergebnis, grund, ausgabe, image_digest, rueckmeldung}; ein abgewiesener Lauf ist `fehler` mit Grund und trägt keinen Digest.

    U18: `vorhanden` sind die Image-IDs, die der Rechner vorher genannt hat (`images_am_rechner`), None heißt unbekannt. Steht der Pin darin, geht kein
    Image hinüber (kein `docker save`, Kopf mit `image_bytes` 0 und `image_vorhanden` true, Teile nur Kopf und Archiv). Sonst wie bisher: Ohne das
    gepinnte Image an Main ist der Lauf `image_nicht_bereit`.

    U12b: Ohne Docker hier (`container_lauf.docker_auf_diesem_rechner`) nie `docker save`: Fehlt der Pin in `vorhanden`, `image_nicht_am_rechner` ohne
    Sitzung; ist `vorhanden` None, geht der Lauf ohne Image hinüber (Kopf wie oben), und der Rechner prüft sein Image gegen den Pin.

    S-752 (F-215:k8): Die Uhr von `zeitlimit_s` läuft ab `gestartet`, ohne Zugabe. Übertragung, Laden, Container-Start, Messung und Rückmeldung liegen darin;
    was später ankommt, zählt nicht, auch mit grüner Rückmeldung.

    S-783: Läuft diese Uhr ab, ist der Grund `fern_zeitlimit` (in `OHNE_ERGEBNIS`, kein Urteil über den Commit). `zeitlimit` steht nur da, wenn die
    rechtzeitig angekommene Meldung des Messausführers es nennt."""
    def abgewiesen(grund, **mehr):
        return {"ergebnis": "fehler", "grund": grund, "ausgabe": "", "image_digest": "", **mehr}

    ssh_pruefen = pruefskript()
    try:
        if not ssh_pruefen.ADRESSE.fullmatch(adresse):
            raise container_lauf.Abgewiesen("adresse_ungueltig")
        rechner = ssh_pruefen.eintrag(modell, kennung)
        if "port" in rechner:  # U3bb: ein Port gehört nur zu `linux_pruefort`, am Messrechner wird er abgewiesen statt übergangen
            raise container_lauf.Abgewiesen(PORT_NUR_LINUX)
        eintrag = container_lauf.messimage(modell, rechner.get("architektur"))  # S-774: der Pin der Architektur dieses Rechners
        with tempfile.TemporaryDirectory(prefix="coase-fern-") as ordner:
            ordner = Path(ordner)
            archiv, image, sendung = ordner / "archiv.tar", ordner / "image.tar", ordner / "sendung"
            archivieren(archiv)
            archiv_pruefen(archiv, commit)
            weg = abbruch() if abbruch else None  # S-784: STOP und Pacht gelten vor `docker save`
            if weg:
                return abgewiesen(str(weg))
            bekannt = isinstance(vorhanden, (list, tuple, set, frozenset))
            am_rechner = bekannt and eintrag["digest"] in vorhanden  # U18 k1
            if not am_rechner and not container_lauf.docker_auf_diesem_rechner():  # U12b: ohne Docker hier kein `docker save`
                if bekannt:
                    raise container_lauf.Abgewiesen(OHNE_IMAGE)  # der Rechner hat den Pin nicht; nichts geht hinüber
                am_rechner = True  # unbekannt: ohne Image senden, der Rechner prüft Image-ID und Architektur gegen den Pin (`_image_am_rechner`)
            if not am_rechner:
                _image_speichern(eintrag, image, runner)  # U18 k3: fehlt es auch hier, bleibt es bei image_nicht_bereit
            kopf = {"befehl": list(befehl), "zeitlimit_s": int(zeitlimit_s), "image_digest": eintrag["digest"],
                    "image_bytes": 0 if am_rechner else image.stat().st_size, "image_vorhanden": am_rechner, "archiv_bytes": archiv.stat().st_size}
            (ordner / "kopf").write_bytes(json.dumps(kopf).encode() + b"\n")
            quellen = (("kopf", ordner / "kopf"), *(() if am_rechner else (("image", image),)), ("archiv", archiv))
            with open(sendung, "wb") as ziel:
                for _, datei in quellen:
                    with open(datei, "rb") as strom:
                        shutil.copyfileobj(strom, ziel)
            teile = [_teil(art, datei) for art, datei in quellen]
            gestartet = (jetzt or container_lauf._jetzt)()
            ende = time.monotonic() + zeitlimit_s  # S-752: die Uhr beginnt mit `gestartet`
            if beginn and beginn(gestartet) is False:
                return abgewiesen("abgeloest")
            kurz = {**kopf, "befehl": hashlib.sha256(json.dumps(kopf["befehl"]).encode()).hexdigest()}  # der Prüfbefehl ist lang, die Kette trägt seine Summe
            protokollieren({"rechner": kennung, "commit": commit, "image_digest": eintrag["digest"], "befehl_ssh": BEFEHL, "kopf": kurz, "teile": teile,
                            "bytes_gesamt": sendung.stat().st_size, "gestartet": gestartet})
            known_hosts, alias = ordner / "known_hosts", "coase-" + kennung.lower()
            known_hosts.write_text(f"{alias} {rechner['host_schluessel'].strip()}\n", encoding="utf-8")
            argv = [*ssh_pruefen.aufruf(known_hosts, alias, schluesseldatei), "-o", "ClearAllForwardings=yes", "-o", "ForwardX11=no", "-T", adresse, BEFEHL]
            with open(sendung, "rb") as strom:
                try:
                    rest = ende - time.monotonic()
                    if rest <= 0:
                        return abgewiesen(FRIST)
                    lauf = (sitzung or runner)(argv, stdin=strom, capture_output=True, text=True, errors="replace", timeout=rest,
                                               env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")})
                except subprocess.TimeoutExpired:
                    return abgewiesen(FRIST)
                except Abgebrochen as fehler:
                    return abgewiesen(str(fehler))
                if time.monotonic() > ende:
                    return abgewiesen(FRIST)
    except (container_lauf.Abgewiesen, ssh_pruefen.Abgewiesen) as fehler:
        return abgewiesen(str(fehler))
    except (OSError, tarfile.TarError, subprocess.SubprocessError):
        return abgewiesen("rechner_nicht_erreichbar")
    if lauf.returncode == 255 and "Host key verification failed" in lauf.stderr:
        return abgewiesen("host_schluessel_abweichend")
    antwort = ssh_pruefen._meldung(lauf.stdout)
    if not antwort:
        return abgewiesen("rechner_nicht_erreichbar")
    grund = _antwort_pruefen(antwort, kennung, commit, eintrag, teile)
    if grund:
        return abgewiesen(grund, **_abweisung_belege(antwort, grund))  # S-912 (k2): erst festhalten, dann zurückweisen; das Ergebnis bleibt `fehler`
    meldung = antwort["meldung"]
    rueckmeldung = {"commit": commit, "image_digest": eintrag["digest"], "rechner": kennung, "gestartet": gestartet, "gewartet_ms": 0}
    ergebnis = {"ausgabe": meldung.get("ausgabe_ende", ""), "image_digest": eintrag["digest"], "rueckmeldung": rueckmeldung}
    if meldung.get("zeitlimit"):
        return {"ergebnis": "fehler", "grund": "zeitlimit", **ergebnis}
    grund = container_lauf.prozesszahl_pruefen(befehl, meldung["exit"], ergebnis["ausgabe"])  # S-789 k4: eine geforderte Verteilung nennt ihre Prozesszahl
    if grund:
        return abgewiesen(grund)
    ergebnis["prozesse"] = container_lauf.prozesse_gemeldet(befehl, ergebnis["ausgabe"])
    ergebnis["uebersprungen"] = meldung["uebersprungen"]
    junit = _junit_entpacken(antwort.get("junit_zlib_base64"))  # S-888: die echte JUnit des Rechners geht mit zurück; ohne gültige Datei keine
    if junit:
        ergebnis["junit"] = junit
    gruen = meldung["exit"] == 0 and antwort.get("exit_container") == 0
    return {"ergebnis": "gruen" if gruen else "rot", "grund": "" if gruen else f"exit {meldung['exit']}", **ergebnis}


# --- U3a: Linux-Prüfort (Gutachten „Plattform organisation auf Linux (WSL2)“, Fassung 2, Story U3, Teil a) ------------------------------------------
# Der Weg von Main zur eigenen Linux-Testinstanz (Gruender 10.12., Frage 8). Hinüber gehen nur eine Kopfzeile (Zeitlimit, Länge) und das Archiv des Commits,
# kein Image. Der Prüfbefehl steht fest im Skript der Instanz (`linux_pruefort/linux_pruefort.py`), hier gibt es keinen Parameter für einen Befehl. Das Urteil
# fällt hier, mit `prueflauf.unittest_summe` und `prueflauf.unittest_befund`. Ohne Eintrag `linux_pruefort` im Modell keine Verbindung (`linux_pruefort_aus`).
# U3bb: Seit U3bb trägt das Modell einen Eintrag (Testinstanz `rechner-beispiel-1`, Port 2201); das Fehlen des Eintrags ist darum kein Schalter mehr. Der Riegel ist seit
# Nachbesserung Runde 3 der Schalter des Gründers `linux_pruefort_verbinden` (`LINUX_SCHALTER`, aus plattformen/plattformschalter.json, `plattformschalter.mischen`
# setzt ihn beim Kompilieren in `platforms`): Ohne genau {"ein": true} baut weder `linux_pruefen` noch `linux_nachweis` eine Sitzung auf (`linux_schalter_aus`),
# ausgeliefert fehlt er. Zusätzlich ruft im Betrieb niemand den Weg auf: Außer diesem Modul und den Tests nennt kein Modul `linux_pruefen` oder
# `linux_nachweis` (`LINUX_AUFRUFER`, ein Wächter in `tests/test_fern_lauf.py::U3bbAusgeliefert`); die Anbindung an `messlauf` mit eigener Kennung, nie in
# `gekoppelt`, kommt erst mit U3bc und trägt sich dort ein.
# O170 (OPL-170, Gruender 16.12.: die Linux-Testinstanz ist seit 13.12. abgebaut, MR1 und MR2 laufen wie Main unter WSL/Ubuntu): stillgelegt. Kein Lauf, keine
# Kopplung und keine Prüfung hängt an diesem Weg; org-linux und org-linux-voll misst die Plattform nativ in der Firma (`messlauf.ausfuehren` über
# `prueflauf.commit_pruefen`). `linux_pruefen` und `linux_nachweis` bleiben samt Tests stehen, bis ein Ausbau sie entfernt (OFFEN.md, OPL-170).

# U3bb: die Module außer `fern_lauf` und den Tests, die `linux_pruefen` oder `linux_nachweis` aufrufen dürfen. Leer: keine Anbindung (U3bc).
LINUX_AUFRUFER = ()
# U3bb (Runde 3): der Schalter des Gründers vor dem Linux-Weg; wie `plattformschalter.LINUX_PRUEFORT`
LINUX_SCHALTER = "linux_pruefort_verbinden"
LINUX_SCHALTER_AUS = "linux_schalter_aus"


def linux_ein(modell):
    """U3bb: Ist der Schalter `LINUX_SCHALTER` in `modell` (`platforms`) genau {"ein": true}? Alles andere ist aus. Gesetzt wird er nur über
    plattformschalter.json (`plattformschalter.mischen`); ein gleichnamiger Schlüssel aus platforms.yaml fällt dort weg."""
    wert = modell.get(LINUX_SCHALTER) if isinstance(modell, dict) else None
    return isinstance(wert, dict) and set(wert) == {"ein"} and wert["ein"] is True

# Gründe, die kein Urteil über den Commit sind. `zeitlimit` (Meldung der Instanz), `stop` und `abgeloest` stehen bewusst nicht darin: `stop` wird im Messlauf zu
# `Verweigert`, `abgeloest` steht in `messlauf.OHNE_ERGEBNIS` (wie bei `messen`). U3b bindet dieses Tupel an; `OHNE_ERGEBNIS` oben bleibt unverändert.
LINUX_OHNE_ERGEBNIS = ("linux_pruefort_aus", "linux_pruefort_unvollstaendig", "zeitlimit_ungueltig", "rechner_nicht_im_modell", "host_schluessel_fehlt",
                       "host_schluessel_ungueltig", "host_fingerprint_abweichend", "adresse_ungueltig", "archiv_unzulaessig", "rechner_nicht_erreichbar", "fern_abgewiesen",
                       "uebertragung_abweichend", "laufreste", "messrechner_weg", "rueckmeldung_feld_fehlt", "rueckmeldung_ungueltig", "fern_zeitlimit",
                       "rechner_unbekannt", "skript_pruefsumme_falsch", "commit_abweichend", "host_schluessel_abweichend", LINUX_SCHALTER_AUS)
# Ohne eines dieser Felder ist es keine Rückmeldung, auch kein Rot.
LINUX_ANTWORT_FELDER = ("rechner", "skript_sha256", "commit", "empfangen", "exit", "zeitlimit", "ausgabe_ende", "kernel", "python", "aufraeumen")


LINUX_PORT = 22  # U3bb: ohne Feld `port` im Eintrag von `linux_pruefort`


def linux_port(instanz):
    """U3bb (Festlegung 1): der SSH-Port eines Eintrags aus `linux_pruefort`. Ohne Feld `port` gilt `LINUX_PORT`; sonst nur eine ganze Zahl von 1 bis 65535
    (kein Wahrheitswert, kein Text), alles andere ist `linux_pruefort_unvollstaendig`. Nur `linux_pruefort` kennt das Feld; der Messrechner
    (`messrechner/ssh_pruefen.py`) bleibt ohne Port, und `messen` weist einen Messrechner mit `port` ab (`PORT_NUR_LINUX`), `images_am_rechner` gibt
    dann keine Auskunft (beide ohne Sitzung)."""
    if "port" not in instanz:
        return LINUX_PORT
    port = instanz["port"]
    if type(port) is not int or not 1 <= port <= 65535:
        raise container_lauf.Abgewiesen("linux_pruefort_unvollstaendig")
    return port


@functools.cache
def linux_skript():
    """`linux_pruefort/linux_pruefort.py`, das Skript der Linux-Testinstanz (Weg seit O170 stillgelegt), erst beim Lauf geladen (Muster `pruefskript`)."""
    spec = importlib.util.spec_from_file_location("linux_pruefort", HIER / "linux_pruefort" / "linux_pruefort.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def _linux_typen_gueltig(antwort):
    texte = ("rechner", "skript_sha256", "commit", "ausgabe_ende", "kernel", "python")
    code = antwort["exit"]
    return (all(isinstance(antwort[feld], str) for feld in texte)
            and (code is None or type(code) is int)
            and type(antwort["zeitlimit"]) is bool and antwort["zeitlimit"] == (code is None)
            and isinstance(antwort["empfangen"], dict) and isinstance(antwort["aufraeumen"], dict))


def _linux_antwort_pruefen(antwort, kennung, commit, archiv_teil):
    """None oder der Grund, aus dem die Rückmeldung abgewiesen wird (ohne `fern_abgewiesen`, das prüft der Aufrufer zuerst)."""
    if any(feld not in antwort for feld in LINUX_ANTWORT_FELDER):
        return "rueckmeldung_feld_fehlt"
    if not _linux_typen_gueltig(antwort):
        return "rueckmeldung_ungueltig"
    if antwort["rechner"].casefold() != kennung.casefold():
        return "rechner_unbekannt"
    if antwort["skript_sha256"] != hashlib.sha256((HIER / "linux_pruefort" / linux_skript().SKRIPT).read_bytes()).hexdigest():
        return "skript_pruefsumme_falsch"
    if antwort["commit"] != commit:
        return "commit_abweichend"
    if antwort["empfangen"] != {"archiv_bytes": archiv_teil["bytes"], "archiv_sha256": archiv_teil["sha256"]}:
        return "uebertragung_abweichend"
    if antwort["aufraeumen"].get("ergebnis") != "gruen":
        return "laufreste"
    return None


def linux_pruefen(modell, kennung, commit, zeitlimit_s, archivieren, protokollieren, beginn=None, runner=subprocess.run, sitzung=None, jetzt=None,
                  abbruch=None):
    """Ein Lauf des Linux-Rests an der Testinstanz `kennung` (Weg seit O170 stillgelegt, kein Aufrufer). `modell` ist `platforms` wie bei `messen`, `archivieren(datei)` legt das Archiv des Commits ab,
    `protokollieren(daten)` hält vor dem Senden fest, was hinübergeht, `beginn(gestartet)` meldet den Start (False: nichts wird gesendet). Die Uhr von
    `zeitlimit_s` läuft ab `gestartet` (S-752). Liefert {ergebnis: gruen|rot|fehler, grund, ausgabe, tests, uebersprungen, kernel, python, rueckmeldung};
    `fehler` ist nie ein Urteil über den Commit, bei `fern_abgewiesen` steht der gemeldete Grund in `fern_grund`."""
    def abgewiesen(grund, **mehr):
        return {"ergebnis": "fehler", "grund": grund, "ausgabe": "", "tests": 0, "uebersprungen": 0, "kernel": "", "python": "", "rueckmeldung": {}, **mehr}

    liste = (modell or {}).get("linux_pruefort")
    if not isinstance(liste, list) or not liste:  # ohne Eintrag kein Weg
        return abgewiesen("linux_pruefort_aus")
    if not linux_ein(modell):  # U3bb (Runde 3): der Schalter des Gründers, ausgeliefert aus; vor Archiv, Protokoll und Sitzung
        return abgewiesen(LINUX_SCHALTER_AUS)
    ssh_pruefen, skript = pruefskript(), linux_skript()
    try:
        instanz = ssh_pruefen.eintrag({"messrechner": liste}, kennung)
        adresse = instanz.get("adresse")
        if not isinstance(adresse, str) or not ssh_pruefen.ADRESSE.fullmatch(adresse):
            raise container_lauf.Abgewiesen("adresse_ungueltig")
        schluessel = instanz.get("schluesseldatei")
        if not isinstance(schluessel, str) or not schluessel.strip():
            raise container_lauf.Abgewiesen("linux_pruefort_unvollstaendig")
        schluesseldatei = os.path.expanduser(schluessel)
        port = linux_port(instanz)  # U3bb: vor jedem Archiv und jeder Sitzung
        if type(zeitlimit_s) is not int or not 1 <= zeitlimit_s <= skript.ZEITLIMIT_MAX_S:
            raise container_lauf.Abgewiesen("zeitlimit_ungueltig")
        with tempfile.TemporaryDirectory(prefix="coase-linux-") as ordner:
            ordner = Path(ordner)
            archiv, sendung = ordner / "archiv.tar", ordner / "sendung"
            archivieren(archiv)
            archiv_pruefen(archiv, commit)
            kopf = {"zeitlimit_s": zeitlimit_s, "archiv_bytes": archiv.stat().st_size}
            (ordner / "kopf").write_bytes(json.dumps(kopf).encode() + b"\n")
            quellen = (("kopf", ordner / "kopf"), ("archiv", archiv))
            with open(sendung, "wb") as ziel:
                for _, datei in quellen:
                    with open(datei, "rb") as strom:
                        shutil.copyfileobj(strom, ziel)
            teile = [_teil(art, datei) for art, datei in quellen]
            weg = abbruch() if abbruch else None  # STOP und Pacht gelten vor dem Senden
            if weg:
                return abgewiesen(str(weg))
            gestartet = (jetzt or container_lauf._jetzt)()
            ende = time.monotonic() + zeitlimit_s
            if beginn and beginn(gestartet) is False:
                return abgewiesen("abgeloest")
            protokollieren({"rechner": kennung, "commit": commit, "befehl_ssh": skript.UNTERBEFEHL, "pruefbefehl": list(skript.PRUEFBEFEHL), "kopf": kopf,
                            "teile": teile, "bytes_gesamt": sendung.stat().st_size, "gestartet": gestartet})
            known_hosts, alias = ordner / "known_hosts", "coase-" + kennung.lower()
            known_hosts.write_text(f"{alias} {instanz['host_schluessel'].strip()}\n", encoding="utf-8")
            # U3bb: der Port hinter dem Aufruf aus `ssh_pruefen.aufruf`; HostKeyAlias bleibt die Kennung
            argv = [*ssh_pruefen.aufruf(known_hosts, alias, schluesseldatei), "-p", str(port), "-o", "ClearAllForwardings=yes", "-o", "ForwardX11=no", "-T",
                    adresse, skript.UNTERBEFEHL]
            with open(sendung, "rb") as strom:
                try:
                    rest = ende - time.monotonic()
                    if rest <= 0:
                        return abgewiesen(FRIST)
                    lauf = (sitzung or runner)(argv, stdin=strom, capture_output=True, text=True, errors="replace", timeout=rest,
                                               env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")})
                except subprocess.TimeoutExpired:
                    return abgewiesen(FRIST)
                except Abgebrochen as fehler:
                    return abgewiesen(str(fehler))
                if time.monotonic() > ende:
                    return abgewiesen(FRIST)
    except (container_lauf.Abgewiesen, ssh_pruefen.Abgewiesen) as fehler:
        return abgewiesen(str(fehler))
    except (OSError, tarfile.TarError, subprocess.SubprocessError):
        return abgewiesen("rechner_nicht_erreichbar")
    if lauf.returncode == 255 and "Host key verification failed" in (lauf.stderr or ""):
        return abgewiesen("host_schluessel_abweichend")
    antwort = ssh_pruefen._meldung(lauf.stdout or "")
    if not antwort:
        return abgewiesen("rechner_nicht_erreichbar")
    if antwort.get("ergebnis") == "abgewiesen":
        gemeldet = antwort.get("grund")
        return abgewiesen("fern_abgewiesen", fern_grund=gemeldet if isinstance(gemeldet, str) else "")
    grund = _linux_antwort_pruefen(antwort, kennung, commit, teile[1])
    if grund:
        return abgewiesen(grund)
    if antwort["zeitlimit"]:
        return abgewiesen("zeitlimit")
    import prueflauf  # erst hier: das Urteil mit genau den Funktionen des Prüflaufs, keine Kopie

    ausgabe, code = antwort["ausgabe_ende"], antwort["exit"]
    with tempfile.TemporaryDirectory(prefix="coase-linux-") as ordner:
        datei = Path(ordner) / "ausgabe.txt"
        datei.write_text(ausgabe, encoding="utf-8")
        befund = prueflauf.unittest_befund(datei)
    summe = prueflauf.unittest_summe(ausgabe)
    if code == 0 and summe == "":
        ergebnis, grund = "gruen", ""
    elif summe in ("keine_tests", "tests_uebersprungen"):  # auch bei Exit ≠ 0: Python ≥ 3.12 endet bei 0 Tests mit Exit 5
        ergebnis, grund = "rot", summe
    elif code != 0:
        ergebnis, grund = "rot", f"exit {code}"
    else:
        ergebnis, grund = "rot", summe
    return {"ergebnis": ergebnis, "grund": grund, "ausgabe": ausgabe, "tests": befund.get("tests", 0), "uebersprungen": befund.get("uebersprungen", 0),
            "kernel": antwort["kernel"], "python": antwort["python"], "rueckmeldung": {"commit": commit, "rechner": kennung, "gestartet": gestartet}}


# --- U3ba: SSH-Nachweis des Linux-Prüforts (getrennte Konten auf der Testinstanz) --------------------------------------------------------------------
# Main prüft die Instanz vor dem Einschalten über den einen festen Unterbefehl: freie, angehängte und leere Befehle weist das Skript ab, Pseudo-Terminal
# und Port-Weiterleitung verweigert der Server, und `linux_pruefen` mit leerer Sendung meldet `kopf_ungueltig` erst, nachdem die Prüfung der Trennung
# (Laufkonto, Skript nicht veränderbar, Laufordner) bestanden ist. Der Nachweis ändert nichts an der Instanz, speichert nichts und wird im Betrieb von niemandem
# aufgerufen (Anbindung U3bc, `LINUX_AUFRUFER`). Die Agent-Weiterleitung prüft er nicht; die verbietet nur die Schlüsselzeile, wie beim Messrechner. Ohne Eintrag `linux_pruefort` im Modell und ohne den Schalter `LINUX_SCHALTER` (U3bb)
# baut er keine Verbindung auf. O170: stillgelegt wie `linux_pruefen` (siehe U3a oben).

# (id, Befehl): diese weist das Skript der Instanz selbst ab
LINUX_ABWEISUNGEN = (("freier_befehl_abgewiesen", "id"), ("angehaengter_befehl_abgewiesen", "linux_pruefen; id"),
                     ("anmeldung_ohne_befehl_abgewiesen", None))
LINUX_PROBEN = ("freier_befehl_abgewiesen", "angehaengter_befehl_abgewiesen", "anmeldung_ohne_befehl_abgewiesen", "pty_verweigert",
                "port_weiterleitung_verweigert", "getrennt_und_fest")


class _NachweisEnde(Exception):
    """Der Nachweis endet vor der letzten Probe; der Text ist der Grund."""


def linux_nachweis(modell, kennung, runner=subprocess.run, gesamtfrist_s=None, probe_frist_s=None, abbruch=None, uhr=time.monotonic, jetzt=None):
    """U3ba: SSH-Nachweis der Linux-Testinstanz `kennung` (Weg seit O170 stillgelegt, kein Aufrufer) mit den Proben aus `LINUX_PROBEN`, je eine Sitzung. Fristen ohne Angabe wie beim Messrechner
    (`ssh_pruefen.GESAMTFRIST_S`, `PROBE_FRIST_S`); vor jeder Probe fragt `abbruch()` und prüft die Gesamtfrist (`nachweis_frist`). Wirft nie. Liefert
    {ergebnis: gruen|rot|fehler, grund, rechner, host_fingerprint, skript_sha256, zeit, proben: [{id, ok, befund}]}; bei `fehler` sind `proben` leer."""
    zeit = (jetzt or container_lauf._jetzt)()

    def fehler(grund):
        return {"ergebnis": "fehler", "grund": grund, "rechner": kennung, "host_fingerprint": "", "skript_sha256": "", "zeit": zeit, "proben": []}

    liste = (modell or {}).get("linux_pruefort")
    if not isinstance(liste, list) or not liste:  # ohne Eintrag kein Weg
        return fehler("linux_pruefort_aus")
    if not linux_ein(modell):  # U3bb (Runde 3): der Schalter des Gründers, ausgeliefert aus; vor jeder Sitzung
        return fehler(LINUX_SCHALTER_AUS)
    ssh_pruefen, skript = pruefskript(), linux_skript()
    try:
        instanz = ssh_pruefen.eintrag({"messrechner": liste}, kennung)
        adresse = instanz.get("adresse")
        if not isinstance(adresse, str) or not ssh_pruefen.ADRESSE.fullmatch(adresse):
            raise container_lauf.Abgewiesen("adresse_ungueltig")
        schluessel = instanz.get("schluesseldatei")
        if not isinstance(schluessel, str) or not schluessel.strip():
            raise container_lauf.Abgewiesen("linux_pruefort_unvollstaendig")
        schluesseldatei = os.path.expanduser(schluessel)
        port = linux_port(instanz)  # U3bb
        gesamt = ssh_pruefen.GESAMTFRIST_S if gesamtfrist_s is None else gesamtfrist_s
        probe_frist = ssh_pruefen.PROBE_FRIST_S if probe_frist_s is None else probe_frist_s
        skript_sha = hashlib.sha256((HIER / "linux_pruefort" / skript.SKRIPT).read_bytes()).hexdigest()
        proben = []

        def probe(name, ok, befund):
            proben.append({"id": name, "ok": bool(ok), "befund": befund})

        with tempfile.TemporaryDirectory(prefix="coase-linux-") as ordner:
            known_hosts, alias = Path(ordner) / "known_hosts", "coase-" + kennung.lower()
            known_hosts.write_text(f"{alias} {instanz['host_schluessel'].strip()}\n", encoding="utf-8")
            grund = [*ssh_pruefen.aufruf(known_hosts, alias, schluesseldatei), "-p", str(port)]  # U3bb: der Port hinter dem Aufruf
            ende = uhr() + gesamt

            def ssh(vorne, befehl):
                if abbruch is not None:
                    weg = abbruch()
                    if weg:
                        raise _NachweisEnde(str(weg))
                rest = ende - uhr()
                if rest <= 0:
                    raise _NachweisEnde("nachweis_frist")
                argv = [*grund, *vorne, adresse, *([befehl] if befehl else [])]
                try:
                    lauf = runner(argv, capture_output=True, text=True, errors="replace", timeout=min(probe_frist, rest), stdin=subprocess.DEVNULL,
                                  env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")})
                except (OSError, subprocess.TimeoutExpired):
                    return 255, "", "ohne Antwort"
                aus, fehlertext = lauf.stdout or "", lauf.stderr or ""
                if lauf.returncode == 255 and "Host key verification failed" in fehlertext:
                    raise _NachweisEnde("host_schluessel_abweichend")
                return lauf.returncode, aus, fehlertext

            def gleich(meldung):
                return str(meldung.get("rechner", "")).casefold() == kennung.casefold()

            for name, befehl in LINUX_ABWEISUNGEN:
                wert, aus, _ = ssh([], befehl)
                m = ssh_pruefen._meldung(aus)
                probe(name, wert == 2 and m.get("grund") == "unterbefehl_unbekannt" and m.get("erlaubt") == [skript.UNTERBEFEHL] and gleich(m),
                      f"Rückgabewert {wert}")
            # Ohne Pseudo-Terminal bricht ssh -tt ab; eine Ausgabe des Skripts hieße, die Sitzung ging weiter.
            wert, aus, fehlertext = ssh(["-tt"], "id")
            probe("pty_verweigert", wert == 255 and ssh_pruefen.PTY_VERWEIGERT in fehlertext and not aus, f"Rückgabewert {wert}")
            wert, _, fehlertext = ssh(["-o", "ExitOnForwardFailure=yes", "-R", "0:localhost:22"], "id")
            probe("port_weiterleitung_verweigert", wert == 255 and "forwarding failed" in fehlertext, f"Rückgabewert {wert}")
            # Leere Sendung: `kopf_ungueltig` meldet das Skript erst nach bestandener Prüfung der Trennung im Laufkonto.
            wert, aus, _ = ssh([], skript.UNTERBEFEHL)
            m = ssh_pruefen._meldung(aus)
            gemeldet = m.get("grund")
            probe("getrennt_und_fest", wert == 2 and m.get("ergebnis") == "abgewiesen" and m.get("unterbefehl") == skript.UNTERBEFEHL
                  and gemeldet == "kopf_ungueltig" and gleich(m) and m.get("skript_sha256") == skript_sha,
                  gemeldet if isinstance(gemeldet, str) and gemeldet else f"Rückgabewert {wert}")
    except (container_lauf.Abgewiesen, ssh_pruefen.Abgewiesen, _NachweisEnde) as fehlergrund:
        return fehler(str(fehlergrund))
    except Exception:  # der Nachweis wirft nie; was hier ankommt, ist keine Auskunft der Instanz
        return fehler("rechner_nicht_erreichbar")
    rot = [p["id"] for p in proben if not p["ok"]]
    return {"ergebnis": "rot" if rot else "gruen", "grund": ", ".join(rot), "rechner": kennung, "host_fingerprint": instanz["host_fingerprint"],
            "skript_sha256": skript_sha, "zeit": zeit, "proben": proben}
