"""S-807 (F-220:k1): Rechner aus der Konfiguration, Architektur aus platform.machine(), Auswertung je Rechner mit Grenze Mac/Main (13.12. 13:07Z)."""
import contextlib
import contextvars
import io
import json
import os
import platform
import subprocess
import sys
import unittest
from contextlib import contextmanager
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest
from terminal import im_terminal

import cli
import bus
import container_lauf
import dauerauftrag
import handlung_weg
import kern
import lastschreiber
import nachweis
import vollmacht

CLI = str(PLATTFORMEN_ORDNER / "cli.py")
ART = "container_lauf.rechner_setzen"
VORAB = "container_lauf.rechner_setzen_vorab"  # O168r (k3): der Nachweis vor dem os.replace
# O168 (k5): `rechner_tun` aus umzug/einrichten.sh bis O168 (Basis ba321350), Wort für Wort; gegen diesen Text prüft `O168Setzen` die Byte-Gleichheit.
RECHNER_TUN_BIS_O168 = """import json
import os
import sys
import tempfile

p = sys.argv[1]
with open(p, encoding="utf-8") as f:
    d = json.load(f)
if not isinstance(d, dict):
    sys.exit(3)
d["rechner"] = os.environ["RECHNER_KENNUNG"]
modus = os.stat(p).st_mode & 0o777
fd, tmp = tempfile.mkstemp(dir=os.path.dirname(p), prefix=".konfiguration-", suffix=".tmp")
try:
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(json.dumps(d, indent=2, ensure_ascii=False) + "\\n")
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, modus)
    os.replace(tmp, p)
except BaseException:
    try:
        os.unlink(tmp)
    except FileNotFoundError:
        pass
    raise
"""


class RechnerAusKonfiguration(FirmaTest):
    def test_negativ_ohne_schluessel_rechner_verweigert_ohne_standard(self):
        """BF-428 (fail-closed): Fehlt `rechner`, gilt nie still der Firmen-Mac; Verweigerung `konfiguration_fehlt` mit Schlüssel rechner, auch über RECHNER."""
        kern.json_schreiben(kern.konfiguration_pfad(), {})
        with self.assertRaises(kern.Verweigert) as fehler:
            container_lauf.rechner_aus_konfiguration()
        self.assertEqual(fehler.exception.grund, "konfiguration_fehlt")
        with self.assertRaises(kern.Verweigert) as fehler:
            container_lauf.RECHNER
        self.assertEqual(fehler.exception.grund, "konfiguration_fehlt")
        self.assertFalse(hasattr(container_lauf, "RECHNER_STANDARD"))

    def test_mit_eintrag_firmen_mac_gilt_er(self):
        self.assertEqual(container_lauf.rechner_aus_konfiguration(), "firmen-mac")  # die Testumgebung (hilfe.py) setzt rechner ausdrücklich

    def test_eintrag_rechner_gilt(self):
        kern.konfiguration_setzen(rechner="main")
        self.assertEqual(container_lauf.rechner_aus_konfiguration(), "main")

    def test_leerer_oder_falscher_eintrag_verweigert(self):
        for wert in ("", "  ", None, 5):
            kern.konfiguration_setzen(rechner=wert)
            with self.assertRaises(kern.Verweigert) as fehler:
                container_lauf.rechner_aus_konfiguration()
            self.assertEqual(fehler.exception.grund, "konfiguration_ungueltig")

    def test_architektur_kommt_aus_platform_machine(self):
        self.assertEqual(container_lauf.RECHNER_ARCHITEKTUR, platform.machine())
        self.assertEqual(container_lauf.DOCKER_ARCHITEKTUR, "arm64")  # der Pin des Mess-Images (Docker nur auf dem Mac) bleibt davon unberührt


class AuswertungMacMain(FirmaTest):
    def test_grenze_und_leerer_rechner(self):
        von = lastschreiber.rechner_von
        vor, nach = "2026-12-13T13:06:59+00:00", "2026-12-13T13:07:00+00:00"
        self.assertEqual(von("", vor), "firmen-mac")  # alt: leer vor der Grenze ist der Mac
        self.assertEqual(von("firmen-mac", vor), "firmen-mac")
        self.assertEqual(von("firmen-mac", nach), "main")  # ab der Grenze misst Main
        self.assertEqual(von("", nach), lastschreiber.OHNE_RECHNER)  # leer gilt nicht mehr als Mac
        self.assertEqual(von(None, "2026-12-14T08:00:00+00:00"), lastschreiber.OHNE_RECHNER)
        self.assertEqual(von("main", nach), "main")
        self.assertEqual(von("rechner-beispiel-3", vor), "rechner-beispiel-3")
        self.assertEqual(von("", None), lastschreiber.OHNE_RECHNER)  # ohne Zeitpunkt nie Mac

    def test_auswerten_trennt_mac_und_main(self):
        db = kern.verbinden()
        zeilen = (("ML-1", "2026-12-13T12:00:00+00:00", "firmen-mac"), ("ML-2", "2026-12-13T14:00:00+00:00", "main"),
                  ("ML-3", "2026-12-13T14:05:00+00:00", "firmen-mac"), ("ML-4", "2026-12-14T09:00:00+00:00", ""))
        for kennung, angefordert, rechner in zeilen:
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, grund, angefordert_von, angefordert, gestartet, "
                       "beendet, auswahl, rechner, ursprung) VALUES (?, 'organisation', 'S-1', 1, 'O1', ?, 'org-modell', 'gruen', '', 'x', ?, ?, ?, '', ?, '')",
                       (kennung, "a" * 40, angefordert, angefordert, angefordert, rechner))
        db.close()
        schluessel = {(z["tag"], z["rechner"]): z["laeufe"] for z in lastschreiber.auswerten()["tage"]}
        self.assertEqual(schluessel, {("2026-12-13", "firmen-mac"): 1, ("2026-12-13", "main"): 2, ("2026-12-14", lastschreiber.OHNE_RECHNER): 1})


