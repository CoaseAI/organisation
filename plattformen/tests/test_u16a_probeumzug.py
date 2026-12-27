"""U16a (Umzug WSL): Probeumzug vorbereiten. Ports-Prüfung als statischer Scan, MCP nur über stdio, Anleitung mit Tor und Abbruch.

Der Scan liest jede Python-Datei des Produkts (ohne Tests) mit `ast` und meldet jede Stelle, an der ein Dienst auf einem Port oder Socket lauschen
könnte. Texte und Kommentare zählen nicht. Python-Code in Textkonstanten (etwa `prueflauf.NETZ_PROBE`) und fremde Programme (sshd, Claude Code)
erfasst er nicht; das misst der Architekt auf WSL (OFFEN.md, U16a-M1). Kein Prozessstart, kein Netz, kein Socket.
"""
import ast
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "plattformen"))

import profile as profile_modul  # noqa: E402  plattformen/profile.py (PYTHONPATH zeigt auf plattformen/)
import sicherung  # noqa: E402

WURZELN = ("plattformen", "bootstrap", "paket", "operator")
_ORDNER_OHNE = {"tests", "linux_tests", "linux_systemd_tests", "__pycache__"}

_SERVER_MODULE = {"socketserver", "http.server", "xmlrpc.server", "wsgiref.simple_server"}
_SERVER_AUS_PAKET = {("http", "server"), ("xmlrpc", "server")}
_AUFRUFE = {"bind", "listen", "serve_forever", "create_server", "start_server", "start_unix_server", "create_unix_server"}
_KLASSEN = {"HTTPServer", "ThreadingHTTPServer", "TCPServer", "ThreadingTCPServer", "UDPServer", "ThreadingUDPServer", "UnixStreamServer",
            "UnixDatagramServer", "SimpleXMLRPCServer", "WSGIServer"}


def _ist_testdatei(name):
    return (name.startswith("test_") and name.endswith(".py")) or name.endswith("_test.py") or name == "conftest.py"


def _dateien(wurzel=REPO):
    """Jede Datei *.py unter den WURZELN, sortiert, relativ zu `wurzel` mit `/`. Ohne Tests, ohne symbolische Verweise."""
    wurzel = Path(wurzel)
    gefunden = []
    for teil in WURZELN:
        start = wurzel / teil
        if not start.is_dir() or start.is_symlink():
            continue
        for ordner, unterordner, namen in os.walk(start, followlinks=False):
            unterordner[:] = [u for u in unterordner if u not in _ORDNER_OHNE and not (Path(ordner) / u).is_symlink()]
            for name in namen:
                pfad = Path(ordner) / name
                if not name.endswith(".py") or _ist_testdatei(name) or pfad.is_symlink():
                    continue
                relativ = pfad.relative_to(wurzel)
                if _ORDNER_OHNE & set(relativ.parts[:-1]):
                    continue
                gefunden.append(relativ.as_posix())
    return sorted(gefunden)


def _plattform_module(wurzel):
    """Namen der Module direkt unter `<wurzel>/plattformen/` (Dateien *.py und Pakete)."""
    ordner = Path(wurzel) / "plattformen"
    if not ordner.is_dir():
        return set()
    return {p.stem for p in ordner.glob("*.py")} | {p.name for p in ordner.iterdir() if p.is_dir() and (p / "__init__.py").is_file()}


def _gebundene_plattform_module(baum, module):
    """Namen, die in dieser Datei als Import eines Moduls aus plattformen/ gebunden sind (Antwort des Architekten 10.12., 18:10, Punkt 1)."""
    namen = set()
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.Import):
            for alias in knoten.names:
                if "." not in alias.name and alias.name in module:
                    namen.add(alias.asname or alias.name)
        elif isinstance(knoten, ast.ImportFrom) and knoten.level == 0 and knoten.module == "plattformen":
            for alias in knoten.names:
                if alias.name in module:
                    namen.add(alias.asname or alias.name)
    return namen


