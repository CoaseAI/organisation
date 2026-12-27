"""S-1463: `bootstrap/pruefe_voraussetzungen.py` und `bootstrap/naechster_schritt.py`, ohne Modell und ohne Netz. Der Rechner ist eine Attrappe,
die Firma ein Temp-Ordner mit dem Schema aus `plattformen/kern.py`."""
import contextlib
import io
import json
import re
import shlex
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "bootstrap"))
import naechster_schritt as ns  # noqa: E402
import pruefe_voraussetzungen as pv  # noqa: E402

USERNS_FEHLER = "bwrap: loopback: Failed RTM_NEWADDR: Operation not permitted\n"
PROGRAMME = ("python3", "git", "claude", "bwrap", "socat")


class Rechner(pv.System):
    """Attrappe: Linux mit allem, was es braucht; jeder Test ändert, was er prüft."""

    def __init__(self, art="linux", fehlend=(), bwrap=(0, ""), apparmor="1", python=(3, 14, 0), claude="2.1.0", venv=True):
        self.plattform = "darwin" if art == "macos" else "linux"
        self.kennung = "6.6.0-microsoft-standard-WSL2" if art == "wsl" else "6.8.0-generic"
        self.fehlend, self.bwrap, self.sysctl, self.python, self.claude, self.venv = set(fehlend), bwrap, apparmor, python, claude, venv
        self.befehle = []

    def suchen(self, name, pfad=None):
        return None if name in self.fehlend else f"/usr/bin/{name}"

    def echt(self, pfad):
        return str(pfad)

    def lesen(self, pfad):
        if pfad == self.osrelease:
            return self.kennung
        if pfad == self.apparmor:
            return "" if self.sysctl is None else self.sysctl + "\n"
        return pv.System.lesen(self, pfad)

    def venv_da(self):
        return self.venv

    def starten(self, befehl):
        self.befehle.append(befehl)
        name = Path(befehl[0]).name
        if name == "bwrap":
            return self.bwrap
        if name == "python3":
            return 0, "Python " + ".".join(map(str, self.python))
        return 0, f"{self.claude} (Claude Code)" if name == "claude" else "git version 2.43.0"


def lauf(rechner, firma="/tmp/firma"):
    ausgabe = io.StringIO()
    with contextlib.redirect_stdout(ausgabe):
        code = pv.main(["--firma", firma], rechner)
    return code, ausgabe.getvalue()


def zeile(text, name):
    return next(z for z in text.splitlines() if f" {name}: " in z)