class ArchitekturJeMesslauf(FirmaTest):
    """S-839 (F-220:k1, AS-456): Jeder Messlauf speichert seine Architektur in `messlaeufe.architektur`."""

    def test_spalte_und_schritt(self):
        db = kern.verbinden()
        spalten = {z["name"] for z in db.execute("PRAGMA table_info(messlaeufe)")}
        schritte = {z["name"] for z in db.execute("SELECT name FROM migrationen")}
        db.close()
        self.assertIn("architektur", spalten)
        self.assertIn("260_messlauf_architektur", schritte)

    def test_architektur_gespeichert_lokal_aus_platform_machine(self):
        import messlauf
        with kern.transaktion() as db:
            kennung = messlauf._anlegen(db, {"id": "S-1", "runde": 1, "team": "O1"}, "x", "organisation", "a" * 40, "org-modell", [], vergleich="mac")["id"]
            zeile = db.execute("SELECT rechner, architektur FROM messlaeufe WHERE id = ?", (kennung,)).fetchone()
        self.assertEqual(zeile["architektur"], platform.machine())
        self.assertEqual(zeile["architektur"], container_lauf.RECHNER_ARCHITEKTUR)
        self.assertEqual(zeile["rechner"], container_lauf.RECHNER)

    def test_messlaeufe_zeigt_architektur_in_liste_und_einzelansicht(self):
        """S-840 (F-220:k1 a): Das Werkzeug `messlaeufe` (Liste und Einzelansicht) nennt `architektur` und `rechner` je Lauf."""
        import messlauf
        with kern.transaktion() as db:
            kennung = messlauf._anlegen(db, {"id": "S-1", "runde": 1, "team": "O1"}, "x", "organisation", "b" * 40, "org-modell", [], vergleich="mac")["id"]
            db.execute("UPDATE messlaeufe SET rechner = 'main', architektur = 'x86_64' WHERE id = ?", (kennung,))
        liste = messlauf._liste("S-1")["messlaeufe"]
        zeile = next(z for z in liste if z["id"] == kennung)
        self.assertEqual((zeile["rechner"], zeile["architektur"]), ("main", "x86_64"))
        einzeln = messlauf._liste("", kennung)["messlauf"]
        self.assertEqual((einzeln["rechner"], einzeln["architektur"]), ("main", "x86_64"))

    def test_fernlauf_mit_architektur_des_messrechners(self):
        import messlauf
        import test_messpacht as pacht
        eintrag = {**pacht.EINTRAG, "architektur": "x86_64"}
        modell = {"platforms": {**pacht.MODELL["platforms"], "messrechner": [eintrag]}}
        self.assertEqual(messlauf._fern_architektur(modell, eintrag["kennung"]), "x86_64")
        self.assertEqual(messlauf._fern_architektur(modell, "unbekannt"), "")
        kern.konfiguration_setzen(messlauf_fernvergabe=True)
        zeile = {"id": "ML-901", "produkt": "probe", "story": "S-1", "runde": 1, "team": "O1", "commit_hash": "a" * 40, "pruefung": "p",
                 "angefordert_von": "takt", "angefordert": "2026-01-01T00:00:00+00:00", "begonnen": kern.jetzt_iso(), "befund": "", "auswahl": "", "vergleich": ""}
        with kern.transaktion() as db:
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert, begonnen, rechner, architektur) "
                       "VALUES ('ML-901', 'probe', 'S-1', 1, 'O1', ?, 'p', 'laeuft', 'takt', ?, ?, 'main', 'arm64')", ("a" * 40, zeile["angefordert"], zeile["begonnen"]))
        self.assertEqual(messlauf.pacht_vergeben(modell, "ML-901", zeile, pruefen=lambda *_: None)["kennung"], eintrag["kennung"])
        with kern.transaktion() as db:
            lauf = db.execute("SELECT rechner, architektur FROM messlaeufe WHERE id = 'ML-901'").fetchone()
        self.assertEqual((lauf["rechner"], lauf["architektur"]), (eintrag["kennung"], "x86_64"))


class SuitenzeitenKernbudgetNachweis(FirmaTest):
    """S-839 (F-220:k1 Teil 2): Suitenzeiten und Kernbudget werten nicht je Rechner aus; sie lesen `messlaeufe` nie. Beide halten ihren Stand lokal je Rechner
    unter `laufzeit/` (`suitenzeiten/<prüfung>.json`, `kernbudget/stand.db`); eine Trennung Mac/Main über `lastschreiber.rechner_von` ist dort nicht nötig.
    Die einzige Auswertung je Rechner ist `lastschreiber.auswerten` (Test oben)."""

    def quelltext(self, name):
        from pathlib import Path
        return (Path(__file__).resolve().parent.parent / name).read_text(encoding="utf-8")

    def test_kernbudget_und_suitenzeiten_lesen_keine_messlaeufe_und_keinen_rechner(self):
        import re
        for name in ("kernbudget.py", "parallel_suite.py"):
            text = self.quelltext(name)
            with self.subTest(modul=name):
                self.assertNotIn("FROM messlaeufe", text)
                self.assertNotIn("INTO messlaeufe", text)
                self.assertIsNone(re.search(r"\brechner_von\b|container_lauf\.RECHNER\b|messrechner", text))

    def test_suitenzeiten_pfad_ist_je_pruefung_lokal(self):
        import parallel_suite
        pfad = parallel_suite.zeiten_pfad("org-modell")
        self.assertEqual((pfad.parent.name, pfad.name), ("suitenzeiten", "org-modell.json"))


# --- O168 (OPL-168): `./firma rechner setzen <kennung>` und `./firma rechner zeigen` -----------------------------------------------------------------
# Am alten Stand (Basis ba321350) kennt der Parser `rechner` nicht (argparse endet mit SystemExit 2) und `container_lauf` hat weder `rechner_setzen_mensch`
# noch `rechner_zeigen` noch `rechner_schreiben`: Jeder Test der Klassen O168… ist dort rot (Fehler im Aufruf `firma`), Begründung je Test in Ergebnisdatei der Umsetzung.

