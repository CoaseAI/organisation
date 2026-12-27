"""Querschnitt für Teil B: Jede Funktion mit Antwortform sah Erfolg und Verbot. Läuft nach den übrigen Tests; einzeln gestartet wird die Prüfung übersprungen."""
import ast
from pathlib import Path

from hilfe import BEOBACHTET, PLATTFORMEN_ORDNER, FirmaTest

PARALLEL = "zuletzt"  # S-426: braucht die Beobachtungen aller Prozesse (parallel_suite.py)

MODULE = ("launcher", "takt", "sitzung", "dashboard", "sicherung", "austausch", "cli", "prueflauf", "integration", "hr", "aussen",
          "messlauf", "zustimmung", "dauerauftrag")  # dauerauftrag: 0.14.0, Teil K2 (Weg des Architekten); hr: Eintrag 049, Wege für Menschen; aussen: Eintrag 052; messlauf und zustimmung (Takt-Schritte, Wege für Menschen): Eintrag 054


def wege():
    """Alle Funktionen dieser Module mit `@kern.antwortet`."""
    gefunden = []
    for modul in MODULE:
        baum = ast.parse(Path(PLATTFORMEN_ORDNER / f"{modul}.py").read_text(encoding="utf-8"))
        for knoten in baum.body:
            if isinstance(knoten, ast.FunctionDef) and any(ast.unparse(d) == "kern.antwortet" for d in knoten.decorator_list):
                gefunden.append(f"{modul}.{knoten.name}")
    return gefunden


class TeilB(FirmaTest):
    def test_es_gibt_die_erwarteten_wege(self):
        self.assertGreaterEqual(len(wege()), 15)  # Erfolg und Verbot je Weg prüft seit S-378 jede Suite für ihre Wege (abdeckung_suite.py)