class Voraussetzungen(unittest.TestCase):
    def test_alles_erfuellt_je_voraussetzung_eine_zeile(self):
        code, text = lauf(Rechner())
        self.assertEqual(code, 0, text)
        for name in ("Betriebssystem", "Python", "Git", "Claude Code", "bwrap", "socat", "Ordner der Firma"):
            self.assertTrue(zeile(text, name).startswith("erfüllt"), name)

    def test_jedes_fehlende_programm(self):
        for name, programm in (("Git", "git"), ("Claude Code", "claude"), ("bwrap", "bwrap"), ("socat", "socat")):
            code, text = lauf(Rechner(fehlend={programm}))
            self.assertEqual(code, 1, name)
            self.assertTrue(zeile(text, name).startswith("fehlt"), name)
            self.assertIn("nstalliere", zeile(text, name))

    def test_python_genau_312_und_314(self):
        for version in ((3, 12, 3), (3, 14, 0)):
            code, text = lauf(Rechner(python=version))
            self.assertEqual(code, 0, text)
            self.assertTrue(zeile(text, "Python").startswith("erfüllt"), version)
        for version in ((3, 11, 9), (3, 13, 1), (3, 15, 0)):
            code, text = lauf(Rechner(python=version))
            self.assertEqual(code, 1, version)
            self.assertTrue(zeile(text, "Python").startswith("fehlt"), version)
            self.assertIn("Installiere Python 3.12 oder 3.14.", zeile(text, "Python"))

    def test_python_ohne_venv_und_falsch_fuer_die_pruefumgebung(self):
        self.assertIn("python3-venv", zeile(lauf(Rechner(venv=False))[1], "Python"))
        for dort in ("3.11.9", "3.13.1", "3.15.0", None):  # der laufende Interpreter passt, der im festen Pfad nicht
            rechner = Rechner()
            if dort is None:
                rechner.suchen = lambda name, pfad=None: None if pfad else f"/usr/bin/{name}"
            else:
                rechner.starten = lambda befehl, dort=dort, echt=rechner.starten: \
                    (0, f"Python {dort}") if befehl[0].endswith("python3") else echt(befehl)
            code, text = lauf(rechner)
            self.assertEqual(code, 1, dort)
            self.assertIn(f"die Prüfumgebung braucht Python 3.12 oder 3.14", zeile(text, "Python"))
            self.assertIn(f"dort ist {dort or 'keines'}", zeile(text, "Python"))

    def test_fremdes_betriebssystem(self):
        rechner = Rechner()
        rechner.plattform = "win32"
        code, text = lauf(rechner)
        self.assertEqual(code, 1)
        self.assertIn("WSL2", zeile(text, "Betriebssystem"))

    def test_macos_ohne_bwrap_und_socat(self):
        code, text = lauf(Rechner(art="macos", fehlend={"bwrap", "socat"}))
        self.assertEqual(code, 0, text)
        self.assertNotIn("bwrap", text)

    def test_gesperrte_namensraeume_nennen_genau_zwei_schritte(self):
        rechner = Rechner(bwrap=(1, USERNS_FEHLER))
        code, text = lauf(rechner)
        self.assertEqual(code, 1)
        self.assertTrue(zeile(text, "bwrap").startswith("fehlt"))
        schritte = [z.strip() for z in text.splitlines() if re.match(r"\s+[0-9]+\. ", z)]
        self.assertEqual(schritte, [f"1. sudo cp {shlex.quote(str(REPO / 'paket' / 'coaseai-bwrap.apparmor'))} /etc/apparmor.d/coaseai-bwrap",
                                    "2. sudo apparmor_parser -r /etc/apparmor.d/coaseai-bwrap"])
        self.assertIn("du selbst", text)
        self.assertFalse(any("sudo" in str(b) for b in rechner.befehle), "das Skript ruft nie sudo auf")

    def test_bwrap_wird_wirklich_mit_eigenen_raeumen_gestartet(self):
        rechner = Rechner()
        lauf(rechner)
        start = next(b for b in rechner.befehle if b[0].endswith("bwrap"))
        self.assertIn("--unshare-user", start)
        self.assertIn("--unshare-net", start)

    def test_wsl_ohne_apparmor_mit_startendem_bwrap(self):
        code, text = lauf(Rechner(art="wsl", apparmor=None))
        self.assertEqual(code, 0, text)
        self.assertTrue(zeile(text, "bwrap").startswith("erfüllt"))
        self.assertNotIn("apparmor", text.lower())

    def test_gesperrt_ohne_apparmor_und_anderer_fehler_ohne_die_schritte(self):
        for rechner in (Rechner(art="wsl", apparmor=None, bwrap=(1, USERNS_FEHLER)), Rechner(bwrap=(1, "bwrap: execvp: No such file\n"))):
            code, text = lauf(rechner)
            self.assertEqual(code, 1)
            self.assertNotIn("sudo", text)

    def test_bwrap_an_anderem_ort(self):
        rechner = Rechner()
        rechner.suchen = lambda name, pfad=None: f"/opt/{name}"
        self.assertIn("nimmt nur /usr/bin/bwrap", lauf(rechner)[1])

    def _windows(self, art, programm, gefunden, aufgeloest):
        """Rechner, auf dem `programm` unter `gefunden` liegt und nach `aufgeloest` zeigt."""
        rechner = Rechner(art=art)
        rechner.suchen = lambda name, pfad=None: gefunden if name == programm else f"/usr/bin/{name}"
        rechner.echt = lambda pfad: aufgeloest if str(pfad) == gefunden else str(pfad)
        return rechner

    def test_wsl_programm_unter_mnt_zaehlt_nicht(self):
        for name, programm in (("Git", "git"), ("Claude Code", "claude")):
            for fall, gefunden, aufgeloest in (("gefunden", f"/mnt/c/tools/{programm}", f"/usr/bin/{programm}"),
                                               ("aufgelöst", f"/usr/local/bin/{programm}", f"/mnt/c/tools/{programm}.exe")):
                with self.subTest(programm=programm, fall=fall):
                    rechner = self._windows("wsl", programm, gefunden, aufgeloest)
                    code, text = lauf(rechner)
                    self.assertEqual(code, 1, text)
                    self.assertTrue(zeile(text, name).startswith("fehlt"), text)
                    self.assertIn("In Ubuntu fehlt es: Installiere", zeile(text, name))
                    self.assertNotIn(gefunden, [b[0] for b in rechner.befehle], "das Windows-Programm wird nicht gestartet")

    def test_ausserhalb_von_wsl_zaehlt_mnt_wie_bisher(self):
        for art in ("linux", "macos"):
            for programm in ("git", "claude"):
                with self.subTest(art=art, programm=programm):
                    code, text = lauf(self._windows(art, programm, f"/mnt/platte/{programm}", f"/mnt/platte/{programm}"))
                    self.assertEqual(code, 0, text)

    def test_wsl_python_nur_im_pfad_der_pruefumgebung_ohne_mnt(self):
        rechner = Rechner(art="wsl")
        gesucht = []
        rechner.suchen = lambda name, pfad=None: gesucht.append((name, pfad)) or f"/usr/bin/{name}"
        code, text = lauf(rechner)
        self.assertEqual(code, 0, text)
        self.assertEqual([p for n, p in gesucht if n == "python3"], [pv.PFAD_PRUEFUMGEBUNG])
        self.assertFalse(any(teil == "/mnt" or teil.startswith("/mnt/") for teil in pv.PFAD_PRUEFUMGEBUNG.split(":")))

    def test_ordner_mit_leerzeichen(self):
        code, text = lauf(Rechner(), "/tmp/meine firma")
        self.assertEqual(code, 1)
        self.assertTrue(zeile(text, "Ordner der Firma").startswith("fehlt"))
        self.assertIn("Wähle einen Ordner", zeile(text, "Ordner der Firma"))

    def test_feste_werte_wie_in_den_plattformen(self):
        launcher = (REPO / "plattformen" / "launcher.py").read_text(encoding="utf-8")
        umgebung = (REPO / "plattformen" / "pruefumgebung.py").read_text(encoding="utf-8")
        self.assertIn(f'BWRAP_FREIGEGEBEN = "{pv.BWRAP}"', launcher)
        self.assertIn(f'PFAD = "{pv.PFAD_PRUEFUMGEBUNG}"', umgebung)

    def test_profil_erlaubt_nur_bwrap(self):
        regeln = [z.strip() for z in pv.PROFIL.read_text(encoding="utf-8").splitlines() if z.strip() and not z.startswith("#")]
        self.assertEqual(regeln, ["abi <abi/4.0>,", "include <tunables/global>", "profile coaseai-bwrap /usr/bin/bwrap flags=(unconfined) {",
                                  "userns,", "}"])