class _O168(FirmaTest):
    def firma(self, *argumente):
        """Ein Aufruf der CLI im selben Prozess, in einer eigenen Kopie des Kontexts wie ein eigener Prozess (wie `test_architektweg.WegTest.firma`)."""
        ausgabe = io.StringIO()
        with contextlib.redirect_stdout(ausgabe):
            code = contextvars.copy_context().run(cli.main, list(argumente))
        return code, ausgabe.getvalue()

    def setzen(self, kennung="main", *mehr):
        return self.firma("rechner", "setzen", kennung, "--mensch", "gruender", *mehr)

    def daten(self, text):
        return json.loads(text.split("\n", 1)[1])

    def konfiguration(self, inhalt):
        kern.konfiguration_pfad().write_text(inhalt, encoding="utf-8")
        return kern.konfiguration_pfad().read_bytes()

    def stand(self):
        pfad = kern.konfiguration_pfad()
        return (pfad.stat().st_ino, pfad.stat().st_mtime_ns, pfad.read_bytes()) if pfad.exists() else None

    def temp_dateien(self):
        return sorted(p.name for p in kern.laufzeit().iterdir() if p.name.endswith(".tmp"))

    def gesetzt(self):
        return [e for e in self.kette() if e["art"] == ART and e["ergebnis"] == "DECIDED"]

    @contextmanager
    def architekt_sitzung(self):
        """Die Session des Architekten außerhalb der Firma (wie `test_architektweg.WegTest.architekt_sitzung`): kein Agent der Firma, CLAUDECODE, kein Terminal."""
        werte = {k: v for k, v in os.environ.items() if k not in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ", "COASE_SITZUNG")}
        with mock.patch.dict(os.environ, {**werte, "CLAUDECODE": "1"}, clear=True), kern.im_kontext(None):
            yield


class O168Setzen(_O168):
    """k1: derselbe atomare Schreibweg wie `rechner_tun` (eine Funktion in der Plattform), byte-gleich, idempotent, Exit 3 bei Nicht-Objekt, Format der
    Kennung, Kettenzeile; k2 (Teil): auch unter STOP."""

    def test_s168_k1_setzen_neu_mit_kettenzeile(self):
        self.konfiguration('{"rechner": "firmen-mac", "lauf_deckel_usd": 8}')
        with self.als(None):
            code, text = self.setzen("main")
        self.assertEqual(code, 0, text)
        self.assertTrue(text.startswith("DECIDED\n"), text)
        self.assertEqual(self.daten(text), {"rechner": "main", "ergebnis": container_lauf.GESETZT})
        self.assertEqual(json.loads(kern.konfiguration_pfad().read_text(encoding="utf-8")), {"rechner": "main", "lauf_deckel_usd": 8}, "andere Schlüssel bleiben")
        self.assertEqual(container_lauf.rechner_aus_konfiguration(), "main", "der Wert gilt dort, wo die Plattform ihn liest")
        zeilen = self.gesetzt()
        self.assertEqual(len(zeilen), 1)
        e = zeilen[0]
        self.assertEqual((e["agent"], e["art_akteur"], e["beleg"], e["herkunft"], e["wie"]["befehl"]), ("mensch:gruender", "mensch", "tty", "terminal", "rechner setzen"))
        self.assertEqual(e["daten"], {"rechner": "main", "vorher": "firmen-mac", "datei": "laufzeit/konfiguration.json"})
        self.assertEqual(nachweis.auskunft_luecken(e), [])
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_s168_k1_idempotent_schon_da_ohne_schreiben(self):
        self.konfiguration('{"rechner": "main", "anders": 1}')
        os.utime(kern.konfiguration_pfad(), ns=(10**18, 10**18))
        vorher, ab = self.stand(), len(self.kette())
        with self.als(None):
            code, text = self.setzen("main")
        self.assertEqual(code, 0, text)
        self.assertEqual(self.daten(text), {"rechner": "main", "ergebnis": container_lauf.SCHON_DA})
        self.assertEqual(self.stand(), vorher, "kein Schreiben: Inode, Zeitstempel und Inhalt bleiben")
        self.assertEqual(self.kette()[ab:], [], "keine Zeile in der Kette")
        with self.als(None):
            self.assertEqual(self.setzen("rechner-beispiel-3")[0], 0)
            self.assertEqual(self.daten(self.setzen("rechner-beispiel-3")[1])["ergebnis"], container_lauf.SCHON_DA, "zweimal dasselbe: beim zweiten Mal schon da")
        self.assertEqual(len(self.gesetzt()), 1)

    def test_s168_k1_rechte_der_datei_bleiben_und_keine_temp_datei(self):
        self.konfiguration("{}")
        for modus in (0o640, 0o600, 0o644):
            with self.subTest(modus=oct(modus)):
                kern.konfiguration_pfad().chmod(modus)
                with self.als(None):
                    self.assertEqual(self.setzen(f"rechner-{modus:o}")[0], 0)
                self.assertEqual(kern.konfiguration_pfad().stat().st_mode & 0o777, modus, "Rechte der Datei bleiben")
                self.assertEqual(self.temp_dateien(), [], "keine temporäre Datei bleibt")

    def test_s168_k1_negativ_abbruch_beim_ersetzen_alte_datei_ganz_ohne_temp(self):
        vorher = self.konfiguration('{"rechner": "firmen-mac"}')
        with self.als(None), mock.patch.object(container_lauf.os, "replace", side_effect=OSError("Platte voll")):
            code, text = self.setzen("main")
        self.assertEqual(code, 1, text)
        self.assertTrue(text.startswith("REFUSED interner_fehler:OSError"), text)
        self.assertEqual(kern.konfiguration_pfad().read_bytes(), vorher, "die alte Datei bleibt ganz")
        self.assertEqual(self.temp_dateien(), [], "keine temporäre Datei bleibt")
        self.assertEqual(self.gesetzt(), [], "nichts Geschehenes in der Kette")

    def test_s168_k1_byte_gleich_zu_rechner_tun(self):
        """Dieselben Bytes und Rechte wie `rechner_tun` bis O168 (`RECHNER_TUN_BIS_O168`, ausgeführt wie im Skript: `python3 -I - <Datei>`, Kennung über die
        Umgebung), für Objekte mit Umlauten, Verschachtelung, Reihenfolge, Leerraum und einem anderen Wert für `rechner`."""
        faelle = ('{}', '{"anders": 1}', '{"z": 1, "a": [1, 2.5, "x"], "ä": "ö €", "n": {"t": true, "f": null}}',
                  '  {"rechner": "firmen-mac", "lauf_deckel_usd": 8, "git_identitaet": {"name": "coaseAI Firma"}}\n\n', '{"x":"\\u00e9\\n"}',
                  '{"rechner": 5, "b": 2, "a": 1}')
        for inhalt in faelle:
            with self.subTest(inhalt=inhalt):
                referenz = self.home / "referenz" / "konfiguration.json"
                referenz.parent.mkdir(exist_ok=True)
                referenz.write_text(inhalt, encoding="utf-8")
                referenz.chmod(0o640)
                lauf = subprocess.run([sys.executable, "-I", "-", str(referenz)], input=RECHNER_TUN_BIS_O168, capture_output=True, text=True,
                                      env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "RECHNER_KENNUNG": "main"}, timeout=60)
                self.assertEqual(lauf.returncode, 0, lauf.stderr)
                self.konfiguration(inhalt)
                kern.konfiguration_pfad().chmod(0o640)
                with self.als(None):
                    code, text = self.setzen("main")
                self.assertEqual(code, 0, text)
                self.assertEqual(kern.konfiguration_pfad().read_bytes(), referenz.read_bytes(), "byte-gleich")
                self.assertEqual(kern.konfiguration_pfad().stat().st_mode & 0o777, referenz.stat().st_mode & 0o777)
        for inhalt in ("[1, 2]", '"text"'):
            with self.subTest(nicht_objekt=inhalt):
                referenz.write_text(inhalt, encoding="utf-8")
                lauf = subprocess.run([sys.executable, "-I", "-", str(referenz)], input=RECHNER_TUN_BIS_O168, capture_output=True, text=True,
                                      env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "RECHNER_KENNUNG": "main"}, timeout=60)
                self.konfiguration(inhalt)
                with self.als(None):
                    code, _ = self.setzen("main")
                self.assertEqual((code, kern.konfiguration_pfad().read_text(encoding="utf-8")), (lauf.returncode, referenz.read_text(encoding="utf-8")))
                self.assertEqual(code, 3)

    def test_s168_k1_negativ_nicht_objekt_exit_3_datei_unveraendert(self):
        for inhalt in ("[1, 2]", '"text"', "5", "null", "true"):
            with self.subTest(inhalt=inhalt):
                vorher = self.konfiguration(inhalt)
                with self.als(None):
                    code, text = self.setzen("main")
                self.assertEqual(code, 3, text)
                self.assertTrue(text.startswith(f"REFUSED {container_lauf.KONFIGURATION_KEIN_OBJEKT}"), text)
                self.assertEqual(kern.konfiguration_pfad().read_bytes(), vorher, "Datei unverändert")
                self.assertEqual(self.temp_dateien(), [])
        self.assertEqual(self.gesetzt(), [])
        self.assertEqual(self.letzter(ART + "_mensch")["daten"]["grund"], container_lauf.KONFIGURATION_KEIN_OBJEKT, "die Weigerung steht in der Kette")

    def test_s168_k1_negativ_kennung_nur_im_format(self):
        """Eine Liste erlaubter Rechner kennt die Plattform nicht (`messrechner` nennt nur entfernte Messrechner); geprüft wird das Format von `--rechner`."""
        vorher = self.konfiguration('{"rechner": "firmen-mac"}')
        for kennung in ("", " ", "main x", "_main", ".main", "main\n", "mäin", "a/b", "../main", "main;rm"):
            with self.subTest(kennung=kennung):
                with self.als(None):
                    code, text = self.setzen(kennung)
                self.assertEqual(code, 1, text)
                self.assertTrue(text.startswith("REFUSED rechner_ungueltig"), text)
                self.assertEqual(kern.konfiguration_pfad().read_bytes(), vorher)
        for kennung in ("main", "firmen-mac", "MR2", "rechner.1", "a_b"):
            with self.subTest(gueltig=kennung):
                self.assertIsNotNone(container_lauf.RECHNER_FORM.fullmatch(kennung))
        self.assertEqual(self.gesetzt(), [])

    def test_s168_k1_negativ_konfiguration_unlesbar_oder_fehlt(self):
        vorher = self.konfiguration("{kein json")
        with self.als(None):
            code, text = self.setzen("main")
        self.assertEqual(code, 1, text)
        self.assertTrue(text.startswith("REFUSED konfiguration_unlesbar"), text)
        self.assertEqual(kern.konfiguration_pfad().read_bytes(), vorher)
        kern.konfiguration_pfad().unlink()
        with self.als(None):
            code, text = self.setzen("main")
        self.assertEqual(code, 1, text)
        self.assertTrue(text.startswith("REFUSED konfiguration_fehlt"), text)
        self.assertFalse(kern.konfiguration_pfad().exists(), "legt keine Datei an")
        self.assertEqual(self.gesetzt(), [])

    def test_s168_k2_auch_unter_stop(self):
        kern.stop_pfad().write_text("", encoding="utf-8")
        self.konfiguration("{}")
        with self.als(None):
            code, text = self.setzen("main")
        self.assertEqual(code, 0, text)
        self.assertEqual(json.loads(kern.konfiguration_pfad().read_text(encoding="utf-8")), {"rechner": "main"})
        self.assertTrue(kern.stop_pfad().exists(), "STOP bleibt")
        self.assertEqual(len(self.gesetzt()), 1)