def _treffer(baum, module):
    gebunden = _gebundene_plattform_module(baum, module)
    funde = []
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.Import):
            for alias in knoten.names:
                if alias.name in _SERVER_MODULE:
                    funde.append((knoten.lineno, knoten.col_offset, f"import {alias.name}"))
        elif isinstance(knoten, ast.ImportFrom) and knoten.level == 0 and knoten.module:
            if knoten.module in _SERVER_MODULE:
                funde.append((knoten.lineno, knoten.col_offset, f"import {knoten.module}"))
            for alias in knoten.names:
                if (knoten.module, alias.name) in _SERVER_AUS_PAKET:
                    funde.append((knoten.lineno, knoten.col_offset, f"import {knoten.module}.{alias.name}"))
        elif isinstance(knoten, ast.Call) and isinstance(knoten.func, ast.Attribute) and knoten.func.attr in _AUFRUFE:
            empfaenger = knoten.func.value
            if knoten.func.attr == "listen" and isinstance(empfaenger, ast.Name) and empfaenger.id in gebunden:
                continue  # z. B. planpruefung.listen(...): Prüfliste eines Plattformmoduls, kein Socket
            funde.append((knoten.lineno, knoten.col_offset, f"aufruf {knoten.func.attr}"))
        if isinstance(knoten, ast.Name) and knoten.id in _KLASSEN:
            funde.append((knoten.lineno, knoten.col_offset, f"klasse {knoten.id}"))
        elif isinstance(knoten, ast.Attribute) and knoten.attr in _KLASSEN:
            funde.append((knoten.lineno, knoten.col_offset, f"klasse {knoten.attr}"))
    return sorted(funde)


def _fundstellen(dateien, wurzel=REPO):
    """Texte `<pfad>:<zeile>: <art>` in Reihenfolge der Dateien und Zeilen; nicht lesbare Dateien als `<pfad>: nicht lesbar` (fail-closed)."""
    wurzel = Path(wurzel)
    module = _plattform_module(wurzel)
    ergebnis = []
    for pfad in dateien:
        try:
            baum = ast.parse((wurzel / pfad).read_text(encoding="utf-8"), filename=pfad)
        except (OSError, UnicodeDecodeError, SyntaxError):
            ergebnis.append(f"{pfad}: nicht lesbar")
            continue
        ergebnis.extend(f"{pfad}:{zeile}: {art}" for zeile, _, art in _treffer(baum, module))
    return ergebnis


def _schreiben(wurzel, relativ, text):
    pfad = Path(wurzel) / relativ
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(text, encoding="utf-8")


class Ports(unittest.TestCase):
    def test_u16a_kein_dienst_lauscht_auf_einem_port(self):
        self.assertEqual(_fundstellen(_dateien()), [])

    def test_u16a_suche_findet_jedes_muster(self):
        faelle = [
            ("import socketserver\n", "import socketserver"),
            ("import http.server\n", "import http.server"),
            ("import xmlrpc.server\n", "import xmlrpc.server"),
            ("import wsgiref.simple_server\n", "import wsgiref.simple_server"),
            ("from http import server\n", "import http.server"),
            ("from xmlrpc import server\n", "import xmlrpc.server"),
            ("from socketserver import BaseServer\n", "import socketserver"),
        ]
        faelle += [(f"s.{name}(1)\n", f"aufruf {name}") for name in sorted(_AUFRUFE)]
        faelle += [(f"x = {name}\n", f"klasse {name}") for name in sorted(_KLASSEN)]
        faelle += [(f"x = m.{name}\n", f"klasse {name}") for name in sorted(_KLASSEN)]
        with tempfile.TemporaryDirectory() as tmp:
            for nummer, (code, art) in enumerate(faelle):
                with self.subTest(art=art, code=code):
                    relativ = f"plattformen/fall_{nummer}.py"
                    _schreiben(tmp, relativ, "# Kopf\n\n" + code)
                    self.assertEqual(_fundstellen([relativ], tmp), [f"{relativ}:3: {art}"])
            _schreiben(tmp, "plattformen/kaputt.py", "def (:\n")
            self.assertEqual(_fundstellen(["plattformen/kaputt.py"], tmp), ["plattformen/kaputt.py: nicht lesbar"])
            _schreiben(tmp, "plattformen/ohne.py", 'import socket\nsocket.socket().connect(("x", 1))\ntext = "bind"\n# listen\n')
            self.assertEqual(_fundstellen(["plattformen/ohne.py"], tmp), [])

    def test_u16a_listen_eines_plattformmoduls_ist_kein_treffer(self):
        with tempfile.TemporaryDirectory() as tmp:
            _schreiben(tmp, "plattformen/planpruefung.py", "def listen(gegenstand):\n    return []\n")
            for kopf, aufruf in (("import planpruefung\n", "planpruefung.listen(x)\n"), ("from plattformen import planpruefung\n", "planpruefung.listen(x)\n"),
                                 ("import planpruefung as pp\n", "pp.listen(x)\n")):
                with self.subTest(kopf=kopf):
                    _schreiben(tmp, "plattformen/nutzer.py", kopf + aufruf)
                    self.assertEqual(_fundstellen(["plattformen/nutzer.py"], tmp), [])

    def test_u16a_listen_auf_fremdem_namen_ist_treffer(self):
        with tempfile.TemporaryDirectory() as tmp:
            _schreiben(tmp, "plattformen/planpruefung.py", "def listen(gegenstand):\n    return []\n")
            _schreiben(tmp, "plattformen/nutzer.py", "import planpruefung\ns.listen(5)\n")
            self.assertEqual(_fundstellen(["plattformen/nutzer.py"], tmp), ["plattformen/nutzer.py:2: aufruf listen"])
            _schreiben(tmp, "plattformen/nutzer.py", "import socket\nsocket.listen(5)\n")
            self.assertEqual(_fundstellen(["plattformen/nutzer.py"], tmp), ["plattformen/nutzer.py:2: aufruf listen"])

    def test_u16a_suche_umfasst_die_module(self):
        dateien = _dateien()
        for pfad in ("plattformen/mcp_stdio.py", "plattformen/server.py", "plattformen/linux_pruefort/linux_pruefort.py", "plattformen/messrechner/messrechner.py",
                     "bootstrap/spawn.py", "bootstrap/erzeugen.py", "paket/firma_gruenden.py", "operator/beobachten.py"):
            self.assertIn(pfad, dateien)
        for pfad in dateien:
            self.assertFalse(pfad.startswith(("plattformen/tests/", "bootstrap/tests/", "plattformen/linux_tests/")), pfad)
            self.assertFalse(pfad.rsplit("/", 1)[-1].startswith("test_"), pfad)
        with tempfile.TemporaryDirectory() as tmp:
            for relativ in ("plattformen/tests/x.py", "plattformen/a/test_x.py", "plattformen/a/conftest.py", "plattformen/a/x_test.py", "plattformen/a/gut.py"):
                _schreiben(tmp, relativ, "x = 1\n")
            self.assertEqual(_dateien(tmp), ["plattformen/a/gut.py"])

    def test_u16a_mcp_nur_ueber_stdio(self):
        self.assertTrue(profile_modul.PROFILE)
        for name in profile_modul.PROFILE:
            with self.subTest(profil=name):
                server = profile_modul.mcp_konfig(name, "python3", "plattformen", {})["mcpServers"]
                for plattform, eintrag in server.items():
                    self.assertEqual(eintrag["type"], "stdio", plattform)
                    self.assertEqual(set(eintrag), {"type", "command", "args", "env"}, plattform)
                    self.assertTrue(eintrag["args"][0].endswith("server.py"), plattform)
                    self.assertNotIn("url", eintrag)