def schema(tabelle):
    text = (REPO / "plattformen" / "kern.py").read_text(encoding="utf-8")
    return re.search(rf"CREATE TABLE IF NOT EXISTS {tabelle} \(.*?\);", text, re.S)[0]


class Firma:
    def __init__(self, ordner):
        self.ordner = Path(ordner)
        (self.ordner / "laufzeit").mkdir()
        self.schreiben("modell.json", {"units": {"A": {}, "Q": {}}})
        self.schreiben("gruendung.json", {"quelle": "paket", "version": "1.0.0"})
        self.db = sqlite3.connect(self.ordner / "laufzeit" / "firma.sqlite")
        for tabelle in ("eintraege", "planungen", "planung_ziele", "ziel_budgets", "plaene", "freigaben", "aussenschritte", "kriterien",
                        "kriterium_ergebnisse"):
            self.db.executescript(schema(tabelle))
        self.db.execute("ALTER TABLE kriterien ADD COLUMN stufe TEXT NOT NULL DEFAULT ''")  # wie `kern.NEUE_SPALTEN`

    def schreiben(self, name, daten):
        pfad = self.ordner / "laufzeit" / name
        pfad.parent.mkdir(parents=True, exist_ok=True)
        pfad.write_text(json.dumps(daten), encoding="utf-8")

    def zeile(self, tabelle, **werte):
        spalten = {s[1]: (0 if s[2] in ("INTEGER", "REAL") else "") for s in self.db.execute(f"PRAGMA table_info({tabelle})")}
        spalten.update(werte)
        self.db.execute(f"INSERT OR REPLACE INTO {tabelle} ({', '.join(spalten)}) VALUES ({', '.join('?' * len(spalten))})", list(spalten.values()))
        self.db.commit()

    def eintrag(self, kennung, ebene, status, parent=""):
        self.zeile("eintraege", id=kennung, ebene=ebene, status=status, parent=parent)