class O168Rechte(_O168):
    """k2: nur Gruender im eigenen Terminal (`--mensch gruender`, Terminal wie die anderen Verben nur für den Gründer, `handlung_weg.nur_gruender_terminal`). Der Weg
    des Architekten mit Vollmacht ist nicht gebaut (Rahmen „Keine neuen Rechte“, Ergebnisdatei der Umsetzung): Auch er wird verweigert, wie jeder andere Weg."""

    def verweigert(self, antwort, weg=None):
        code, text = antwort
        self.assertEqual(code, 1, text)
        self.assertTrue(text.startswith("REFUSED "), text)
        if weg is not None:
            self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
            self.assertEqual(self.daten(text)["weg"], weg, text)
        return text

    def test_s168_k2_negativ_agenten_der_firma(self):
        vorher = self.konfiguration('{"rechner": "firmen-mac"}')
        self.verweigert(self.setzen("main"), "agent")  # die Umgebung des Tests: stabs-agent im Lauf
        for agent in ("a1-po", "unternehmensarchitekt", "einheit-q-po"):
            with self.subTest(agent=agent), self.als(agent):
                self.verweigert(self.setzen("main"), "agent")
        self.assertEqual(kern.konfiguration_pfad().read_bytes(), vorher)
        self.assertEqual(self.gesetzt(), [])
        eintrag = self.letzter(ART + "_mensch")
        self.assertEqual((eintrag["ergebnis"], eintrag["daten"]["grund"]), ("REFUSED", "nur_gruender_terminal"))

    def test_s168_k2_negativ_ohne_terminal_und_in_einer_sitzung(self):
        vorher = self.konfiguration('{"rechner": "firmen-mac"}')
        with self.als(None):
            for variable in ("CLAUDECODE", "COASE_RUN"):
                with self.subTest(variable=variable), mock.patch.dict(os.environ, {variable: "1"}):
                    self.verweigert(self.setzen("main"), "kein_terminal")
            marke = kern._TESTNAHT.set({"terminal": False})
            try:
                self.verweigert(self.setzen("main"), "kein_terminal")
            finally:
                kern._TESTNAHT.reset(marke)
        with self.als_sitzung("stabs-agent"), mock.patch.dict(os.environ, {"COASE_SITZUNG": "s-1"}):
            self.verweigert(self.firma("rechner", "setzen", "main", "--mensch", "gruender", "--klausel", "Setz den Rechner auf main."), "sitzung")
        self.assertEqual(kern.konfiguration_pfad().read_bytes(), vorher)
        self.assertEqual(self.gesetzt(), [])

    def test_s168_k2_negativ_nur_gruender(self):
        vorher = self.konfiguration('{"rechner": "firmen-mac"}')
        with self.als(None):
            self.verweigert(self.firma("rechner", "setzen", "main", "--mensch", "sparring"), "nur_gruender")
        self.assertEqual(kern.konfiguration_pfad().read_bytes(), vorher)

    def test_s168_k2_negativ_architekt_auch_mit_chat_dauerauftrag_und_vollmacht(self):
        vorher = self.konfiguration('{"rechner": "firmen-mac"}')
        chat = ["--als", "architekt", "--chat-klausel", "Setz den Rechner auf main.", "--chat-zeit", kern.jetzt_iso(), "--chat-sitzung", "session_01AbcDEF"]
        with self.architekt_sitzung():
            for mehr in ([], ["--als", "architekt"], chat, ["--als", "architekt", "--dauerauftrag", "DA-1"],
                         ["--als", "architekt", "--vollmacht", "--grund", "Umzug", "--ruecknahme", "nicht rücknehmbar"]):
                with self.subTest(weg=mehr[:3]):
                    self.verweigert(self.setzen("main", *mehr))
            self.verweigert(self.setzen("main", *chat), "architektenweg")
        self.assertEqual(kern.konfiguration_pfad().read_bytes(), vorher)
        self.assertEqual(self.gesetzt(), [])

    def test_s168_k2_eingeordnet_wie_die_verben_des_gruenders(self):
        self.assertIn("rechner.setzen", handlung_weg.CLI_NUR_GRUENDER)
        self.assertNotIn("rechner.setzen", cli.LESEND | cli.OHNE_MENSCH | cli.NUR_STAB | cli.NUR_ARCHITEKT)
        self.assertIsNone(handlung_weg.AUFRUFSTELLEN["container_lauf:rechner_setzen_mensch"], "nie in der Stab-Sitzung")
        self.assertIsNone(handlung_weg.zeile_fuer("rechner.setzen"), "keine Zeile in E-16: die Vollmacht erfasst das Verb nicht")
        self.assertIn("rechner.zeigen", cli.LESEND)


@unittest.skipIf(os.name == "nt", "Pseudo-Terminal nur unter POSIX")
class O168Terminal(_O168):
    """k2 am echten Prozess: `python cli.py rechner setzen …` mit einem Terminal (Pseudo-Terminal, losgelöst, `terminal.im_terminal`) setzt, derselbe Aufruf
    ohne Terminal verweigert. Ohne Pseudo-Terminal (Sandbox des Prüflaufs) läuft der erste Aufruf über die Naht des Treibers."""

    def umgebung(self):
        return {**{k: v for k, v in os.environ.items() if not k.startswith(("COASE_", "CLAUDE"))}, "COASE_HOME": str(self.home)}

    def test_s168_k2_mit_terminal_gesetzt_ohne_terminal_verweigert(self):
        vorher = self.konfiguration('{"rechner": "firmen-mac"}')
        befehl = [sys.executable, CLI, "rechner", "setzen", "main", "--mensch", "gruender"]
        ohne = subprocess.run(befehl, capture_output=True, text=True, stdin=subprocess.DEVNULL, env=self.umgebung(), timeout=180)
        self.assertEqual(ohne.returncode, 1, ohne.stdout + ohne.stderr)
        self.assertTrue(ohne.stdout.startswith("REFUSED nur_gruender_terminal"), ohne.stdout)
        self.assertEqual(kern.konfiguration_pfad().read_bytes(), vorher)
        mit = im_terminal(befehl, env=self.umgebung())
        self.assertEqual(mit.returncode, 0, mit.stdout + mit.stderr)
        self.assertEqual(json.loads(kern.konfiguration_pfad().read_text(encoding="utf-8"))["rechner"], "main")
        e = self.gesetzt()[-1]
        self.assertEqual((e["agent"], e["beleg"]), ("mensch:gruender", "tty"))


