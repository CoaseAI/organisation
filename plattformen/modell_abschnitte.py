"""S-780 (F-215, Entscheidung 095): Die am häufigsten geänderten Abschnitte des Plattformmodells stehen je in einer eigenen Datei
`model/abschnitte/<schluessel>.yaml`, damit zwei Stories, die verschiedene Abschnitte ändern, nicht dieselbe Datei ändern. Geladen wird wie vorher ein
Verzeichnis: `model/platforms.yaml` und die Abschnitte zusammen. Es gibt keinen Standardwert: Eine fehlende Datei, ein doppelter Schlüssel (in einer Datei oder
über Dateien hinweg), ein fremder Schlüssel oder eine fremde YAML-Datei (`*.yaml`) im Ordner sind ein `ModellFehler`. Punktdateien wie `.DS_Store` und andere
Dateien übergeht der Abgleich; geladen werden ohnehin nur die Namen aus `ABSCHNITTE` (S-785). Ohne Importe der Plattform, damit auch Mac-Rest-Lauf und
Prüfskript des Messrechners sie nutzen. Die Plattform bleibt bei der Standardbibliothek: YAML liest wie in zustimmung.py ein Kindprozess (derselbe Interpreter);
PyYAML braucht nur, wer lädt. Checked by: tests/test_modell_abschnitte.py."""
import json
import subprocess
import sys
from pathlib import Path

# Die Schutzlisten gelten für den Ordner `model/abschnitte/*`. Wer einen Abschnitt hierher verlegt, zieht jede lesende Stelle des Schlüssels nach.
ABSCHNITTE = ("macos_tests", "messimage", "messrechner")
ORDNER = "abschnitte"

ZEITLIMIT_S = 60
# Der Kindprozess bekommt den Text der Datei als Daten und importiert nichts aus dem Arbeitsordner. PyYAML nähme bei einem doppelten Schlüssel still den letzten.
LESER = """\
import sys
sys.path = [p for p in sys.path if p]
import json
try:
    import yaml
except ImportError:
    sys.exit(3)
class Doppelt(Exception):
    pass
class Strikt(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        gesehen = set()
        for schluessel, _ in node.value:
            if not isinstance(schluessel, yaml.ScalarNode) or schluessel.tag == "tag:yaml.org,2002:merge":
                continue
            if (schluessel.tag, schluessel.value) in gesehen:
                raise Doppelt(schluessel.value)
            gesehen.add((schluessel.tag, schluessel.value))
        return super().construct_mapping(node, deep=deep)
try:
    antwort = {"daten": yaml.load(sys.stdin.buffer.read().decode("utf-8"), Loader=Strikt)}
except Doppelt as fehler:
    antwort = {"doppelt": fehler.args[0]}
sys.stdout.write(json.dumps(antwort, default=str))
"""


class ModellFehler(ValueError):
    def __init__(self, grund, **daten):
        super().__init__(" ".join([grund, *(f"{k}={v}" for k, v in daten.items())]))
        self.grund, self.daten = grund, daten


def lesen(pfad):
    """Eine Datei des Modells; ein doppelter Schlüssel in irgendeinem Verzeichnis ist ein Fehler."""
    pfad = Path(pfad)
    if not pfad.is_file():
        raise ModellFehler("modell_datei_fehlt", datei=pfad.name)
    try:
        lauf = subprocess.run([sys.executable, "-c", LESER], input=pfad.read_bytes(), capture_output=True, timeout=ZEITLIMIT_S)
    except (OSError, subprocess.TimeoutExpired):
        raise ModellFehler("modell_datei_unlesbar", datei=pfad.name) from None
    if lauf.returncode == 3:
        raise ModellFehler("pyyaml_fehlt")
    if lauf.returncode != 0:
        raise ModellFehler("modell_datei_unlesbar", datei=pfad.name)
    antwort = json.loads(lauf.stdout)
    if "doppelt" in antwort:
        raise ModellFehler("modell_schluessel_doppelt", datei=pfad.name, schluessel=antwort["doppelt"])
    return antwort["daten"]


def abschnitt(model, schluessel):
    """Der Wert eines ausgelagerten Abschnitts. Seine Datei nennt genau diesen einen Schlüssel."""
    datei = Path(model) / ORDNER / f"{schluessel}.yaml"
    inhalt = lesen(datei)
    if not isinstance(inhalt, dict) or list(inhalt) != [schluessel]:
        raise ModellFehler("modell_abschnitt_fremd", datei=datei.name)
    return inhalt[schluessel]


def laden(model):
    """`platforms` des Modells im Ordner `model`: platforms.yaml und alle Abschnitte."""
    model = Path(model)
    daten = lesen(model / "platforms.yaml")
    if not isinstance(daten, dict):
        raise ModellFehler("modell_abschnitt_fremd", datei="platforms.yaml")
    erwartet = {f"{s}.yaml" for s in ABSCHNITTE}
    fremd = sorted(p.name for p in (model / ORDNER).glob("*.yaml") if not p.name.startswith(".") and p.name not in erwartet)
    if fremd:
        raise ModellFehler("modell_abschnitt_fremd", datei=fremd[0])
    for schluessel in ABSCHNITTE:
        if schluessel in daten:
            raise ModellFehler("modell_schluessel_doppelt", datei="platforms.yaml", schluessel=schluessel)
        daten[schluessel] = abschnitt(model, schluessel)
    return daten