ANFANG = "**U16a (Umzug WSL): Probeumzug nach Main.**"


def _abschnitt():
    zeilen = (REPO / "bootstrap" / "repo-inhalt-und-sicherung.md").read_text(encoding="utf-8").splitlines()
    for i, zeile in enumerate(zeilen):
        if zeile.startswith(ANFANG):
            ende = next((j for j in range(i + 1, len(zeilen)) if zeilen[j].startswith("## ")), len(zeilen))
            return "\n".join(zeilen[i:ende])
    return None


class Anleitung(unittest.TestCase):
    def _text(self):
        text = _abschnitt()
        self.assertIsNotNone(text, f"Abschnitt {ANFANG} fehlt in bootstrap/repo-inhalt-und-sicherung.md")
        return text

    def test_u16a_anleitung_nennt_tor_und_schritte(self):
        text = self._text()
        for wort in ("./firma umgebung pruefen", "/usr/bin/bwrap", "107", "org-linux-voll", "coase-linuxlauf", "takt_plist", "./firma sichern",
                     "/usr/local/bin/python3", "--aus-sicherung", "./firma stop", "./firma pruefen", "systemctl --user enable --now", "./firma waechter",
                     "./firma einspielen", "db_sicherungen", "ss -ltnup", "Rückweg", "Abbruch", "U16b"):
            self.assertIn(wort, text)
        self.assertNotEqual(text.find("./firma stop", text.index("--aus-sicherung")), -1, "./firma stop fehlt nach dem ersten --aus-sicherung")

    def test_u16a_anleitung_ohne_rechnerpfade(self):
        text = self._text()
        for verboten in ("/home/", "/Users/", "/private/"):
            self.assertNotIn(verboten, text)

    def test_u16a_start_md_verweist(self):
        text = (REPO / "bootstrap" / "START.md").read_text(encoding="utf-8")
        self.assertIn("„U16a“", text)
        self.assertIn("Probeumzug", text)
        self.assertLess(len(text.splitlines()), 130)
        self.assertNotIn("/home/", text)

    def test_u16a_stop_zieht_nicht_mit(self):
        self.assertIn("STOP", sicherung.LAUFZEIT_OHNE)


if __name__ == "__main__":
    unittest.main()