class O168Zeigen(_O168):
    """k3: `./firma rechner zeigen` liest nur und gibt den Wert aus; fehlt er, `konfiguration_fehlt:rechner` und Exit ungleich 0."""

    def test_s168_k3_zeigen_mit_wert_liest_nur(self):
        vorher, ab = self.stand(), len(self.kette())
        code, text = self.firma("rechner", "zeigen")  # auch ein Agent der Firma liest
        self.assertEqual((code, text), (0, 'DECIDED\n{"rechner": "firmen-mac"}\n'))
        with self.als(None):
            self.assertEqual(self.firma("rechner", "zeigen"), (0, 'DECIDED\n{"rechner": "firmen-mac"}\n'))
        self.assertEqual(self.stand(), vorher)
        self.assertEqual(self.kette()[ab:], [], "liest nur, keine Zeile in der Kette")

    def test_s168_k3_negativ_ohne_wert_konfiguration_fehlt_rechner(self):
        for inhalt in ("{}", '{"lauf_deckel_usd": 8}', None):
            with self.subTest(inhalt=inhalt):
                if inhalt is None:
                    kern.konfiguration_pfad().unlink()
                else:
                    self.konfiguration(inhalt)
                code, text = self.firma("rechner", "zeigen")
                self.assertNotEqual(code, 0, text)
                self.assertTrue(text.startswith("REFUSED konfiguration_fehlt:rechner"), text)
        self.assertFalse(kern.konfiguration_pfad().exists(), "zeigen legt nichts an")

    def test_s168_k3_negativ_ungueltig_und_kein_objekt(self):
        for inhalt, grund in (('{"rechner": ""}', "konfiguration_ungueltig:rechner"), ('{"rechner": 5}', "konfiguration_ungueltig:rechner"),
                              ('{"rechner": null}', "konfiguration_ungueltig:rechner"), ("[1]", "konfiguration_kein_objekt"),
                              ("{kein json", "konfiguration_unlesbar")):
            with self.subTest(inhalt=inhalt):
                vorher = self.konfiguration(inhalt)
                code, text = self.firma("rechner", "zeigen")
                self.assertEqual(code, 1, text)
                self.assertTrue(text.startswith(f"REFUSED {grund}"), text)
                self.assertEqual(kern.konfiguration_pfad().read_bytes(), vorher)

    def test_s168_k3_negativ_zeigen_mit_kennung_ist_ein_falscher_aufruf(self):
        vorher = self.stand()
        self.assertEqual(self.firma("rechner", "zeigen", "main"), (2, "REFUSED aufruf_ungueltig\n"))
        self.assertEqual(self.stand(), vorher)


class O168Doku(unittest.TestCase):
    """k6 (Teil Doku): Abschnitt in SCHNITTSTELLEN. CHANGELOG und OFFEN prüft internes Dokument."""

    def test_s168_k6_schnittstellen(self):
        schnitt = (PLATTFORMEN_ORDNER / "SCHNITTSTELLEN.md").read_text(encoding="utf-8")
        abschnitt = schnitt.split("## O168 ", 1)[1].split("\n## ", 1)[0]
        for teil in ("`container_lauf.rechner_setzen_mensch", "`container_lauf.rechner_zeigen", "`konfiguration_fehlt:rechner`", "`konfiguration_kein_objekt`",
                     "`nur_gruender_terminal`", "`umzug/einrichten.sh`"):
            with self.subTest(schnittstellen=teil):
                self.assertIn(teil, abschnitt)


# --- O168r: Nachbesserung nach der blinden Prüfung von O168 (PRUEFUNG.json zu O168) ---------------------------------------------------------------

def vollmacht_block():
    """Ein gültiger, aktiver Block `vollmacht_architekt` mit allen Ausnahmen (wie `test_vollmacht.block`, ohne das Testmodul zu laden)."""
    b = {"aktiv": True, "seit": "2026-12-15T00:00:00+00:00", "grundlage": "Satz",
         "ausnahmen": [{"id": i, "art": "regel", "ziel": "X8", "probe": "Probe"} for i in vollmacht.AUSNAHME_IDS]}
    b["fassung"] = vollmacht.fassung_von(b)
    return b


VOLLMACHT = ("--als", "architekt", "--vollmacht", "--grund", "Umzug auf Main", "--ruecknahme", "nicht rücknehmbar")
TESTZEILE = "E16-T168"  # nur im Prozess dieser Tests: eine Zeile von E-16 für `rechner.setzen` (im Produkt gibt es keine)


class _O168rWeg(_O168):
    """Firma mit aktivem Block der Vollmacht; Hilfen für den Weg des Architekten bis ins Verb."""

    def setUp(self):
        super().setUp()
        self.block = vollmacht_block()
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        m["platforms"] = {**(m.get("platforms") or {}), "vollmacht_architekt": self.block}
        kern.modell_pfad().write_text(json.dumps(m), encoding="utf-8")

    @contextmanager
    def wirksam(self):
        """Wie `test_vollmacht_weg.WegTest.wirksam`, nur in diesem Prozess: eine Zeile „nur Terminal“ mit `rechner.setzen` in E-16 und in `vollmacht.WIRKSAM`.
        Im Produkt steht `rechner.setzen` in keiner Zeile; diese Naht zeigt nur, was das Muster bei einer wirksamen Zeile täte."""
        zeile = handlung_weg._zeile(TESTZEILE, handlung_weg.NUR_TERMINAL, False, cli=("rechner.setzen",), vollmacht=True)
        with mock.patch.object(handlung_weg, "E16", (*handlung_weg.E16, zeile)), mock.patch.object(vollmacht, "WIRKSAM", vollmacht.WIRKSAM | {TESTZEILE}):
            yield

    def meldungen(self):
        with kern.lesen() as db:
            return [z["inhalt"] for z in db.execute("SELECT inhalt FROM nachrichten WHERE code = ? ORDER BY rowid", (bus.ENTSCHEIDUNG,))]

    def zeilen(self, *arten):
        return [e for e in self.kette() if e["art"] in (arten or (VORAB, ART)) and e["ergebnis"] == "DECIDED"]

    def im_weg(self, handlung, funktion, **grundlage):
        """`funktion` im Kontext, den `dauerauftrag.als_architekt` für `handlung` mit `grundlage` liefert (wie `test_vollmacht_weg.WegTest.im_weg`)."""
        def aufruf():
            kern.einstieg("cli")
            antwort = dauerauftrag.als_architekt(handlung, **grundlage)
            self.assertEqual(antwort["status"], "DECIDED", antwort)
            kern.kontext_wechseln(antwort["daten"]["kontext"])
            return funktion()
        with self.architekt_sitzung():
            return contextvars.copy_context().run(aufruf)

    @staticmethod
    def verb():
        return container_lauf.rechner_setzen_mensch("gruender", "main")


