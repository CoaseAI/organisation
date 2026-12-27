"""S-732, Nachbesserung (Befunde 1 und 2 der Prüfung vom 05.12.): k1 (b) verlangt die Liste aller Stellen, die den Handelnden einer Meldung als „Gruender“
zuordnen, je Stelle mit Befund geändert oder unverändert und Begründung. Die Liste ist `STELLEN`; dieser Test sucht die Stellen im Code der Plattform
(`plattformen/*.py`) nach festen Regeln und verlangt, dass jede gefundene Stelle in der Liste steht und jede Zeile der Liste noch eine gefundene Stelle ist.
Eine neue Meldung mit derselben Zuordnung macht ihn rot, bis sie eingeordnet ist.

Regeln der Suche (Grenze: was keine dieser Formen hat, findet sie nicht, etwa ein Name aus einer Datei oder aus einer Variablen):
- R1: ein Wörterbuch mit dem Schlüssel `mensch:gruender` oder `gruender` und einem Text mit „Gruender“ (die Zuordnung selbst).
- R2: ein Text außerhalb von Docstrings mit „von Gruender“, „Gruender hat“, „durch Gruender“ oder „(Gruender)“ (Handlung Gruender zugeschrieben).
- R3: ein Aufruf von `kern.zuschreibung_architekt` (Stellen, die S-732 geändert hat).
- R4: ein f-String, der das Feld oder die Variable `mensch` als Handelnden in einen Text setzt (nicht in einem Befehl `--mensch …`, nicht als `mensch:…`).
Schlüssel einer Stelle: `<datei>::<Funktion>`, außerhalb einer Funktion `<datei>::<Name der Zuweisung>`."""
import ast
import inspect
import pathlib
import re
import unittest

import test_zuschreibung  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal

PLATTFORM = pathlib.Path(__file__).resolve().parents[1]
ZUSCHREIBUNG = re.compile(r"von Gruender|Gruender hat|durch Gruender|\(Gruender\)")
GEAENDERT, UNVERAENDERT = "geändert", "unverändert"
D = "WegDauerauftragUndGruender."
V = "WegVollmacht."

