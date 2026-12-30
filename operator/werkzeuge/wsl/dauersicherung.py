"""S-818 (F-227): tägliche Sicherung unter WSL. Ein Lauf je Start von `coaseai-sicherung.timer`; Anleitung README.md in diesem Ordner.

`lauf()`: 1. nur der Dienst (`COASE_AGENT` oder `COASE_RUN` gesetzt: `nur_dienst`, ein Hinweis, kein Schutz, wie beim Wächter); 2. nur unter WSL
(`betriebsart_nicht_wsl`); 3. `sicherung.sichern` mit Ankündigung (S-1360, ADR 157: Startpause, höchstens 30 Minuten warten, dann Safe State, Scan,
Archiv `sicherung/firma-<ts>.tar.gz`); 4. daneben `<archiv>.sha256` im Format
`<sha256>  <name>` (die Abholung auf Windows prüft dagegen); 5. Protokollzeile in `laufzeit/sicherung-timer.log`.
S-1358: Scheitert der Lauf (außer `nur_dienst`), bekommen Stab und Architekt je eine Nachricht mit Grund, Dateinamen und Alter der letzten vollen
Sicherung, nie mit dem Treffer (`melden`).
`probe(archiv, ordner)`: Wiederherstellungsprobe, entpackt in einen Probeordner (nie in die Firma), prüft die Prüfsummen des Manifests; verweigert einen
Ordner, der nicht leer ist oder in der Firma liegt. `auswahl_behalten(namen, n)`: die Stände, die bleiben (neueste n); Windows rechnet in `abholen.ps1`
gleich. `staende_anzahl()`: N aus `laufzeit/konfiguration.json` (`sicherung_staende`, Standard 7, 1 bis 365; sonst `konfiguration_ungueltig`).
Kein Netz, kein Port, keine neue Befugnis (kein Verb, kein Werkzeug). Nur Standardbibliothek plus `kern` und `sicherung`.
Checked by: plattformen/tests/test_s818_sicherung.py.
"""
import hashlib
import json
import os
import re
import sys
import tarfile
from datetime import datetime, timezone
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[3]
if str(WURZEL / "plattformen") not in sys.path:
    sys.path.insert(0, str(WURZEL / "plattformen"))

import kern  # noqa: E402

AGENT_VARIABLEN = ("COASE_AGENT", "COASE_RUN")
ARCHIV = re.compile(r"firma-[0-9]{8}T[0-9]{6}Z\.tar\.gz")
STAENDE_SCHLUESSEL = "sicherung_staende"
STAENDE_STANDARD = 7
STAENDE_GRENZE = (1, 365)
PROTOKOLL = "sicherung-timer.log"
EMPFAENGER = ("stabs-agent", "unternehmensarchitekt")
MELDUNG_DATEIEN = 20


def staende_anzahl():
    wert = kern.konfiguration().get(STAENDE_SCHLUESSEL, STAENDE_STANDARD)
    if isinstance(wert, bool) or not isinstance(wert, int) or not STAENDE_GRENZE[0] <= wert <= STAENDE_GRENZE[1]:
        raise kern.Verweigert("konfiguration_ungueltig", schluessel=STAENDE_SCHLUESSEL, wert=str(wert))
    return wert


def auswahl_behalten(namen, n):
    """Die neuesten `n` Archivnamen (der Zeitstempel im Namen sortiert); fremde Namen zählen nicht und bleiben unberührt."""
    gueltig = sorted(name for name in namen if ARCHIV.fullmatch(name))
    return gueltig[-n:] if n > 0 else []