class O168rVollmacht(_O168rWeg):
    """k1: Der Weg `--als architekt --vollmacht` für `./firma rechner setzen` nach dem Muster der CLI (`dauerauftrag.als_architekt` → `vollmacht.weg`, im Verb
    `vollmacht.zeile_pruefen`, wie `dauerauftrag._nur_gruender`). `vollmacht.WIRKSAM` und der Block bleiben unverändert; ohne wirksame Vollmacht REFUSED."""

    def test_s168r_k1_vollmacht_nur_auf_wirksamer_zeile(self):
        """Am alten Stand rot: Mit wirksamer Zeile verweigerte das Verb trotzdem `nur_gruender_terminal` (weg architektenweg), nichts wurde gesetzt."""
        vorher = self.konfiguration('{"rechner": "firmen-mac"}')
        with self.architekt_sitzung():
            code, text = self.setzen("main", *VOLLMACHT)
        self.assertEqual(code, 1, text)
        self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
        self.assertIn("auf_keiner_zeile_wirksam", text, "ohne Zeile in E-16 wirkt die Vollmacht nicht")
        self.assertEqual(kern.konfiguration_pfad().read_bytes(), vorher)
        self.assertEqual((self.zeilen(), self.meldungen()), ([], []))
        with self.wirksam(), self.architekt_sitzung():
            code, text = self.setzen("main", *VOLLMACHT)
        self.assertEqual(code, 0, text)
        self.assertEqual(self.daten(text), {"rechner": "main", "ergebnis": container_lauf.GESETZT})
        self.assertEqual(json.loads(kern.konfiguration_pfad().read_text(encoding="utf-8")), {"rechner": "main"})
        zeilen = self.zeilen()
        self.assertEqual([e["art"] for e in zeilen], [VORAB, ART])
        for e in zeilen:
            with self.subTest(art=e["art"]):
                self.assertEqual((e["agent"], e["auftrag"]["art"], e["auftrag"]["fassung"], e["wie"]["weg"]),
                                 ("unternehmensarchitekt", "vollmacht", self.block["fassung"], "vollmacht"))
                self.assertEqual(e["daten"], {"rechner": "main", "vorher": "firmen-mac", "datei": "laufzeit/konfiguration.json"})
        meldungen = self.meldungen()
        self.assertEqual(len(meldungen), 1, "genau eine Pflichtnachricht an den Gründer")
        self.assertEqual(meldungen[0].split("\n")[0], "Handlung: rechner.setzen")
        self.assertIn("Rücknahme: nicht rücknehmbar", meldungen[0].split("\n"))
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_s168r_k1_negativ_widerruf_und_inaktiver_block(self):
        """Am alten Stand rot (erster Fall): Das Verb verweigerte `nur_gruender_terminal`, nicht die Vollmacht mit `widerrufen`."""
        vorher = self.konfiguration('{"rechner": "firmen-mac"}')
        with self.wirksam():
            def mit_widerruf():  # der Widerruf zwischen Weg und Verb: das Verb prüft die Vollmacht selbst noch einmal
                with mock.patch.object(vollmacht, "widerrufen_seit", return_value="jetzt"):
                    return self.verb()
            antwort = self.im_weg("rechner.setzen", mit_widerruf, vollmacht=True, grund="Umzug auf Main", ruecknahme="nicht rücknehmbar")
        self.nein(antwort, "nur_gruender_terminal")
        self.assertEqual(antwort["daten"]["vollmacht"], "widerrufen")
        self.assertEqual(kern.konfiguration_pfad().read_bytes(), vorher)
        with self.als(None):
            self.ok(vollmacht.widerrufen_mensch("gruender"))
        with self.wirksam(), self.architekt_sitzung():
            code, text = self.setzen("main", *VOLLMACHT)
        self.assertEqual(code, 1, text)
        self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
        inaktiv = {**self.block, "aktiv": False}
        inaktiv["fassung"] = vollmacht.fassung_von(inaktiv)
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        m["platforms"]["vollmacht_architekt"] = inaktiv
        kern.modell_pfad().write_text(json.dumps(m), encoding="utf-8")
        with self.wirksam(), self.architekt_sitzung():
            code, text = self.setzen("main", *VOLLMACHT)
        self.assertEqual(code, 1, text)
        self.assertTrue(text.startswith("REFUSED "), text)
        self.assertEqual(kern.konfiguration_pfad().read_bytes(), vorher)
        self.assertEqual((self.zeilen(), self.meldungen()), ([], []))


class O168rSperre(_O168rWeg):
    """k2: Die Negativfälle „Architekt mit Dauerauftrag“ und „Architekt mit Vollmacht“ treffen die Sperre im Verb selbst, nicht nur den Weg der CLI davor:
    Der Kontext kommt aus einem gültigen Dauerauftrag bzw. einer gültigen Vollmacht (für eine Handlung, die sie decken), dann ruft der Test das Verb. Die
    Gegenprobe ohne die Sperre setzt den Wert; der Test wäre also rot, wenn die Sperre fehlte (k2 der Prüfung)."""

    def test_s168r_k2_dauerauftrag_trifft_die_sperre_im_verb(self):
        """Am alten Stand grün: Die Sperre `nur_gruender_terminal` gab es dort schon; der Test belegt, dass er sie trifft (Gegenprobe ohne Sperre)."""
        vorher = self.konfiguration('{"rechner": "firmen-mac"}')
        with self.als(None):
            kennung = self.ok(dauerauftrag.erteilen_mensch("gruender", ["story.fortsetzen"]))["id"]
        with self.architekt_sitzung():
            code, text = self.setzen("main", "--als", "architekt", "--dauerauftrag", kennung)
        self.assertEqual(code, 1, text)
        self.assertTrue(text.startswith("REFUSED ausserhalb_dauerauftrag"), "an der CLI verweigert schon der Weg: kein Dauerauftrag trägt rechner.setzen")
        antwort = self.im_weg("story.fortsetzen", self.verb, dauerauftrag=kennung)
        self.nein(antwort, "nur_gruender_terminal")
        self.assertEqual(antwort["daten"]["weg"], "architektenweg")
        self.assertEqual(kern.konfiguration_pfad().read_bytes(), vorher)
        self.assertEqual(self.zeilen(), [])
        with mock.patch.object(handlung_weg, "nur_gruender_terminal", lambda mensch, handlung: None):  # Gegenprobe: ohne die Sperre ginge es durch
            self.ok(self.im_weg("story.fortsetzen", self.verb, dauerauftrag=kennung))
        self.assertEqual(json.loads(kern.konfiguration_pfad().read_text(encoding="utf-8"))["rechner"], "main")

    def test_s168r_k2_vollmacht_trifft_die_sperre_im_verb(self):
        """Am alten Stand rot: Das Verb verweigerte unter der Vollmacht `nur_gruender_terminal`; jetzt prüft es die Zeile (`vollmacht.zeile_pruefen`)."""
        vorher = self.konfiguration('{"rechner": "firmen-mac"}')
        grundlage = {"vollmacht": True, "grund": "Umzug auf Main", "ruecknahme": "nicht rücknehmbar"}
        self.assertIn("E16-05", vollmacht.WIRKSAM, "ziel.anlegen steht auf einer wirksamen Zeile: der Weg selbst geht durch")
        antwort = self.im_weg("ziel.anlegen", self.verb, **grundlage)
        self.nein(antwort, "nur_gruender_terminal")
        self.assertEqual(antwort["daten"]["vollmacht"], "auf_keiner_zeile_wirksam")
        self.assertEqual(kern.konfiguration_pfad().read_bytes(), vorher)
        self.assertEqual((self.zeilen(), self.meldungen()), ([], []))
        with mock.patch.object(vollmacht, "zeile_pruefen", lambda handlung, art="": None):  # Gegenprobe: ohne die Sperre ginge es durch
            self.ok(self.im_weg("ziel.anlegen", self.verb, **grundlage))
        self.assertEqual(json.loads(kern.konfiguration_pfad().read_text(encoding="utf-8"))["rechner"], "main")