# Der Bericht nach k1 (b). `test`: der benannte Test in tests/test_zuschreibung.py, der den Meldungstext dieser Stelle prüft (nur bei geändert).
STELLEN = {
    "backlog.py::_verwerfen_melden": {
        "befund": GEAENDERT, "test": (D + "test_verwerfen_unter_dauerauftrag_nennt_architekt_und_dauerauftrag",
                                      V + "test_verwerfen_unter_vollmacht_nennt_architekt_und_vollmacht",
                                      D + "test_verwerfen_durch_den_gruender_bleibt_von_gruender"),
        "grund": "Meldung nach verwerfen (Anlass der Story, um Zeile 2659): Verwerfen geht unter Dauerauftrag (Umfang `verwerfen`), Vollmacht und Chat."},
    "backlog.py::_fortsetzen": {
        "befund": GEAENDERT, "test": (D + "test_fortsetzen_unter_dauerauftrag_nennt_architekt_und_dauerauftrag",
                                      D + "test_fortsetzen_durch_den_gruender_bleibt_von_gruender"),
        "grund": "Die Stelle um die alte Zeile 1862: Meldung an den T-PO nach fortsetzen; `story.fortsetzen` steht in dauerauftrag.HANDLUNGEN."},
    "cli.py::_verwerfer": {
        "befund": GEAENDERT, "test": (D + "test_verwerfen_unter_dauerauftrag_nennt_architekt_und_dauerauftrag",
                                      D + "test_abgebrochene_vormerkung_unter_dauerauftrag_nennt_die_grundlage"),
        "grund": "`./firma status` nennt, wer verworfen oder vorgemerkt hat; beides geht unter Dauerauftrag und Vollmacht."},
    "planung.py::_nicht_genannte_melden": {
        "befund": GEAENDERT, "test": (V + "test_planung_ohne_einheit_nennt_unter_vollmacht_den_architekten",
                                      V + "test_planung_ohne_einheit_durch_den_gruender_bleibt_bei_gruender"),
        "grund": "„Gruender hat beim Start nur … genannt“: Den Start einer Planung führt der Architekt unter Vollmacht aus."},
    "planung.py::_quelle": {
        "befund": GEAENDERT, "test": (V + "test_impuls_und_abgelehnte_freigabe_nennen_die_grundlage_aus_der_kette",),
        "grund": "Wer einen Impuls gegeben hat, in den Aufträgen `_auftrag_impulse`, `_auftrag_nach_start`, `_auftrag_vorlage`; Impulse gehen unter Vollmacht."},
    "takt.py::WARTEFRIST_MENSCHEN": {
        "befund": UNVERAENDERT,
        "grund": "S-763: Name des Wartenden im Text der Eskalation zu wartet_mensch („Gruender“ bzw. „das Sparring“). Wer wartet, ist hier der Mensch selbst, keine Zuschreibung einer Handlung. Kein Weg unter Dauerauftrag oder Vollmacht ändert den Wartenden."},
    "takt.py::_auftrag_ut": {
        "befund": GEAENDERT, "test": (D + "test_fortsetzen_unter_dauerauftrag_nennt_architekt_und_dauerauftrag",
                                      D + "test_fortsetzen_durch_den_gruender_bleibt_von_gruender"),
        "grund": "Auftrag an den T-UT nach einer Fortsetzung („Hinweis von Gruender“); Grundlage aus der Kettenzeile `backlog.fortsetzen_mensch`."},
    "takt.py::FORTGESETZT_VON": {
        "befund": GEAENDERT, "test": (D + "test_fortsetzen_durch_den_gruender_bleibt_von_gruender",),
        "grund": "Die Tafel selbst bleibt; `_auftrag_ut` nimmt sie nur noch, wenn die Kettenzeile keine Grundlage des Architekten trägt (k1 d)."},
    "takt.py::_defer_melden": {
        "befund": GEAENDERT, "test": (V + "test_impuls_und_abgelehnte_freigabe_nennen_die_grundlage_aus_der_kette",),
        "grund": "„Freigabe … wurde abgelehnt (gruender)“ an den Stab; Ablehnen einer Freigabe geht unter Vollmacht (E16-04)."},
    "takt.py::_vormerkung_abbrechen": {
        "befund": GEAENDERT, "test": (D + "test_abgebrochene_vormerkung_unter_dauerauftrag_nennt_die_grundlage",),
        "grund": "Meldung über eine abgebrochene Vormerkung (verwerfen --nach-lauf), die unter Dauerauftrag entstehen kann."},
    "cli.py::status": {
        "befund": GEAENDERT, "test": (D + "test_verwerfen_unter_dauerauftrag_nennt_architekt_und_dauerauftrag",
                                      D + "test_abgebrochene_vormerkung_unter_dauerauftrag_nennt_die_grundlage",
                                      D + "test_verwerfen_durch_den_gruender_bleibt_von_gruender"),
        "grund": "Die Zeilen „Verwerfen vorgemerkt“ und „Verworfen“ setzen den Handelnden über `_verwerfer` (oben), nicht mehr das Feld `mensch`."},
    # Unverändert: Hier wird kein Handelnder einer Meldung Gruender zugeordnet, oder nur Gruender kann so handeln.
    "aussen.py::NACH_DEM_ANLEGEN_VORAB": {
        "befund": UNVERAENDERT, "grund": "„Gruender hat für diese Planung ein Go vorab gesetzt“: Ein Go vorab setzt nur Gruender im eigenen Terminal "
                                        "(`planung.go-vorab` in dauerauftrag.NUR_TERMINAL; unter Vollmacht `vollmacht_ausnahme:c`, OFFEN S-477-9)."},
    "aussen.py::go_pruefung_vermerken": {
        "befund": UNVERAENDERT, "grund": "„Gruender hat eine Nachricht mit deinem Befund“: sagt, wer die Nachricht bekommt (an gruender), nicht, wer gehandelt hat."},
    "backlog.py::_verwerfen_pruefen": {
        "befund": UNVERAENDERT, "grund": "`mensch` geht nur in den Befehl `./firma verwerfen … --mensch <mensch>` der Weigerung (`_befehl_verwerfen`), keine Zuschreibung."},
    "backlog.py::lesen": {
        "befund": UNVERAENDERT, "grund": "Beschreibung des Werkzeugs `lesen` (Felder „Hinweis von Gruender“, „Verwerfung durch Gruender“), keine Meldung über eine Handlung; "
                                         "die Werkzeugtexte bleiben (wie OFFEN S-604)."},
    "cli.py::_aussen_text": {
        "befund": UNVERAENDERT, "grund": "„Abgelehnt (…)“ nimmt zuerst `bedient_von`; auf dem Weg des Architekten ist das `unternehmensarchitekt` "
                                         "(aussen._architekt_weg), `mensch` nur auf dem Weg des Menschen. Keine Zuordnung zu Gruender."},
    "cli.py::_parser": {
        "befund": UNVERAENDERT, "grund": "Hilfetexte der CLI („von Gruender erteilt“, „entschieden von Gruender“ als Beispiel eines Grundes), keine Meldung."},
    "cli.py::zustimmungen_befehl": {
        "befund": UNVERAENDERT, "grund": "Lesesicht `./firma zustimmungen --id`: zeigt die Kennung aus `freigaben.mensch` (in wessen Namen) roh, nicht „Gruender“, und "
                                         "verschickt nichts; der Weg steht in `freigaben.weg`. Keine Meldung im Sinn von k1 (a)."},
    "integration.py::_entwurf": {
        "befund": UNVERAENDERT, "grund": "„erarbeitet von Gruenders Firma“: Herkunft des Entwurfs (die Firma), nicht der Handelnde."},
    "kern.py::SCHEMA": {
        "befund": UNVERAENDERT, "grund": "Kommentar im Schema zu `go_von` gruender („Beginnen durch Gruender“): Ein Go gibt nur Gruender (X6, aussen._architekt_weg `nur_gruender_terminal`)."},
    "zustimmung.py::AUSNAHMEN": {
        "befund": UNVERAENDERT, "grund": "Regeltext „von Gruender benannt“: Quelle einer Regel, keine Meldung über eine Handlung."},
    "zustimmung.py::SONDERREGELN": {
        "befund": UNVERAENDERT, "grund": "Regeltext „Wort von Gruender“: Quelle einer Regel, keine Meldung über eine Handlung."},
}