class NaechsterSchritt(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)

    def pruefe(self, ordner, befehl, nur_du=True, rechner=None):
        rechner = rechner or Rechner()
        ausgabe = io.StringIO()
        with contextlib.redirect_stdout(ausgabe):
            self.assertEqual(ns.main(["--firma", str(ordner)], rechner), 0)
        text = ausgabe.getvalue()
        zeilen = text.splitlines()
        self.assertLessEqual(len(zeilen), 25, text)
        self.assertEqual(text.count("Nächster Schritt: "), 1, text)
        kopf = [i for i, z in enumerate(zeilen) if z in ("Befehl:", "NUR DU, selbst in deinem eigenen Terminal:")]
        self.assertEqual(len(kopf), 1, text)
        self.assertEqual(zeilen[kopf[0]].startswith("NUR DU"), nur_du, text)
        self.assertIn(befehl, zeilen[kopf[0] + 1], text)
        return text

    def test_vor_der_gruendung(self):
        self.pruefe(self.temp / "neu", "pruefe_voraussetzungen.py", nur_du=False, rechner=Rechner(fehlend={"git"}))
        self.pruefe(self.temp / "neu", "firma_gruenden.py", nur_du=False)
        (self.temp / "belegt").write_text("x", encoding="utf-8")
        self.pruefe(self.temp, "'<neuer Ordner>'", nur_du=False)

    def test_jeder_abschnitt_bis_zur_abnahme(self):
        firma = Firma(self.temp)
        mensch = ns._mensch()
        (self.temp / "laufzeit" / "STOP").write_text("", encoding="utf-8")
        self.pruefe(self.temp, "./firma start")
        (self.temp / "laufzeit" / "STOP").unlink()
        self.pruefe(self.temp, f"./firma pruefumgebung bauen --mensch {mensch}")
        firma.schreiben("pruefumgebung/coase-pruefumgebung.json", {})

        text = self.pruefe(self.temp, f"./firma sandbox messen --mensch {mensch}")  # eigener Schritt: sandbox messen
        self.assertIn("Nächster Schritt: sandbox messen", text)
        firma.schreiben("sandbox-nachweis.json", {"claude_version": "2.0.0", "punkte": {"netz": "gesperrt"}})
        self.assertIn("aktualisiert", self.pruefe(self.temp, "./firma sandbox messen"))
        firma.schreiben("sandbox-nachweis.json", {"claude_version": "2.1.0", "punkte": {"netz": "offen"}})
        self.pruefe(self.temp, "./firma sandbox messen")
        firma.schreiben("sandbox-nachweis.json", {"claude_version": "2.1.0", "punkte": {"netz": "gesperrt"}})

        self.pruefe(self.temp, "./firma lauf stabs-agent")
        firma.eintrag("Z-1", "ziel", "entwurf")
        self.pruefe(self.temp, "Stelle Z-1")
        firma.zeile("freigaben", id="A-1", art="ziel", status="offen")
        self.pruefe(self.temp, f"./firma freigabe erteilen A-1 --mensch {mensch}")
        firma.zeile("freigaben", id="A-1", art="ziel", status="erteilt")
        firma.eintrag("Z-1", "ziel", "bereit")
        for einheit in ("A", "Q", "pruefzelle"):
            self.pruefe(self.temp, f"./firma plan einheit {einheit} betrieb <Betrag> --mensch {mensch}")
            firma.zeile("plaene", ebene="einheit", bezug=einheit, topf="betrieb")
        self.pruefe(self.temp, "./firma plan ziel Z-1 betrieb")
        firma.zeile("ziel_budgets", ziel="Z-1", topf="betrieb")
        self.pruefe(self.temp, "./firma planung starten --etappen 2")
        firma.zeile("planungen", id="PL-1", status="einheiten")
        firma.zeile("planung_ziele", ziel="Z-1", planung="PL-1")
        self.pruefe(self.temp, "./firma takt --einmal")
        firma.zeile("planungen", id="PL-1", status="freigegeben")
        firma.eintrag("F-1", "feature", "bereit", "Z-1")
        firma.eintrag("S-1", "story", "bereit", "F-1")
        self.assertIn("Stories: 1 bereit", self.pruefe(self.temp, "./firma takt --einmal"))
        firma.eintrag("F-1", "feature", "abgenommen", "Z-1")
        self.pruefe(self.temp, f"./firma ziel abnehmen Z-1 --mensch {mensch}")
        firma.eintrag("Z-1", "ziel", "abgenommen")
        self.assertIn("Geschafft", self.pruefe(self.temp, "./firma stab"))

    def am_ende(self, feature="bereit"):
        """Eine Firma mit freigegebener Planung zum Ziel Z-1 und einem Feature F-1."""
        firma = Firma(self.temp)
        firma.schreiben("pruefumgebung/coase-pruefumgebung.json", {})
        firma.eintrag("Z-1", "ziel", "bereit")
        firma.zeile("planungen", id="PL-1", status="freigegeben")
        firma.zeile("planung_ziele", ziel="Z-1", planung="PL-1")
        firma.eintrag("F-1", "feature", feature, "Z-1")
        return firma

    def nenne(self, befehl):
        return self.pruefe(self.temp, befehl, rechner=Rechner(art="macos"))

    def test_review_offen(self):
        firma = self.am_ende()
        mensch = ns._mensch()
        firma.eintrag("Z-2", "ziel", "bereit")
        firma.eintrag("F-2", "feature", "bereit", "Z-2")
        firma.zeile("aussenschritte", id="AS-1", art="review", bezug="F-2", status="anfrage")  # anderes Ziel
        firma.zeile("aussenschritte", id="AS-2", art="werkzeug", bezug="F-1", status="anfrage")
        firma.zeile("aussenschritte", id="AS-3", art="review", bezug="F-1", status="abgeschlossen")
        self.nenne("./firma takt --einmal")
        for status in ("anfrage", "in_arbeit"):
            firma.zeile("aussenschritte", id="AS-4", art="review", bezug="F-1", status=status)
            text = self.nenne(f"--weg {mensch} --mensch {mensch}")
            self.assertIn("./firma lauf architekt --auftrag 'Bearbeite den Außenschritt AS-4: Review zu F-1", text)
            self.assertIn("Schließ das Review nicht selbst ab", text)
        firma.eintrag("F-1", "feature", "abgenommen", "Z-1")  # an einem beendeten Eintrag hält es nichts mehr auf
        self.nenne("./firma ziel abnehmen Z-1")

    def test_kriterien_offen_teilweise_und_alle_da(self):
        firma = self.am_ende("abgenommen")
        mensch = ns._mensch()
        for schluessel in ("k1_datei_muss", "k2_commit_muss"):
            firma.zeile("kriterien", eintrag="Z-1", schluessel=schluessel, version=1, stufe="muss", pruefart="urteil")
        befehl = "./firma kriterium ergebnis Z-1 {} --status erfuellt"
        text = self.nenne(befehl.format("k1_datei_muss"))
        self.assertIn(f"--mensch {mensch}", text)
        firma.zeile("kriterium_ergebnisse", id="KE-1", eintrag="Z-1", schluessel="k1_datei_muss", version=1, status="erfuellt")
        self.nenne(befehl.format("k2_commit_muss"))
        firma.zeile("kriterium_ergebnisse", id="KE-2", eintrag="Z-1", schluessel="k2_commit_muss", version=1, status="nicht_erfuellt")
        self.nenne(befehl.format("k2_commit_muss"))
        firma.zeile("kriterium_ergebnisse", id="KE-3", eintrag="Z-1", schluessel="k2_commit_muss", version=1, status="erfuellt")
        self.nenne("./firma ziel abnehmen Z-1")
        firma.zeile("kriterien", eintrag="Z-1", schluessel="k1_datei_muss", version=2, stufe="muss", pruefart="urteil")  # neue Fassung: wieder offen
        self.nenne(befehl.format("k1_datei_muss"))

    def test_muss_wie_bei_der_zielabnahme(self):
        firma = self.am_ende("abgenommen")
        for schluessel, stufe, pruefart in (("a_soll", "soll", "urteil"), ("b_kann", "kann", "urteil"), ("c_test", "muss", "test"),
                                            ("d_review", "", "fachreview")):
            firma.zeile("kriterien", eintrag="Z-1", schluessel=schluessel, version=1, stufe=stufe, pruefart=pruefart)
        self.nenne("./firma ziel abnehmen Z-1")
        firma.zeile("kriterien", eintrag="Z-1", schluessel="umsatz", version=1, stufe="", pruefart="urteil")  # ohne Stufe und ohne _muss
        self.nenne("./firma kriterium ergebnis Z-1 umsatz --status erfuellt")
        backlog = (REPO / "plattformen" / "backlog.py").read_text(encoding="utf-8")
        self.assertIn('VERERBT = (*prueflauf.MECHANISCH, "fachreview")', backlog)
        self.assertIn('MECHANISCH = ("test", "linter", "schema")', (REPO / "plattformen" / "prueflauf.py").read_text(encoding="utf-8"))
        self.assertIn(f"MUSS = {ns.MUSS}".replace("'", '"'), (REPO / "plattformen" / "zielblick.py").read_text(encoding="utf-8"))

    def test_macos_und_firma_aus_dem_repo_ohne_sandbox_messen(self):
        firma = Firma(self.temp)
        firma.schreiben("pruefumgebung/coase-pruefumgebung.json", {})
        self.pruefe(self.temp, "./firma lauf stabs-agent", rechner=Rechner(art="macos"))
        (self.temp / "laufzeit" / "gruendung.json").unlink()
        self.pruefe(self.temp, "./firma lauf stabs-agent")

    def test_liest_nur(self):
        firma = Firma(self.temp)
        firma.schreiben("pruefumgebung/coase-pruefumgebung.json", {})
        stand = {p: p.read_bytes() for p in self.temp.rglob("*") if p.is_file()}
        ns.bestimmen(self.temp, Rechner(art="macos"))
        self.assertEqual({p: p.read_bytes() for p in self.temp.rglob("*") if p.is_file()}, stand)

    def test_datenbank_im_wal_modus_wie_in_der_firma(self):
        firma = Firma(self.temp)
        firma.schreiben("pruefumgebung/coase-pruefumgebung.json", {})
        firma.db.execute("PRAGMA journal_mode=WAL")
        firma.eintrag("Z-1", "ziel", "entwurf")
        self.pruefe(self.temp, "Stelle Z-1", rechner=Rechner(art="macos"))  # während die Plattform sie offen hat
        firma.db.close()
        self.pruefe(self.temp, "Stelle Z-1", rechner=Rechner(art="macos"))  # und wenn niemand sie offen hat

    def test_unlesbare_datenbank(self):
        firma = Firma(self.temp)
        firma.schreiben("pruefumgebung/coase-pruefumgebung.json", {})
        firma.db.close()
        (self.temp / "laufzeit" / "firma.sqlite").write_bytes(b"kaputt" * 100)
        self.pruefe(self.temp, "./firma status", nur_du=False, rechner=Rechner(art="macos"))


if __name__ == "__main__":
    unittest.main()