class O168rReihenfolge(_O168):
    """k3 (fail-closed): Der Nachweis `container_lauf.rechner_setzen_vorab` steht vor dem `os.replace` in der Kette; scheitert er, bleibt die Datei, wie sie
    war. Nach dem Ersetzen folgt die Abschlusszeile `container_lauf.rechner_setzen`."""

    def schreiben_scheitert(self, *arten):
        """Das Anhängen an die Kette scheitert für diese Arten (wie eine volle Platte); jede andere Zeile, auch die Weigerung, wird geschrieben."""
        echt = kern._eintrag_schreiben

        def schreiben(db, eintrag):
            if eintrag["art"] in arten:
                raise OSError("Platte voll")
            return echt(db, eintrag)
        return mock.patch.object(kern, "_eintrag_schreiben", schreiben)

    def test_s168r_k3_negativ_nachweis_scheitert_datei_unveraendert(self):
        """Am alten Stand rot: Dort ersetzte `rechner_schreiben` die Datei vor dem Nachweis; scheiterte er, war der Wert ohne Kettenzeile geändert."""
        self.konfiguration('{"rechner": "firmen-mac", "anders": 1}')
        os.utime(kern.konfiguration_pfad(), ns=(10**18, 10**18))
        vorher = self.stand()
        with self.als(None), self.schreiben_scheitert(VORAB, ART):
            code, text = self.setzen("main")
        self.assertEqual(code, 1, text)
        self.assertTrue(text.startswith("REFUSED interner_fehler:OSError"), text)
        self.assertEqual(self.stand(), vorher, "Inode, Zeitstempel und Inhalt bleiben")
        self.assertEqual(self.temp_dateien(), [], "keine temporäre Datei bleibt")
        self.assertEqual([e for e in self.kette() if e["art"] in (VORAB, ART)], [], "keine Zeile")
        with self.als(None):
            self.assertEqual(self.setzen("main")[0], 0, "Gegenprobe: mit schreibbarer Kette wird gesetzt")
        self.assertEqual(json.loads(kern.konfiguration_pfad().read_text(encoding="utf-8")), {"rechner": "main", "anders": 1})

    def test_s168r_k3_vorab_vor_dem_ersetzen_abschluss_danach(self):
        """Am alten Stand rot: Es gab keinen Nachweis vor dem `os.replace`, beim Ersetzen stand nichts in der Kette."""
        self.konfiguration('{"rechner": "firmen-mac"}')
        echt, beim_ersetzen = os.replace, []

        def ersetzen(quelle, ziel):
            if str(ziel) == str(kern.konfiguration_pfad()):
                beim_ersetzen.append([e["art"] for e in self.kette() if e["art"] in (VORAB, ART)])
            return echt(quelle, ziel)
        with self.als(None), mock.patch.object(container_lauf.os, "replace", side_effect=ersetzen):
            code, text = self.setzen("main")
        self.assertEqual(code, 0, text)
        self.assertEqual(beim_ersetzen, [[VORAB]], "beim Ersetzen steht genau der Nachweis vorab in der Kette, die Abschlusszeile noch nicht")
        zeilen = [e for e in self.kette() if e["art"] in (VORAB, ART)]
        self.assertEqual([(e["art"], e["ergebnis"]) for e in zeilen], [(VORAB, "DECIDED"), (ART, "DECIDED")])
        for e in zeilen:
            with self.subTest(art=e["art"]):
                self.assertEqual(e["daten"], {"rechner": "main", "vorher": "firmen-mac", "datei": "laufzeit/konfiguration.json"})
                self.assertEqual((e["agent"], e["beleg"], e["herkunft"]), ("mensch:gruender", "tty", "terminal"))
                self.assertEqual(nachweis.auskunft_luecken(e), [])
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_s168r_k3_abschluss_scheitert_aenderung_steht_mit_nachweis(self):
        """Am alten Stand rot: Scheiterte die einzige Zeile nach dem Ersetzen, war der Wert geändert und nichts stand in der Kette.
        O168s (k2, geänderte Prüfgrundlage, Grund in Ergebnisdatei der Umsetzung): Der Fall „geändert und REFUSED“ ist der Befund low 2; seit O168s stellt das Verb den
        alten Inhalt wieder her. Der Nachweis vorab bleibt in der Kette (er belegt den Versuch), die Datei steht wie vorher."""
        vorher = self.konfiguration('{"rechner": "firmen-mac"}')
        with self.als(None), self.schreiben_scheitert(ART):
            code, text = self.setzen("main")
        self.assertEqual(code, 1, text)
        self.assertTrue(text.startswith("REFUSED interner_fehler:OSError"), text)
        self.assertEqual(kern.konfiguration_pfad().read_bytes(), vorher, "O168s: REFUSED heißt, der alte Inhalt steht wieder da")
        vorab = [e for e in self.kette() if e["art"] == VORAB and e["ergebnis"] == "DECIDED"]
        self.assertEqual(len(vorab), 1, "der Nachweis vorab steht in der Kette")
        self.assertEqual(vorab[0]["daten"], {"rechner": "main", "vorher": "firmen-mac", "datei": "laufzeit/konfiguration.json"})
        self.assertEqual(self.gesetzt(), [])
        self.assertEqual(self.temp_dateien(), [])
        with self.als(None):
            self.assertEqual(self.daten(self.setzen("main")[1])["ergebnis"], container_lauf.GESETZT, "O168s: nichts ist gesetzt, also setzt der zweite Aufruf")


class O168rDoku(unittest.TestCase):
    """k4: Abschnitt O168r in SCHNITTSTELLEN. CHANGELOG und OFFEN prüft internes Dokument."""

    def test_s168r_k4_schnittstellen(self):
        schnitt = (PLATTFORMEN_ORDNER / "SCHNITTSTELLEN.md").read_text(encoding="utf-8")
        abschnitt = schnitt.split("## O168r ", 1)[1].split("\n## ", 1)[0]
        for teil in ("`container_lauf.rechner_setzen_vorab`", "`vollmacht.zeile_pruefen`", "`container_lauf.rechner_schreiben`"):
            with self.subTest(schnittstellen=teil):
                self.assertIn(teil, abschnitt)


# --- O168s: Nachbesserung O168r nach blinder Prüfung (BEFUNDE-O168r.json zu O168s) ---------------------------------------------------------------