def _namen(baum):
    """id(Knoten) → Schlüsselteil: Name der innersten Funktion, außerhalb von Funktionen der Name der Zuweisung auf oberster Ebene."""
    namen = {}
    for stmt in baum.body:
        ziel = "<modul>"
        if isinstance(stmt, ast.Assign) and isinstance(stmt.targets[0], ast.Name):
            ziel = stmt.targets[0].id
        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
            ziel = stmt.target.id
        for knoten in ast.walk(stmt):
            namen[id(knoten)] = ziel
    for funktion in ast.walk(baum):  # ast.walk geht in die Breite: Eine innere Funktion kommt nach der äußeren und überschreibt sie
        if isinstance(funktion, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for knoten in ast.walk(funktion):
                namen[id(knoten)] = funktion.name
    return namen


def _docstrings(baum):
    ids = set()
    for knoten in ast.walk(baum):
        if isinstance(knoten, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and knoten.body:
            erster = knoten.body[0]
            if isinstance(erster, ast.Expr) and isinstance(erster.value, ast.Constant) and isinstance(erster.value.value, str):
                ids.add(id(erster.value))
    return ids


def _ist_mensch(ausdruck):
    """Irgendwo im Ausdruck `mensch`, `x['mensch']` oder `x.get('mensch')` (auch in `a or x['mensch']` und `… if x['mensch'] else …`)."""
    for k in ast.walk(ausdruck):
        if isinstance(k, ast.Name) and k.id == "mensch":
            return True
        if isinstance(k, ast.Subscript) and isinstance(k.slice, ast.Constant) and k.slice.value == "mensch":
            return True
        if (isinstance(k, ast.Call) and isinstance(k.func, ast.Attribute) and k.func.attr == "get" and k.args
                and isinstance(k.args[0], ast.Constant) and k.args[0].value == "mensch"):
            return True
    return False


def stellen_in(datei, text):
    """{Schlüssel: {Regeln}} für eine Quelldatei."""
    baum = ast.parse(text)
    namen, docs, gefunden = _namen(baum), _docstrings(baum), {}

    def treffer(knoten, regel):
        gefunden.setdefault(f"{datei}::{namen.get(id(knoten), '<modul>')}", set()).add(regel)

    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.Dict):
            for schluessel, wert in zip(knoten.keys, knoten.values):
                if (isinstance(schluessel, ast.Constant) and schluessel.value in ("mensch:gruender", "gruender")
                        and isinstance(wert, ast.Constant) and isinstance(wert.value, str) and "Gruender" in wert.value):
                    treffer(knoten, "R1")
        elif isinstance(knoten, ast.Constant) and isinstance(knoten.value, str) and id(knoten) not in docs and ZUSCHREIBUNG.search(knoten.value):
            treffer(knoten, "R2")
        elif isinstance(knoten, ast.Call):
            funktion = knoten.func
            name = funktion.attr if isinstance(funktion, ast.Attribute) else getattr(funktion, "id", "")
            if name == "zuschreibung_architekt":
                treffer(knoten, "R3")
        elif isinstance(knoten, ast.JoinedStr):
            woerter = "".join(v.value for v in knoten.values if isinstance(v, ast.Constant) and isinstance(v.value, str))
            if "--mensch" in woerter or woerter.endswith("mensch:") or "mensch:" in woerter:
                continue
            if any(isinstance(v, ast.FormattedValue) and _ist_mensch(v.value) for v in knoten.values):
                treffer(knoten, "R4")
    return gefunden


def stellen():
    gefunden = {}
    for pfad in sorted(PLATTFORM.glob("*.py")):
        for schluessel, regeln in stellen_in(pfad.name, pfad.read_text(encoding="utf-8")).items():
            gefunden.setdefault(schluessel, set()).update(regeln)
    return gefunden


class S732BefundStellen(unittest.TestCase):
    def test_s732_befund_1_jede_stelle_mit_derselben_zuordnung_steht_im_bericht(self):
        gefunden = stellen()
        fehlt = {s: sorted(r) for s, r in gefunden.items() if s not in STELLEN}
        ueberholt = sorted(set(STELLEN) - set(gefunden))
        self.assertEqual((fehlt, ueberholt), ({}, []), "fehlt: nicht eingeordnete Stelle (Befund und Grund nachtragen); ueberholt: Zeile ohne Stelle")

    def test_s732_befund_1_jede_zeile_hat_befund_und_begruendung(self):
        for schluessel, zeile in STELLEN.items():
            with self.subTest(schluessel):
                self.assertIn(zeile["befund"], (GEAENDERT, UNVERAENDERT))
                self.assertTrue(zeile["grund"].strip())
                self.assertEqual(bool(zeile.get("test")), zeile["befund"] == GEAENDERT, "geändert genau dann, wenn ein Test den Meldungstext prüft")

    def test_s732_befund_1_geaenderte_stelle_nennt_den_architekten_und_hat_ihren_test(self):
        """k1 (b) zweiter Teil und (c): Jede geänderte Stelle ruft die Zuschreibung, oder sie geht über eine geänderte Stelle derselben Datei, die sie ruft
        (eine Tafel: jeder Leser ruft sie; eine Funktion: sie ruft eine solche Stelle). Jeder genannte Test existiert."""
        for schluessel, zeile in STELLEN.items():
            if zeile["befund"] != GEAENDERT:
                continue
            with self.subTest(schluessel):
                datei, name = schluessel.split("::")
                regeln = stellen_in(datei, (PLATTFORM / datei).read_text(encoding="utf-8"))
                if "R3" not in regeln.get(schluessel, set()):
                    rufend = [s for s, r in regeln.items() if "R3" in r and STELLEN.get(s, {}).get("befund") == GEAENDERT]
                    if callable(getattr(_modul(datei), name)):  # die Funktion ruft eine geänderte Stelle, die die Zuschreibung ruft
                        quelle = inspect.getsource(getattr(_modul(datei), name))
                        self.assertTrue([s for s in rufend if re.search(rf"\b{s.split('::')[1]}\(", quelle)], schluessel)
                    else:  # eine Tafel: Jede Funktion, die sie liest, ruft die Zuschreibung
                        baum = ast.parse((PLATTFORM / datei).read_text(encoding="utf-8"))
                        namen = _namen(baum)
                        leser = {f"{datei}::{namen[id(k)]}" for k in ast.walk(baum) if isinstance(k, ast.Name) and k.id == name and isinstance(k.ctx, ast.Load)}
                        self.assertTrue(leser, schluessel)
                        for s in leser:
                            self.assertIn("R3", regeln.get(s, set()), s)
                for test in zeile["test"]:
                    klasse, methode = test.split(".")
                    self.assertTrue(callable(getattr(getattr(test_zuschreibung, klasse), methode, None)), test)

    def test_s732_befund_1_gegenprobe_die_suche_findet_jede_form(self):
        quelle = '''
TAFEL = {"mensch:gruender": "Hinweis von Gruender"}


def a(von):
    """Docstring von Gruender zählt nicht."""
    return {"gruender": "Gruender"}.get(von, von)


def b():
    return "Story ist verworfen (Gruender)."


def c(auftrag):
    return kern.zuschreibung_architekt(auftrag)


def d(z, mensch):
    return f"Abgelehnt ({z['mensch']})"


def e(mensch):
    return [f"./firma verwerfen S-1 --mensch {mensch}", f"mensch:{mensch}", "Gruender bedient das"]
'''
        self.assertEqual(stellen_in("x.py", quelle), {"x.py::TAFEL": {"R1", "R2"}, "x.py::a": {"R1"}, "x.py::b": {"R2"}, "x.py::c": {"R3"},
                                                       "x.py::d": {"R4"}})


def _modul(datei):
    import importlib
    return importlib.import_module(datei[:-3])