def sha256_datei(pfad):
    h = hashlib.sha256()
    with open(pfad, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def pruefsumme_schreiben(archiv):
    archiv = Path(archiv)
    if not ARCHIV.fullmatch(archiv.name):
        raise kern.Verweigert("archiv_name_ungueltig")
    summe = sha256_datei(archiv)
    ziel = archiv.with_name(archiv.name + ".sha256")
    temp = ziel.with_name(ziel.name + ".tmp")
    temp.write_text(f"{summe}  {archiv.name}\n", encoding="utf-8")
    os.replace(temp, ziel)
    return summe


def probe(archiv, ordner):
    """Entpackt `archiv` in den leeren Probeordner `ordner` (außerhalb der Firma) und prüft jede Datei gegen das Manifest. Liefert die Zahl der Dateien."""
    archiv, ordner = Path(archiv), Path(ordner)
    if not ARCHIV.fullmatch(archiv.name) or not archiv.is_file():
        raise kern.Verweigert("archiv_fehlt")
    ordner = ordner.resolve()
    home = kern.home().resolve()
    if ordner == home or home in ordner.parents or ordner in home.parents:
        raise kern.Verweigert("probeordner_in_firma")
    ordner.mkdir(parents=True, exist_ok=True)
    if any(ordner.iterdir()):
        raise kern.Verweigert("probeordner_nicht_leer")
    with tarfile.open(archiv, "r:gz") as tar:
        for m in tar.getmembers():
            if m.name.startswith(("/", "\\")) or ".." in Path(m.name).parts or not (m.isfile() or m.isdir()):
                raise kern.Verweigert("archiv_unsicherer_eintrag", eintrag=m.name)
        tar.extractall(ordner, filter="data")
    try:
        manifest = json.loads((ordner / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise kern.Verweigert("manifest_fehlt") from None
    summen = manifest.get("pruefsummen", {})
    vorhanden = {p.relative_to(ordner).as_posix() for p in ordner.rglob("*") if p.is_file()} - {"manifest.json"}
    if vorhanden != set(summen):
        raise kern.Verweigert("archiv_unvollstaendig")
    for relativ, summe in summen.items():
        if sha256_datei(ordner / relativ) != summe:
            raise kern.Verweigert("pruefsumme_falsch", datei=relativ)
    return len(vorhanden)


def protokoll(ereignis, **felder):
    zeile = " ".join([kern.jetzt_iso(), ereignis, *(f"{k}={re.sub(r'[^A-Za-z0-9_.,:-]', '_', str(v))}" for k, v in felder.items())])
    with open(kern.laufzeit() / PROTOKOLL, "a", encoding="utf-8") as f:
        f.write(zeile + "\n")


def _weigern(grund, **felder):
    """Jede Weigerung steht mit ihrem Grund im Protokoll (S-853); das Protokoll darf die Weigerung nie verdecken."""
    try:
        protokoll("sicherung_verweigert", grund=grund, **felder)
    except OSError:
        pass
    raise kern.Verweigert(grund, **felder)


def letzte_sicherung():
    """Satz über die letzte volle Sicherung aus den Archivnamen unter `sicherung/`."""
    ordner = kern.home() / "sicherung"
    namen = sorted(p.name for p in ordner.glob("firma-*.tar.gz") if ARCHIV.fullmatch(p.name)) if ordner.is_dir() else []
    if not namen:
        return "Es gibt keine frühere volle Sicherung."
    stand = datetime.strptime(namen[-1][len("firma-"):-len(".tar.gz")], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    stunden = max(0, int((kern.jetzt() - stand).total_seconds() // 3600))
    return f"Letzte volle Sicherung: {stand:%Y-%m-%d %H:%M} UTC, vor {stunden} Stunden."


def _dateinamen(treffer):
    """Nur die Namen, nie der Treffer. Ein Name, der selbst trifft, bleibt zurück; andere Zeichen als die erlaubten werden `_` (Namen aus postfach/ sind Daten)."""
    import sicherung
    namen = []
    for t in treffer[:MELDUNG_DATEIEN]:
        name = str(t.get("datei", ""))
        namen.append("(Name zurückgehalten)" if sicherung.scan(name.encode("utf-8", errors="replace")) else re.sub(r"[^A-Za-z0-9_.:/-]", "_", name)[:200])
    if len(treffer) > MELDUNG_DATEIEN:
        namen.append(f"und {len(treffer) - MELDUNG_DATEIEN} weitere")
    return namen


def melden(grund, treffer, stand, zurueckgenommen=False):
    """S-1358: je eine Nachricht an Stab und Architekt. Scheitert sie, bleiben Weigerung und Protokollzeile. S-1695: `zurueckgenommen` nennt die Rücknahme
    der eigenen STOP-Marke nach einem Abbruch."""
    for an in EMPFAENGER:
        try:
            import bus
            namen = _dateinamen(treffer)
            text = (f"Die tägliche Sicherung ist gescheitert. Grund: {re.sub(r'[^A-Za-z0-9_]', '_', str(grund))[:80]}."
                    + (f" Dateien: {', '.join(namen)}." if namen else "")
                    + (" Die Sicherung hat ihre eigene STOP-Marke zurückgenommen." if zurueckgenommen else "") + f" {stand}")
            with kern.transaktion() as db:
                bus.plattform_senden(db, "plattform", an, "escalation.raise", f"sicherung-{kern.jetzt():%Y-%m-%d}", text, stufe=None)
        except Exception as fehler:  # noqa: BLE001  die Meldung darf die Weigerung nie verdecken
            try:
                protokoll("meldung_gescheitert", an=an, typ=type(fehler).__name__)
            except OSError:
                pass


def lauf(umgebung=None):
    umgebung = os.environ if umgebung is None else umgebung
    gesetzt = [v for v in AGENT_VARIABLEN if umgebung.get(v)]
    if gesetzt:  # kein Lauf des Dienstes: keine Meldung, ein Agent schreibt so nie unter dem Namen der Plattform
        _weigern("nur_dienst", variablen=",".join(gesetzt))
    # S-853 (F-227): Der Dienst läuft unter systemd ohne TTY und ohne COASE_AGENT. Er handelt wie die CLI unter dem eigenen Namen `cli`
    # (PROZESSE_MIT_EIGENER_IDENTITAET); der Befehl `dauersicherung` steht im Nachweis. Keine neue Befugnis, keine Umgebungsvariable.
    kern.einstieg("cli", "dauersicherung")
    treffer, stand = [], "Das Alter der letzten vollen Sicherung ist nicht lesbar."
    try:
        stand = letzte_sicherung()
        return _lauf(treffer)
    except kern.Verweigert as fehler:
        melden(fehler.daten.get("ursache") or fehler.grund, treffer, stand, fehler.daten.get("stop_zurueckgenommen") == "ja")
        raise
    except Exception as fehler:
        try:
            protokoll("sicherung_verweigert", grund="ausnahme", typ=type(fehler).__name__)
        except OSError:
            pass
        melden(f"ausnahme_{type(fehler).__name__}", treffer, stand)
        raise


def _lauf(treffer):
    art = kern.betriebsart()
    if art != "wsl":
        _weigern("betriebsart_nicht_wsl", betriebsart=art)
    import sicherung
    antwort = sicherung.sichern(ankuendigen=True)  # S-1360: Startpause, laufende Arbeit geht zu Ende
    if isinstance(antwort, dict) and isinstance(antwort.get("daten"), dict):
        treffer.extend(t for t in antwort["daten"].get("treffer", []) if isinstance(t, dict))
    daten = antwort.get("daten") if isinstance(antwort, dict) and antwort.get("status") == "DECIDED" else None
    name = Path(str((daten or {}).get("archiv", ""))).name
    pfad = kern.home() / "sicherung" / name
    if not ARCHIV.fullmatch(name) or not pfad.is_file():
        grund = str(antwort.get("grund") or "kein_archiv") if isinstance(antwort, dict) else "keine_antwort"
        # S-1695: Nach einem Abbruch steht im Protokoll und in der Meldung, ob die eigene STOP-Marke zurückgenommen wurde.
        ruecknahme = antwort.get("daten", {}).get("stop_zurueckgenommen") if isinstance(antwort, dict) else None
        _weigern("sicherung_fehlgeschlagen", ursache=grund, **({"stop_zurueckgenommen": "ja"} if ruecknahme else {}))
    summe = pruefsumme_schreiben(pfad)
    protokoll("sicherung_ok", archiv=name, sha256=summe)
    return {"archiv": name, "sha256": summe}


if __name__ == "__main__":
    try:
        print(json.dumps(lauf()))
    except kern.Verweigert as fehler:
        print(f"REFUSED {fehler}", file=sys.stderr)
        sys.exit(2)