class O168sNurGruender(_O168rWeg):
    """k1 (Befund low 1): Der Weg der Vollmacht verlangt zusätzlich `mensch == 'gruender'` wie `dauerauftrag._nur_gruender` (genutzt, nicht nachgebaut). Jeder andere
    Mensch, auch mit wirksamer Vollmacht: REFUSED, Datei unverändert."""

    def test_s168s_k1_negativ_vollmacht_anderer_mensch_refused(self):
        """Am alten Stand rot: Der Vollmacht-Zweig prüfte nur die Zeile und `kern.mensch_pruefen`. Lässt `kern.mensch_pruefen` einen anderen Menschen durch
        (hier die Naht: es prüft nichts), setzte `mensch='sparring'` mit wirksamer Vollmacht den Wert; jetzt verweigert die eigene Prüfung `nur_gruender`."""
        vorher = self.konfiguration('{"rechner": "firmen-mac"}')
        grundlage = {"vollmacht": True, "grund": "Umzug auf Main", "ruecknahme": "nicht rücknehmbar"}
        echt = kern.mensch_pruefen

        def ohne_menschpruefung(mensch):
            with mock.patch.object(kern, "mensch_pruefen", lambda _mensch: echt("gruender")):
                return container_lauf.rechner_setzen_mensch(mensch, "main")
        for mensch in ("sparring", "fremd", "Gruender", "gruender "):
            with self.subTest(mensch=mensch), self.wirksam():
                antwort = self.im_weg("rechner.setzen", lambda: ohne_menschpruefung(mensch), **grundlage)
                self.nein(antwort, "nur_gruender")
                self.assertEqual(antwort["grund"], "nur_gruender", "nicht nur_gruender_terminal: die Zeile ist wirksam, es scheitert am Menschen")
                self.assertEqual(kern.konfiguration_pfad().read_bytes(), vorher, "Datei unverändert")
                self.assertEqual(self.temp_dateien(), [])
                self.assertEqual(self.zeilen(), [], "keine Zeile vorab und keine Abschlusszeile")
        with self.wirksam():  # Gegenprobe: dieselbe Naht, Gruender setzt
            self.ok(self.im_weg("rechner.setzen", lambda: ohne_menschpruefung("gruender"), **grundlage))
        self.assertEqual(json.loads(kern.konfiguration_pfad().read_text(encoding="utf-8"))["rechner"], "main")

    def test_s168s_k1_nutzt_dauerauftrag_nur_gruender(self):
        """Am alten Stand rot: Der Vollmacht-Zweig rief `dauerauftrag._nur_gruender` nicht, die Attrappe wurde nie aufgerufen und der Wert gesetzt."""
        vorher = self.konfiguration('{"rechner": "firmen-mac"}')
        aufrufe = []

        def attrappe(mensch, handlung):
            aufrufe.append((mensch, handlung))
            raise kern.Verweigert("probe_nur_gruender")
        grundlage = {"vollmacht": True, "grund": "Umzug auf Main", "ruecknahme": "nicht rücknehmbar"}
        with self.wirksam(), mock.patch.object(dauerauftrag, "_nur_gruender", attrappe):
            antwort = self.im_weg("rechner.setzen", self.verb, **grundlage)
        self.nein(antwort, "probe_nur_gruender")
        self.assertEqual(aufrufe, [("gruender", "rechner.setzen")])
        self.assertEqual(kern.konfiguration_pfad().read_bytes(), vorher)


class O168sWiederherstellen(_O168):
    """k2 (Befund low 2), Variante „wiederherstellen“: Scheitert nach dem Ersetzen etwas (die Abschlusszeile), steht der alte Inhalt wieder da (byteidentisch,
    Rechte erhalten, atomar über os.replace), dann REFUSED. Nie ist der Wert geschrieben und das Verb meldet REFUSED."""

    def schreiben_scheitert(self, *arten):
        return O168rReihenfolge.schreiben_scheitert(self, *arten)

    def test_s168s_k2_negativ_abschluss_scheitert_datei_byteidentisch_und_modus(self):
        """Am alten Stand rot: Scheiterte die Abschlusszeile, war der Wert geändert (Bytes neu geschrieben) und das Verb meldete trotzdem REFUSED."""
        inhalt = '  {"rechner": "firmen-mac",   "ä": "ö €", "n": [1, 2.5]}\n\n'
        for modus in (0o640, 0o600):
            with self.subTest(modus=oct(modus)):
                vorher = self.konfiguration(inhalt)
                kern.konfiguration_pfad().chmod(modus)
                with self.als(None), self.schreiben_scheitert(ART):
                    code, text = self.setzen("main")
                self.assertEqual(code, 1, text)
                self.assertTrue(text.startswith("REFUSED interner_fehler:OSError"), text)
                self.assertEqual(kern.konfiguration_pfad().read_bytes(), vorher, "byteidentisch")
                self.assertEqual(kern.konfiguration_pfad().stat().st_mode & 0o777, modus, "Rechte erhalten")
                self.assertEqual(self.temp_dateien(), [], "keine temporäre Datei bleibt")
        self.assertEqual(self.gesetzt(), [])

    def test_s168s_k2_wiederherstellen_atomar_ueber_os_replace(self):
        """Am alten Stand rot: Es gab nur ein `os.replace` (das Setzen), keins, das den alten Inhalt zurücklegt."""
        vorher = self.konfiguration('{"rechner": "firmen-mac", "anders": 1}')
        echt, ersetzt = os.replace, []

        def ersetzen(quelle, ziel):
            if str(ziel) == str(kern.konfiguration_pfad()):
                with open(quelle, "rb") as datei:
                    ersetzt.append((os.path.basename(str(quelle)), datei.read()))
            return echt(quelle, ziel)
        with self.als(None), self.schreiben_scheitert(ART), mock.patch.object(container_lauf.os, "replace", side_effect=ersetzen):
            code, text = self.setzen("main")
        self.assertEqual(code, 1, text)
        self.assertEqual(len(ersetzt), 2, "erst das Setzen, dann das Zurücklegen, beide über os.replace")
        self.assertEqual(json.loads(ersetzt[0][1])["rechner"], "main")
        self.assertEqual(ersetzt[1][1], vorher, "zurückgelegt werden genau die alten Bytes")
        for name, _ in ersetzt:
            self.assertTrue(name.startswith(".konfiguration-") and name.endswith(".tmp"), name)
        self.assertEqual(kern.konfiguration_pfad().read_bytes(), vorher)

    def test_s168s_k2_nie_gemischt(self):
        """Am alten Stand rot (Fall Abschlusszeile): Datei geändert und REFUSED. Für jeden Fehlschlag gilt jetzt: entweder REFUSED und Datei unverändert, oder
        DECIDED, Datei geändert und Abschlusszeile in der Kette."""
        faelle = (("vorab", lambda: self.schreiben_scheitert(VORAB)), ("abschluss", lambda: self.schreiben_scheitert(ART)),
                  ("beide", lambda: self.schreiben_scheitert(VORAB, ART)),
                  ("ersetzen", lambda: mock.patch.object(container_lauf.os, "replace", side_effect=OSError("Platte voll"))),
                  ("ohne", contextlib.nullcontext))
        for name, stoerung in faelle:
            with self.subTest(fall=name):
                vorher = self.konfiguration('{"rechner": "firmen-mac"}')
                ab = len(self.gesetzt())
                with self.als(None), stoerung():
                    code, text = self.setzen("main")
                jetzt = kern.konfiguration_pfad().read_bytes()
                if code == 0:
                    self.assertNotEqual(jetzt, vorher, text)
                    self.assertEqual(len(self.gesetzt()) - ab, 1, "Erfolg nur mit Abschlusszeile")
                else:
                    self.assertTrue(text.startswith("REFUSED "), text)
                    self.assertEqual(jetzt, vorher, "REFUSED nur mit unveränderter Datei")
                    self.assertEqual(len(self.gesetzt()) - ab, 0)
                self.assertEqual(code == 0, name == "ohne", text)
                self.assertEqual(self.temp_dateien(), [])


if __name__ == "__main__":
    unittest.main()
