"""S-745 (F-215): das feste Skript des entfernten Messrechners (`einrichtung_pruefen`, `rueckbau`) und der Schalter `messrechner` im Modell.

Der Rechner ist nachgestellt (Home im TMP, Antworten von docker und PowerShell); an echter Hardware prüft dieser Test nichts."""
import base64
import errno
import hashlib
import importlib.util
import io
import json
import os
import signal
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import yaml

from hilfe import FirmaTest  # setzt sys.path auf plattformen/

import fern_lauf
import kern
import messlauf

PLATTFORMEN = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("messrechner_pruefskript", PLATTFORMEN / "messrechner" / "ssh_pruefen.py")
pruefskript = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pruefskript)
skript = pruefskript.messrechner  # dasselbe Modul, das das Prüfskript nutzt

KERNEL = "5.15.167.4-microsoft-standard-WSL2\n"
MOUNTS = "22 1 8:32 / / rw,relatime - ext4 /dev/sdc rw\n30 22 0:40 / /mnt/c rw - 9p C:\\134 rw\n"
EIGENE = 'restrict,command="python3 /x/messrechner.py" ssh-ed25519 AAAAMAC coase-messrechner'
FREMDE = "ssh-ed25519 AAAAFREMD gruender@haus"
CONTAINERNAME = "coase-mess-0123456789abcdef"
VERBINDUNG = "192.0.2.10 50000 192.0.2.20 22"  # S-1770: erfundene Adressen aus dem Dokumentationsnetz, die erste ist Main


class Docker:
    """Antworten von docker und PowerShell; `rm` entfernt wirklich aus dem nachgestellten Bestand."""

    def __init__(self):
        self.system, self.ziel, self.proben = "Ubuntu 26.04 LTS", "unix:///var/run/docker.sock", "2"
        self.container, self.images = [CONTAINERNAME, "fremder-container"], ["sha256:" + "a" * 64]
        self.aus, self.klemmt, self.aufrufe = False, False, []
        self.volumes, self.host = [], skript.HOST_FREI

    def __call__(self, argv):
        self.aufrufe.append(argv)
        if argv[0] == skript.POWERSHELL:
            wert = self.host if argv[-1] == skript.HOST_ABFRAGE else self.proben
            return (0, wert + "\r\n") if wert else (127, "")
        if self.aus:
            return 127, ""
        art = argv[1]
        if art == "volume":
            if argv[2] == "ls":
                return 0, "".join(v + "\n" for v in self.volumes)
            if self.klemmt:
                return 1, ""
            self.volumes.remove(argv[-1])
            return 0, ""
        if art == "info":
            return 0, self.system + "\n"
        if art == "context":
            return 0, self.ziel + "\n"
        if art == "ps":
            return 0, "".join(n + "\n" for n in self.container)
        if art == "images":
            return 0, "".join(i + "\n" for i in self.images)
        if self.klemmt:
            return 1, ""
        (self.container if art == "rm" else self.images).remove(argv[-1])
        return 0, ""


class Grundlage(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.wurzel = Path(os.path.realpath(temp.name))
        self.home = self.wurzel / "home"
        (self.home / ".ssh").mkdir(parents=True)
        (self.home / skript.ORDNER / "lauf").mkdir(parents=True)
        self.schluessel = self.home / ".ssh" / "authorized_keys"
        self.schluessel.write_text(f"# Kopf\n{FREMDE}\n{EIGENE}\n", encoding="utf-8")
        os.chmod(self.schluessel, 0o600)
        (self.wurzel / "osrelease").write_text(KERNEL, encoding="utf-8")
        (self.wurzel / "mountinfo").write_text(MOUNTS, encoding="utf-8")
        self.docker = Docker()

    def rechner(self, home=None, umgebung=None):
        return skript.Rechner(home=home or self.home, lauf=self.docker, umgebung={"SSH_CONNECTION": VERBINDUNG, **(umgebung or {})},
                              osrelease=self.wurzel / "osrelease", verbinden=self.verbinden, routen=self.wurzel / "route",
                              mountinfo=self.wurzel / "mountinfo", kennung="WEGWERF-1", temp=[self.wurzel / "tmp"],
                              konten=[self.wurzel / "root", self.wurzel / "konten"], system_gitconfig=self.wurzel / "gitconfig")

    def verbinden(self, adresse, port):
        """S-1770: nachgestellt, nie eine echte Verbindung. `offene_ports` sind die Ports von Main, die antworten."""
        return "erreicht" if port in getattr(self, "offene_ports", ()) else "nicht_erreicht"

    def rot(self, rechner=None):
        stand = skript.einrichtung_pruefen(rechner or self.rechner())
        return [p["id"] for p in stand["pruefungen"] if not p["ok"]]


class EinrichtungPruefen(Grundlage):
    def test_vollstaendige_einrichtung_ist_gruen_und_aendert_nichts(self):
        vorher = self.schluessel.read_bytes()
        stand = skript.einrichtung_pruefen(self.rechner())
        self.assertEqual((stand["ergebnis"], self.rot()), ("gruen", []))
        self.assertFalse(stand["keine_reste"])
        self.assertEqual(self.schluessel.read_bytes(), vorher)
        self.assertNotIn("rm", [a[1] for a in self.docker.aufrufe])

    def test_ohne_wsl2_rot(self):
        (self.wurzel / "osrelease").write_text("6.8.0-generic\n", encoding="utf-8")
        self.assertEqual(self.rot(), ["wsl2"])

    def test_ordner_fehlt_oder_ist_ein_verweis_rot(self):
        os.rename(self.home / skript.ORDNER, self.wurzel / "anderswo")
        self.assertEqual(self.rot(), ["arbeitsordner"])
        os.symlink(self.wurzel / "anderswo", self.home / skript.ORDNER)
        self.assertEqual(self.rot(), ["arbeitsordner"])

    def test_windows_laufwerk_ist_nicht_das_wsl_dateisystem(self):
        (self.wurzel / "mountinfo").write_text(MOUNTS + f"40 22 0:41 / {self.home} rw - 9p C:\\134 rw\n", encoding="utf-8")
        self.assertEqual(self.rot(), ["wsl_dateisystem"])
        self.assertEqual(skript.dateisystem("/mnt/c/Users/x", MOUNTS), "9p")
        self.assertEqual(skript.dateisystem("/home/x", ""), "")

    def test_synchronisierte_ordner_rot(self):
        for name in ("OneDrive", "OneDrive - Firma", "Google Drive", "GoogleDrive", "iCloudDrive", "iCloud Drive", "Mobile Documents", "Dropbox"):
            with self.subTest(name=name):
                home = self.wurzel / name / "u"
                (home / skript.ORDNER).mkdir(parents=True)
                self.assertEqual(self.rot(self.rechner(home=home)), ["nicht_synchronisiert"])

    def test_probenuebermittlung_nur_nie_senden_ist_gruen(self):
        for wert in ("0", "1", "3", ""):
            with self.subTest(wert=wert):
                self.docker.proben = wert
                self.assertEqual(self.rot(), ["probenuebermittlung_aus"])

    def test_docker_desktop_und_entfernter_daemon_rot(self):
        self.docker.system = "Docker Desktop"
        self.assertEqual(self.rot(), ["container_laufzeit"])
        self.docker.system, self.docker.ziel = "Ubuntu", "tcp://192.0.2.8:2375"
        self.assertEqual(self.rot(), ["laufzeit_lokal"])
        self.docker.ziel = "unix:///var/run/docker.sock"
        self.assertEqual(self.rot(self.rechner(umgebung={"DOCKER_HOST": "ssh://anderer"})), ["laufzeit_lokal"])

    def test_konto_der_laufzeit_rot(self):
        (self.home / ".docker").mkdir()
        datei = self.home / ".docker" / "config.json"
        for inhalt in ('{"auths": {"registry": {}}}', '{"credsStore": "desktop"}', "kein json", "[]"):
            with self.subTest(inhalt=inhalt):
                datei.write_text(inhalt, encoding="utf-8")
                self.assertEqual(self.rot(), ["laufzeit_ohne_konto"])
        datei.write_text('{"auths": {}, "currentContext": "default"}', encoding="utf-8")
        self.assertEqual(self.rot(), [])


class Rueckbau(Grundlage):
    def test_entfernt_schluessel_container_image_und_ordner_ohne_reste(self):
        stand = skript.rueckbau(self.rechner())
        self.assertEqual((stand["ergebnis"], stand["fehler"], stand["keine_reste"]), ("gruen", [], True))
        self.assertEqual(self.schluessel.read_text(encoding="utf-8"), f"# Kopf\n{FREMDE}\n")
        self.assertEqual(self.schluessel.stat().st_mode & 0o777, 0o600)
        self.assertEqual(os.listdir(self.home / ".ssh"), ["authorized_keys"])
        self.assertEqual((self.docker.container, self.docker.images), (["fremder-container"], []))
        self.assertFalse((self.home / skript.ORDNER).exists())
        self.assertTrue(skript.einrichtung_pruefen(self.rechner())["keine_reste"])
        self.assertEqual(skript.rueckbau(self.rechner())["ergebnis"], "gruen")  # ein zweiter Lauf ändert nichts

    def test_schluessel_wird_vor_allem_anderen_widerrufen(self):
        gesehen = []

        def lauf(argv):
            gesehen.append(skript.schluesselzeilen(self.rechner()))
            return self.docker(argv)

        r = self.rechner()
        r.lauf = lauf
        skript.rueckbau(r)
        self.assertEqual(set(gesehen), {0})

    def test_nach_dem_widerruf_traegt_keine_schluesseldatei_mehr_den_schluessel_des_macs(self):
        """sshd nimmt eine Anmeldung nur an, wenn der öffentliche Schlüssel in einer Schlüsseldatei steht. Nachgestellt: keine echte SSH-Anmeldung."""
        (self.home / ".ssh" / "authorized_keys2").write_text(EIGENE + "\n", encoding="utf-8")

        def traeger():
            return [n for n in skript.SCHLUESSELDATEIEN if "AAAAMAC" in (self.home / ".ssh" / n).read_text(encoding="utf-8")]

        self.assertEqual(traeger(), list(skript.SCHLUESSELDATEIEN))
        self.assertEqual(skript.rueckbau(self.rechner())["ergebnis"], "gruen")
        self.assertEqual(traeger(), [])

    def test_jede_zeile_mit_marke_oder_messskript_faellt(self):
        self.schluessel.write_text(f"ssh-ed25519 AAAA1 {skript.MARKE}\n" + 'command="/y/messrechner.py" ssh-ed25519 AAAA2 anders\n' + FREMDE, encoding="utf-8")
        skript.rueckbau(self.rechner())
        self.assertEqual(self.schluessel.read_text(encoding="utf-8"), FREMDE)

    def test_was_bleibt_macht_den_rueckbau_rot(self):
        self.docker.klemmt = True
        stand = skript.rueckbau(self.rechner())
        self.assertEqual((stand["ergebnis"], stand["keine_reste"]), ("rot", False))
        self.assertEqual(stand["fehler"], [f"container: {CONTAINERNAME}", "image: sha256:" + "a" * 64])
        self.assertEqual(stand["reste"]["schluessel"], 0)

    def test_ohne_laufzeit_ist_nichts_festgestellt(self):
        self.docker.aus = True
        stand = skript.rueckbau(self.rechner())
        self.assertEqual((stand["ergebnis"], stand["reste"]["images"], stand["reste"]["container"]), ("rot", None, None))
        self.assertFalse((self.home / skript.ORDNER).exists())

    def test_verweis_als_arbeitsordner_loescht_nie_das_ziel(self):
        ziel = self.wurzel / "fremd"
        os.rename(self.home / skript.ORDNER, ziel)
        os.symlink(ziel, self.home / skript.ORDNER)
        self.assertEqual(skript.rueckbau(self.rechner())["ergebnis"], "gruen")
        self.assertTrue((ziel / "lauf").is_dir())


class Aufruf(Grundlage):
    def test_nur_die_festen_unterbefehle(self):
        for argv in ([], ["sh"], ["rueckbau", "/"], ["einrichtung_pruefen;id"], ["messen", "/"]):
            with self.subTest(argv=argv):
                aus = io.StringIO()
                self.assertEqual(skript.main(argv, self.rechner(), aus), 2)
                self.assertEqual(json.loads(aus.getvalue())["grund"], "unterbefehl_unbekannt")
        self.assertEqual(self.docker.aufrufe, [])

    def test_ausgabe_traegt_kennung_und_pruefsumme(self):
        aus = io.StringIO()
        self.assertEqual(skript.main(["einrichtung_pruefen"], self.rechner(), aus), 0)
        meldung = json.loads(aus.getvalue())
        self.assertEqual((meldung["rechner"], meldung["unterbefehl"], meldung["ergebnis"]), ("WEGWERF-1", "einrichtung_pruefen", "gruen"))
        self.assertRegex(meldung["skript_sha256"], r"^[0-9a-f]{64}$")

    def test_fehlendes_programm_ist_kein_erfolg(self):
        self.assertEqual(skript.ausfuehren([str(self.wurzel / "gibt-es-nicht")]), (127, ""))


PUB = "ssh-ed25519 " + base64.b64encode(b"schluessel-des-firmen-macs").decode()
HOSTKEY = "ssh-ed25519 " + base64.b64encode(b"host-schluessel").decode()
MODELL = {"messrechner": [{"kennung": "WEGWERF-1", "host_schluessel": HOSTKEY, "host_fingerprint": pruefskript.fingerprint(HOSTKEY)}]}


class Beschraenkt(Grundlage):
    """S-744: ein Rechner mit Skript im Arbeitsordner, ohne Laufreste, mit der festen Schlüsselzeile."""

    def setUp(self):
        super().setUp()
        self.zeile = skript.schluesselzeile(PUB + " mac@firma")
        self.schluessel.write_text(f"{FREMDE}\n{self.zeile}\n", encoding="utf-8")
        os.rmdir(self.home / skript.ORDNER / "lauf")
        (self.home / skript.ORDNER / skript.SKRIPT).write_text("# Skript\n", encoding="utf-8")
        self.docker.container = []
        (self.wurzel / "tmp").mkdir()


class SshBeschraenkung(Beschraenkt):
    def nicht_ok(self):
        return [name for name, ok, _ in skript.ssh_pruefungen(self.rechner()) if not ok]

    def test_zeile_traegt_command_und_die_verbote(self):
        self.assertTrue(self.zeile.startswith(f'command="python3 -I {skript.ORDNER}/messrechner.py ssh",no-pty,no-agent-forwarding,no-port-forwarding,'))
        self.assertTrue(self.zeile.endswith(f"{PUB} {skript.MARKE}"))
        self.assertEqual(self.nicht_ok(), [])
        for falsch in ("ssh-rsa AAAA", PUB + "\n" + PUB, ""):
            with self.subTest(falsch=falsch), self.assertRaises(ValueError):
                skript.schluesselzeile(falsch)

    def test_gelockerte_zeile_ist_rot(self):
        for zeile in (self.zeile.replace("no-pty,", ""), self.zeile.replace("no-port-forwarding", "port-forwarding"), "restrict,pty," + self.zeile,
                      self.zeile.replace(" ssh\"", " ssh; sh\""), f"{PUB} {skript.MARKE}"):
            with self.subTest(zeile=zeile):
                self.schluessel.write_text(zeile + "\n", encoding="utf-8")
                self.assertIn("schluessel_beschraenkt", self.nicht_ok())

    def test_zweite_zeile_mit_demselben_schluessel_ist_rot(self):
        self.schluessel.write_text(f"{PUB} frei\n{self.zeile}\n", encoding="utf-8")
        self.assertEqual(self.nicht_ok(), ["schluessel_nur_einmal"])
        (self.home / ".ssh" / "authorized_keys2").write_text(self.zeile + "\n", encoding="utf-8")
        self.assertIn("eine_schluesselzeile", self.nicht_ok())

    def test_widerruf_in_einem_schritt(self):
        skript.rueckbau(self.rechner())
        self.assertEqual(self.schluessel.read_text(encoding="utf-8"), FREMDE + "\n")


class FreierBefehl(Beschraenkt):
    def test_hinter_command_zaehlt_nur_ein_woertlicher_unterbefehl(self):
        for wunsch in ("id", "sh -c id", "einrichtung_pruefen; id", "einrichtung_pruefen ", "rueckbau /", "ssh", "messrechner.py", ""):
            with self.subTest(wunsch=wunsch):
                aus = io.StringIO()
                self.assertEqual(skript.main(["ssh"], self.rechner(umgebung={"SSH_ORIGINAL_COMMAND": wunsch}), aus), 2)
                self.assertEqual(json.loads(aus.getvalue())["grund"], "unterbefehl_unbekannt")
        self.assertEqual(self.docker.aufrufe, [])
        aus = io.StringIO()
        self.assertEqual(skript.main(["ssh"], self.rechner(umgebung={"SSH_ORIGINAL_COMMAND": "einrichtung_pruefen"}), aus), 0)
        self.assertEqual(json.loads(aus.getvalue())["unterbefehl"], "einrichtung_pruefen")

    def test_das_skript_selbst_fuehrt_den_wunsch_nicht_aus(self):
        spur = self.wurzel / "spur"
        lauf = subprocess.run([sys.executable, "-I", str(PLATTFORMEN / "messrechner" / "messrechner.py"), "ssh"], capture_output=True, text=True,
                              env={**os.environ, "SSH_ORIGINAL_COMMAND": f"touch {spur}"}, timeout=60)
        self.assertEqual((lauf.returncode, json.loads(lauf.stdout)["ergebnis"]), (2, "abgewiesen"))
        self.assertFalse(spur.exists())


class Aufraeumen(Beschraenkt):
    def hinterlassen(self, platz=None):
        """Was ein Lauf anlegt: Quellstand mit Git-Objekt, ein Container der Plattform und ein benanntes Volume."""
        quelle = (platz.pfad if platz else self.home / skript.ORDNER / "lauf") / "quelle"
        (quelle / ".git" / "objects").mkdir(parents=True)
        (quelle / "modul.py").write_text("x = 1\n", encoding="utf-8")
        (self.home / skript.ORDNER / "commit.bundle").write_bytes(b"x")
        self.docker.container.append(CONTAINERNAME)
        self.docker.volumes.append("messdaten")
        return "fertig"

    def ausserhalb(self, platz=None):
        """Was ein Lauf außerhalb von Arbeitsordner und Plattformnamen anlegt."""
        self.hinterlassen(platz)
        self.docker.container.append("hilfscontainer")
        (self.wurzel / "tmp" / "klon" / ".git" / "objects").mkdir(parents=True)
        (self.wurzel / "tmp" / "klon" / "modul.py").write_text("x = 1\n", encoding="utf-8")
        (self.home / "neu").mkdir()
        (self.home / "neu" / "modul.py").write_text("x = 1\n", encoding="utf-8")
        (self.home / "vorher" / "spiegel" / "objects").mkdir(parents=True)
        (self.home / "vorher" / "spiegel" / "HEAD").write_text("ref\n", encoding="utf-8")
        (self.home / "vorher" / "commit.pack").write_bytes(b"x")

    def sauber(self):
        self.assertEqual((self.docker.container, self.docker.volumes), ([], []))
        self.assertEqual(os.listdir(self.home / skript.ORDNER), [skript.SKRIPT])
        self.assertEqual(os.listdir(self.wurzel / "tmp"), [])
        self.assertEqual(sorted(os.listdir(self.home)), sorted([".ssh", skript.ORDNER, "vorher"]))
        self.assertEqual(os.listdir(self.home / "vorher"), ["notiz"])

    def vorher(self):
        (self.home / "vorher").mkdir()
        (self.home / "vorher" / "notiz").write_text("bleibt\n", encoding="utf-8")

    def test_nach_dem_lauf_bleibt_nur_das_skript(self):
        ergebnis, danach = skript.lauf_mit_aufraeumen(self.rechner(), self.hinterlassen)
        self.assertEqual((ergebnis, danach["ergebnis"], danach["fehler"]), ("fertig", "gruen", []))
        self.assertEqual(os.listdir(self.home / skript.ORDNER), [skript.SKRIPT])
        self.assertEqual((self.docker.container, self.docker.volumes), ([], []))

    def test_volume_und_git_objekt_ausserhalb_des_arbeitsordners_werden_entfernt(self):
        self.vorher()
        _, danach = skript.lauf_mit_aufraeumen(self.rechner(), self.ausserhalb)
        self.assertEqual((danach["ergebnis"], danach["fehler"]), ("gruen", []))
        self.sauber()

    def test_nach_abbruch_ohne_aufraeumen_entfernt_der_naechste_lauf_die_reste(self):
        """Nachgestellt wie SIGKILL oder Stromausfall: Bestand gemerkt, gearbeitet, nie aufgeräumt."""
        self.vorher()
        skript._bestand_merken(self.rechner())
        self.ausserhalb()
        _, danach = skript.lauf_mit_aufraeumen(self.rechner(), lambda _platz: None)
        self.assertEqual(danach["ergebnis"], "gruen")
        self.sauber()

    def test_was_vor_dem_lauf_da_war_bleibt_und_macht_rot(self):
        self.docker.container, self.docker.volumes = ["fremder-container"], ["alt"]
        (self.wurzel / "tmp" / "alt.bundle").write_bytes(b"x")
        _, danach = skript.lauf_mit_aufraeumen(self.rechner(), self.hinterlassen)
        self.assertEqual((danach["ergebnis"], danach["fehler"]), ("rot", []))
        self.assertEqual((self.docker.container, self.docker.volumes), (["fremder-container"], ["alt"]))
        self.assertTrue((self.wurzel / "tmp" / "alt.bundle").exists())

    def test_nicht_entfernbares_volume_ist_rot_und_wird_wieder_versucht(self):
        def arbeit(_platz):
            self.docker.volumes.append("messdaten")
            self.docker.klemmt = True

        _, danach = skript.lauf_mit_aufraeumen(self.rechner(), arbeit)
        self.assertEqual((danach["ergebnis"], danach["fehler"]), ("rot", ["volume: messdaten"]))
        self.docker.klemmt = False
        self.assertEqual(skript.aufraeumen(self.rechner())["ergebnis"], "gruen")
        self.assertEqual(self.docker.volumes, [])

    def test_ohne_feststellbaren_bestand_kein_lauf(self):
        self.docker.aus, gelaufen = True, []
        with self.assertRaises(RuntimeError):
            skript.lauf_mit_aufraeumen(self.rechner(), lambda _platz: gelaufen.append(1))
        self.assertEqual(gelaufen, [])

    def test_nacktes_repo_im_home_loescht_nie_das_home(self):
        def arbeit(_platz):
            (self.home / "objects").mkdir()
            (self.home / "HEAD").write_text("ref\n", encoding="utf-8")

        _, danach = skript.lauf_mit_aufraeumen(self.rechner(), arbeit)
        self.assertEqual((danach["ergebnis"], danach["fehler"]), ("rot", [f"geschuetzt: {self.home}"]))
        self.assertTrue(self.schluessel.exists())

    def test_auch_bei_ausnahme_und_signal(self):
        for ausloesen in (lambda: (_ for _ in ()).throw(RuntimeError("kaputt")), lambda: signal.raise_signal(signal.SIGTERM)):
            def arbeit(platz):
                self.hinterlassen(platz)
                ausloesen()

            vorher = signal.getsignal(signal.SIGTERM)
            with self.assertRaises((RuntimeError, SystemExit)):
                skript.lauf_mit_aufraeumen(self.rechner(), arbeit)
            self.assertEqual(os.listdir(self.home / skript.ORDNER), [skript.SKRIPT])
            self.assertEqual((self.docker.container, self.docker.volumes), ([], []))
            self.assertEqual(signal.getsignal(signal.SIGTERM), vorher)

    def test_jeder_rest_macht_rot(self):
        self.assertTrue(skript.ohne_laufreste(skript.laufreste(self.rechner())))
        (self.wurzel / "tmp" / "alt.bundle").write_bytes(b"x")
        (self.home / "spiegel" / "objects").mkdir(parents=True)
        (self.home / "spiegel" / "HEAD").write_text("ref\n", encoding="utf-8")
        self.docker.container, self.docker.volumes, self.docker.host = ["fremder-container"], ["abc"], "funde=1 docker=0"
        stand = skript.laufreste(self.rechner())
        self.assertEqual(stand["git_objekte"], sorted([str(self.home / "spiegel"), str(self.wurzel / "tmp" / "alt.bundle")]))
        self.assertEqual((stand["container"], stand["volumes"], stand["windows_host"]), (["fremder-container"], ["abc"], "funde=1 docker=0"))
        self.assertEqual(skript.aufraeumen(self.rechner())["ergebnis"], "rot")
        self.assertEqual(self.docker.container, ["fremder-container"])

    def test_nicht_feststellbar_ist_rot(self):
        self.docker.aus, self.docker.host = True, ""
        stand = skript.laufreste(self.rechner())
        self.assertEqual((stand["container"], stand["volumes"], stand["windows_host"]), (None, None, None))
        self.assertFalse(skript.ohne_laufreste(stand))


class ParalleleLaeufe(Beschraenkt):
    """S-797 (F-216): mehrere gleichzeitige Läufe auf einem Rechner, je mit eigenem Platz und eigenem Aufräumen. Gleichzeitig heißt hier verschachtelt: Der
    zweite Lauf beginnt in der Arbeit des ersten (die Sperren sind flock je Öffnung und gelten auch im selben Prozess)."""
    A, B = "coase-mess-" + "a" * 16, "coase-mess-" + "b" * 16

    def platz(self, nummer):
        return self.home / skript.ORDNER / f"lauf-{nummer}"

    def test_zwei_gleichzeitige_laeufe_je_eigener_arbeitsordner_dritter_abgewiesen(self):
        self.assertEqual(skript.PLAETZE, 2)
        gesehen, dritter = [], []

        def zweiter(platz):
            gesehen.append(platz.pfad)
            (platz.pfad / "quelle").mkdir()
            (platz.pfad / "quelle" / "b.py").write_text("b\n", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "^lauf_aktiv$"):
                skript.lauf_mit_aufraeumen(self.rechner(), lambda _p: dritter.append(1))
            self.assertTrue((self.platz(1) / "quelle" / "a.py").exists())  # der abgewiesene berührt keinen Platz
            self.assertTrue((self.platz(2) / "quelle" / "b.py").exists())
            return "b"

        def erster(platz):
            gesehen.append(platz.pfad)
            (platz.pfad / "quelle").mkdir()
            (platz.pfad / "quelle" / "a.py").write_text("a\n", encoding="utf-8")
            return skript.lauf_mit_aufraeumen(self.rechner(), zweiter)

        ergebnis, danach = skript.lauf_mit_aufraeumen(self.rechner(), erster)
        self.assertEqual(gesehen, [self.platz(1), self.platz(2)])
        self.assertEqual((ergebnis[0], ergebnis[1]["ergebnis"], danach["ergebnis"], dritter), ("b", "gruen", "gruen", []))
        self.assertEqual(os.listdir(self.home / skript.ORDNER), [skript.SKRIPT])

    def test_jeder_lauf_raeumt_nur_seinen_ordner_und_seine_reste(self):
        def zweiter(platz):
            (platz.pfad / "quelle").mkdir()
            platz.container = self.B
            self.docker.container.append(self.B)
            self.docker.volumes.append("messdaten")  # nicht zuzuordnen: bleibt, bis kein Lauf mehr läuft
            (self.home / "neu").mkdir()

        def erster(platz):
            (platz.pfad / "quelle").mkdir()
            (platz.pfad / "quelle" / "a.py").write_text("a\n", encoding="utf-8")
            platz.container = self.A
            self.docker.container.append(self.A)
            _, danach = skript.lauf_mit_aufraeumen(self.rechner(), zweiter)
            self.assertEqual((danach["ergebnis"], danach["fehler"], danach["andere_laeufe"]), ("gruen", [], ["lauf-1"]))
            self.assertFalse(os.path.lexists(self.platz(2)))
            self.assertEqual(self.docker.container, [self.A])  # nur der eigene Container ist weg
            self.assertTrue((self.platz(1) / "quelle" / "a.py").exists())
            self.assertEqual(self.docker.volumes, ["messdaten"])
            self.assertTrue((self.home / "neu").exists())

        _, danach = skript.lauf_mit_aufraeumen(self.rechner(), erster)
        self.assertEqual((danach["ergebnis"], danach["fehler"]), ("gruen", []))  # der letzte räumt über den Bestand auf
        self.assertEqual((self.docker.container, self.docker.volumes), ([], []))
        self.assertEqual(sorted(os.listdir(self.home)), [".ssh", skript.ORDNER])
        self.assertEqual(os.listdir(self.home / skript.ORDNER), [skript.SKRIPT])

    def test_fremder_container_eines_laufenden_laufs_bleibt_bei_ausnahme_des_anderen(self):
        def zweiter(platz):
            platz.container = self.B
            self.docker.container.append(self.B)
            raise RuntimeError("kaputt")

        def erster(platz):
            self.docker.container.append(self.A)
            with self.assertRaisesRegex(RuntimeError, "^kaputt$"):
                skript.lauf_mit_aufraeumen(self.rechner(), zweiter)
            self.assertEqual(self.docker.container, [self.A])  # der Container des laufenden ersten bleibt
            self.assertTrue(self.platz(1).is_dir())
            self.assertFalse(os.path.lexists(self.platz(2)))

        _, danach = skript.lauf_mit_aufraeumen(self.rechner(), erster)
        self.assertEqual((danach["ergebnis"], self.docker.container), ("gruen", []))

    def test_liegengebliebener_platz_wird_vom_naechsten_lauf_geleert(self):
        def zweiter(platz):
            self.assertEqual(list(platz.pfad.iterdir()), [])

        def erster(_platz):
            self.platz(2).mkdir()
            (self.platz(2) / "alt.py").write_text("x\n", encoding="utf-8")  # wie nach SIGKILL: kein Lauf hält den Platz
            skript.lauf_mit_aufraeumen(self.rechner(), zweiter)

        skript.lauf_mit_aufraeumen(self.rechner(), erster)
        self.assertEqual(os.listdir(self.home / skript.ORDNER), [skript.SKRIPT])

    def test_messen_dritter_gleichzeitiger_lauf_ist_abgewiesen(self):
        tiefe, antworten = [], []

        def ein_lauf(_r, platz, _ein, _puls):
            tiefe.append(platz.pfad.name)
            if len(tiefe) < 3:
                aus = io.StringIO()
                antworten.append((skript.main(["messen"], self.rechner(), aus, ein=io.BytesIO()), json.loads(aus.getvalue())))
            return {"commit": "c" * 40, "image_digest": "", "architektur": "amd64", "empfangen": {}, "exit_container": 0, "meldung": {"ok": True}}

        with mock.patch.object(skript, "_ein_lauf", ein_lauf):
            self.assertEqual(skript.messen(self.rechner(), io.BytesIO())["ergebnis"], "gruen")
        self.assertEqual(tiefe, ["lauf-1", "lauf-2"])
        dritter, zweiter = antworten
        self.assertEqual((dritter[0], dritter[1]["grund"]), (2, "lauf_aktiv"))
        self.assertEqual((zweiter[0], zweiter[1]["ergebnis"]), (0, "gruen"))

    def _koordination_halten(self):
        """S-798: hält die Koordinationssperre wie ein hängender Lauf (eigene Öffnung, flock gilt je Öffnung)."""
        griff = skript._ordner_oeffnen(self.home / skript.ORDNER)
        skript.fcntl.flock(griff, skript.fcntl.LOCK_EX | skript.fcntl.LOCK_NB)
        return griff

    def test_koordination_wartet_hoechstens_die_zeitgrenze_und_weist_ab(self):
        self.assertGreater(skript.KOORDINATION_ZEITGRENZE_S, 0)
        griff = self._koordination_halten()
        try:
            with mock.patch.object(skript, "KOORDINATION_ZEITGRENZE_S", 0.3), mock.patch.object(skript, "KOORDINATION_TAKT_S", 0.05):
                beginn = skript.time.monotonic()
                with self.assertRaisesRegex(RuntimeError, "^koordination_zeitgrenze$"):
                    skript.lauf_mit_aufraeumen(self.rechner(), lambda _p: self.fail("ohne Sperre keine Arbeit"))
                dauer = skript.time.monotonic() - beginn
        finally:
            os.close(griff)
        self.assertGreaterEqual(dauer, 0.3)
        self.assertLess(dauer, 5)
        self.assertEqual(os.listdir(self.home / skript.ORDNER), [skript.SKRIPT])  # kein Platz belegt

    def test_koordination_frei_vor_der_zeitgrenze_lauf_geht_weiter(self):
        griff = self._koordination_halten()
        loesen = threading.Timer(0.2, os.close, (griff,))
        loesen.start()
        try:
            with mock.patch.object(skript, "KOORDINATION_ZEITGRENZE_S", 5), mock.patch.object(skript, "KOORDINATION_TAKT_S", 0.05):
                ergebnis, danach = skript.lauf_mit_aufraeumen(self.rechner(), lambda platz: platz.pfad.name)
        finally:
            loesen.join()
        self.assertEqual((ergebnis, danach["ergebnis"]), ("lauf-1", "gruen"))

    def test_messen_bei_haengender_koordination_abgewiesen_mit_eigenem_code(self):
        griff = self._koordination_halten()
        try:
            with mock.patch.object(skript, "KOORDINATION_ZEITGRENZE_S", 0.2), mock.patch.object(skript, "KOORDINATION_TAKT_S", 0.05), \
                    mock.patch.object(skript, "_ein_lauf", lambda *_a: self.fail("ohne Sperre kein Lauf")):
                aus = io.StringIO()
                wert = skript.main(["messen"], self.rechner(), aus, ein=io.BytesIO())
        finally:
            os.close(griff)
        self.assertEqual((wert, json.loads(aus.getvalue())["grund"]), (2, "koordination_zeitgrenze"))

    def test_laeufe_im_modell_nie_ueber_den_plaetzen_des_skripts(self):
        modell = pruefskript.modell_abschnitte.laden(PLATTFORMEN.parent / "model")
        self.assertEqual([messlauf.laeufe_je_rechner(e) for e in modell["messrechner"]], [2, 2])
        self.assertTrue(all(messlauf.laeufe_je_rechner(e) <= skript.PLAETZE for e in modell["messrechner"]))


class Pruefskript(Beschraenkt):
    """Der Server ist nachgestellt: `ssh` ruft das Messskript wie hinter command= auf. Keine echte SSH-Verbindung."""

    def setUp(self):
        super().setUp()
        self.aufrufe, self.frei = [], False
        self.schluessel.write_text(self.zeile + "\n", encoding="utf-8")  # S-1770: erlaubt ist nur der eigene Schlüssel mit festem Befehl
        self.datei = str(self.wurzel / "schluessel-1")
        Path(self.datei + ".pub").write_text(PUB + " erfunden\n", encoding="utf-8")
        self.modell = {"messrechner": [{**MODELL["messrechner"][0], "schluesseldatei": self.datei}]}
        self.sha = hashlib.sha256((PLATTFORMEN / "messrechner" / "messrechner.py").read_bytes()).hexdigest()

    def ssh(self, argv, **_):
        self.aufrufe.append(argv)
        self.known_hosts = Path(next(a for a in argv if a.startswith("UserKnownHostsFile=")).split("=", 1)[1]).read_text(encoding="utf-8")
        if "-R" in argv and not self.frei:
            return subprocess.CompletedProcess(argv, 255, "", "Error: remote port forwarding failed for listen port 0")
        wunsch = "" if argv[-1] == "mess@haus.local" else argv[-1]
        if self.frei and wunsch == "id":
            return subprocess.CompletedProcess(argv, 0, "uid=1000\n", "")
        if "-tt" in argv:  # no-pty: ssh bricht selbst ab, der Befehl läuft nicht an
            return subprocess.CompletedProcess(argv, 255, "", "PTY allocation request failed on channel 0\r\n")
        aus = io.StringIO()
        wert = skript.main(["ssh"], self.rechner(umgebung={"SSH_ORIGINAL_COMMAND": wunsch}), aus)
        meldung = {**json.loads(aus.getvalue()), "skript_sha256": self.sha}
        return subprocess.CompletedProcess(argv, wert, json.dumps(meldung), "")

    def lauf(self, modell=None, adresse="mess@haus.local", datei=None):
        aus = io.StringIO()
        wert = pruefskript.main(["pruefen", "WEGWERF-1", adresse, datei or self.datei], modell or self.modell, aus, self.ssh)
        return wert, json.loads(aus.getvalue())

    def test_gruen_mit_kennung_und_festem_host_schluessel(self):
        wert, meldung = self.lauf()
        self.assertEqual((wert, meldung["ergebnis"], [p["id"] for p in meldung["proben"] if not p["ok"]]), (0, "gruen", []))
        self.assertEqual((meldung["rechner"], meldung["host_fingerprint"]), ("WEGWERF-1", MODELL["messrechner"][0]["host_fingerprint"]))
        self.assertEqual(self.known_hosts, f"coase-wegwerf-1 {HOSTKEY}\n")
        for argv in self.aufrufe:
            for teil in ("StrictHostKeyChecking=yes", "IdentityAgent=none", "GlobalKnownHostsFile=/dev/null", "/dev/null"):
                self.assertIn(teil, argv)

    def test_freier_befehl_der_durchgeht_ist_rot(self):
        self.frei = True
        wert, meldung = self.lauf()
        self.assertEqual((wert, [p["id"] for p in meldung["proben"] if not p["ok"]]),
                         (1, ["freier_befehl_abgewiesen", "pty_verweigert", "port_weiterleitung_verweigert"]))

    def test_pty_verweigert_nur_bei_abbruch_ohne_ausgabe_des_skripts(self):
        text = "PTY allocation request failed on channel 0\r\n"
        antwort = json.dumps({"rechner": "WEGWERF-1", "grund": "unterbefehl_unbekannt"})
        server = self.ssh
        for wert, aus, fehler, ok in ((255, "", text, True), (255, antwort, text, False), (2, antwort, text, False), (255, "\r\n", text, False),
                                      (0, "", text, False), (255, "", "Connection closed", False)):
            with self.subTest(wert=wert, aus=aus, fehler=fehler):
                self.ssh = lambda argv, **kw: subprocess.CompletedProcess(argv, wert, aus, fehler) if "-tt" in argv else server(argv, **kw)
                code, meldung = self.lauf()
                self.assertEqual((code, [p["id"] for p in meldung["proben"] if not p["ok"]]), (0, []) if ok else (1, ["pty_verweigert"]))

    def test_die_anderen_abweisungen_verlangen_die_antwort_des_skripts(self):
        server = self.ssh

        def ohne_antwort(argv, **kw):
            if "-R" in argv or "-tt" in argv or argv[-1] == "einrichtung_pruefen":
                return server(argv, **kw)
            return subprocess.CompletedProcess(argv, 255, "", "PTY allocation request failed on channel 0")

        self.ssh = ohne_antwort
        wert, meldung = self.lauf()
        self.assertEqual((wert, [p["id"] for p in meldung["proben"] if not p["ok"]]),
                         (1, ["freier_befehl_abgewiesen", "angehaengter_befehl_abgewiesen", "anmeldung_ohne_befehl_abgewiesen"]))

    def test_ohne_festgelegten_host_schluessel_keine_verbindung(self):
        eintrag = MODELL["messrechner"][0]
        for modell, grund in (({"messrechner": ""}, "rechner_nicht_im_modell"),
                              ({"messrechner": [{**eintrag, "host_schluessel": ""}]}, "host_schluessel_fehlt"),
                              ({"messrechner": [{**eintrag, "host_fingerprint": "SHA256:anders"}]}, "host_fingerprint_abweichend")):
            with self.subTest(grund=grund):
                self.assertEqual(self.lauf(modell), (2, {"ergebnis": "abgewiesen", "grund": grund}))
        self.assertEqual(self.lauf(adresse="-oProxyCommand=id@x")[1]["grund"], "adresse_ungueltig")
        self.assertEqual(self.aufrufe, [])

    def test_abweichender_host_schluessel_am_server_wird_abgewiesen(self):
        def fremder_server(argv, **_):
            self.aufrufe.append(argv)
            return subprocess.CompletedProcess(argv, 255, "", "WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED!\r\nHost key verification failed.\r\n")

        self.ssh = fremder_server
        self.assertEqual(self.lauf(), (2, {"ergebnis": "abgewiesen", "grund": "host_schluessel_abweichend"}))
        self.assertEqual(len(self.aufrufe), 1)

    # S-1770 (F-359): eigener Schlüssel, nichts bleibt, kein Weg zu Main, Prüfliste Zeilen 1 bis 7. Alle Werte sind erfunden.

    def rote(self, modell=None):
        wert, meldung = self.lauf(modell)
        rote = [p["id"] for p in meldung["proben"] if not p["ok"]]
        self.assertEqual((wert, meldung["ergebnis"]), (1, "rot") if rote else (0, "gruen"))
        return rote, meldung

    def ablegen(self, name, inhalt="erfunden\n"):
        datei = self.home / name
        datei.parent.mkdir(parents=True, exist_ok=True)
        datei.write_text(inhalt, encoding="utf-8")
        return datei

    def zeile_rot(self, nummer, art, stelle, geheim=None):
        rote, meldung = self.rote()
        self.assertIn("pruefliste_ohne_funde", rote)
        punkt = meldung["pruefliste"][nummer - 1]
        self.assertEqual((punkt["zeile"], punkt["ok"]), (nummer, False))
        self.assertIn({"art": art, "fundstelle": str(stelle)}, punkt["funde"])
        self.assertTrue(all(set(f) == {"art", "fundstelle"} for p in meldung["pruefliste"] for f in p["funde"]))
        if geheim:
            self.assertNotIn(geheim, json.dumps(meldung))

    def test_s1770_modell_nennt_je_messrechner_eine_eigene_schluesseldatei(self):
        modell = pruefskript.modell_abschnitte.laden(PLATTFORMEN.parent / "model")
        dateien = [e["schluesseldatei"] for e in modell["messrechner"]]
        self.assertEqual(len(set(dateien)), len(dateien))

    def test_s1770_gemeinsamer_oder_unbelegter_schluessel_ist_rot(self):
        eigener = self.modell["messrechner"][0]
        zweite = str(self.wurzel / "schluessel-2")
        zweiter = {**eigener, "kennung": "WEGWERF-2", "schluesseldatei": zweite}
        anderes = "ssh-ed25519 " + base64.b64encode(b"schluessel-zwei").decode()
        Path(zweite + ".pub").write_text(anderes + "\n", encoding="utf-8")
        self.assertEqual(self.rote({"messrechner": [eigener, zweiter]})[0], [])
        gleiche_datei = {**zweiter, "schluesseldatei": self.datei}
        self.assertEqual(self.rote({"messrechner": [eigener, gleiche_datei]})[0], ["eigener_schluessel"])
        Path(zweite + ".pub").write_text(PUB + "\n", encoding="utf-8")  # zwei Dateien, ein Schlüssel
        self.assertEqual(self.rote({"messrechner": [eigener, zweiter]})[0], ["eigener_schluessel"])
        os.unlink(zweite + ".pub")
        self.assertEqual(self.rote({"messrechner": [eigener, zweiter]})[0], ["eigener_schluessel"])
        Path(self.datei + ".pub").write_text(anderes + "\n", encoding="utf-8")  # am Rechner steht ein anderer
        self.assertEqual(self.rote()[0], ["eigener_schluessel"])

    def test_s1770_was_nach_einem_lauf_bleibt_ist_rot(self):
        datei = self.ablegen("uebrig.txt")
        rote, meldung = self.rote()
        self.assertEqual(rote, ["pruefliste_ohne_funde"])
        self.assertEqual(meldung["nicht_erlaubt"], [str(datei)])
        datei.unlink()
        self.docker.container.append(CONTAINERNAME)
        self.assertIn("keine_laufreste", self.rote()[0])

    def test_s1770_reste_in_erlaubten_ordnern_sind_rot(self):
        for name in (".cache/motd.legal-displayed", ".landscape/sysinfo.log", ".bashrc"):
            self.ablegen(name)
        self.assertEqual(self.rote()[0], [])
        for name in (".cache/uebrig.txt", ".docker/uebrig.txt", ".landscape/uebrig.txt"):
            with self.subTest(name=name):
                datei = self.ablegen(name)
                rote, meldung = self.rote()
                self.assertEqual((rote, meldung["nicht_erlaubt"]), (["pruefliste_ohne_funde"], [str(datei)]))
                datei.unlink()
        verweis = self.home / ".cache" / "verweis"
        os.symlink(self.wurzel / "osrelease", verweis)
        self.assertEqual(self.rote()[1]["nicht_erlaubt"], [str(verweis)])
        verweis.unlink()
        ordner = self.home / ".hushlogin"  # ein erlaubter Dateiname als Ordner versteckt nichts
        ordner.mkdir()
        self.assertEqual(self.rote()[1]["nicht_erlaubt"], [str(ordner)])

    def test_s1770_eine_zu_grosse_datei_ist_nicht_feststellbar(self):
        datei = self.ablegen(".bash_history", "x" * skript.INHALT_MAX + "\n-----BEGIN " + "OPENSSH PRIVATE KEY-----\n")
        self.zeile_rot(1, "nicht_feststellbar", datei)

    def test_s1770_verbinden_unterscheidet_drei_ergebnisse(self):
        for fehler, erwartet in ((None, "erreicht"), (ConnectionRefusedError(), "erreicht"), (ConnectionResetError(), "erreicht"),
                                 (socket.timeout(), "nicht_erreicht"), (OSError(errno.EHOSTUNREACH, "x"), "nicht_erreicht"),
                                 (OSError(errno.ENETUNREACH, "x"), "nicht_erreicht"), (OSError(errno.EMFILE, "x"), "unklar"),
                                 (PermissionError(errno.EPERM, "x"), "unklar")):
            with self.subTest(fehler=repr(fehler)), mock.patch.object(skript.socket, "create_connection", side_effect=fehler):
                self.assertEqual(skript.verbinden("192.0.2.10", 22), erwartet)

    def test_s1770_abgelehnte_oder_unklare_verbindung_ist_rot(self):
        self.verbinden = skript.verbinden  # die echte Abbildung, nur der Socket ist nachgestellt
        for fehler, art in ((ConnectionRefusedError(), "netzweg_zu_main"), (OSError(errno.EMFILE, "x"), "nicht_feststellbar")):
            with self.subTest(art=art), mock.patch.object(skript.socket, "create_connection", side_effect=fehler):
                rote, meldung = self.rote()
                self.assertEqual(rote, ["pruefliste_ohne_funde", "main_nicht_erreichbar"])
                self.assertEqual({f["art"] for f in meldung["pruefliste"][3]["funde"]}, {art})
                self.assertNotIn("192.0.2.10", json.dumps(meldung))

    def test_s1770_main_erreichbar_ist_rot(self):
        self.offene_ports = (22,)
        rote, meldung = self.rote()
        self.assertEqual(rote, ["pruefliste_ohne_funde", "main_nicht_erreichbar"])
        self.assertEqual(meldung["pruefliste"][3]["funde"], [{"art": "netzweg_zu_main", "fundstelle": "Port 22"}])
        self.assertNotIn("192.0.2.10", json.dumps(meldung))

    def test_s1770_ohne_adresse_von_main_oder_bei_weiterleitung_rot(self):
        for verbindung in ("", "kein wert", "127.0.0.1 50000 127.0.0.1 22"):
            with self.subTest(verbindung=verbindung):
                self.assertFalse(skript.main_zugang(self.rechner(umgebung={"SSH_CONNECTION": verbindung}))["ok"])
        self.assertTrue(skript.main_zugang(self.rechner())["ok"])
        (self.wurzel / "route").write_text("Iface\tDestination\tGateway\neth0\t00000000\t0A0200C0\n", encoding="utf-8")
        self.assertFalse(skript.main_zugang(self.rechner())["ok"])  # 192.0.2.10 ist hier das Standard-Gateway

    def test_s1770_zeile_1_private_schluessel_und_anmeldedateien(self):
        geheim = "erfundener-inhalt-zeile-1"
        datei = self.ablegen(".cache/notiz.txt", "-----BEGIN " + f"OPENSSH PRIVATE KEY-----\n{geheim}\n")
        self.zeile_rot(1, "privater_schluessel", datei, geheim)

    def test_s1770_zeile_2_zugangskonfiguration(self):
        geheim = "erfundener-inhalt-zeile-2"
        self.ablegen(".aws/config", geheim + "\n")
        self.zeile_rot(2, "zugangskonfiguration", self.home / ".aws", geheim)

    def test_s1770_zeile_3_werte_in_dateien_und_umgebung(self):
        geheim = "erfunden-zeile-3"
        datei = self.ablegen(".profile", "export API_" + f"KEY={geheim}\n")
        self.zeile_rot(3, "geheimer_wert", datei, geheim)
        zeilen, _ = skript.pruefliste(self.rechner(umgebung={"GITHUB_TOKEN": geheim}))
        self.assertIn({"art": "umgebungsvariable", "fundstelle": "GITHUB_TOKEN"}, zeilen[2]["funde"])
        self.assertNotIn(geheim, json.dumps(zeilen))

    def test_s1770_zeile_4_zugang_zu_main(self):
        geheim = "erfundener-inhalt-zeile-4"
        datei = self.ablegen(".ssh/config", geheim + "\n")
        self.zeile_rot(4, "ssh_konfiguration", datei, geheim)

    def test_s1770_zeile_5_datenbank_und_sicherung(self):
        geheim = "erfundener-inhalt-zeile-5"
        datei = self.ablegen(".cache/stand.db", geheim + "\n")
        self.zeile_rot(5, "datenbank", datei, geheim)

    def test_s1770_zeile_6_postfach_und_nachrichten(self):
        geheim = "erfundener-inhalt-zeile-6"
        datei = self.ablegen(".cache/eins.eml", geheim + "\n")
        self.zeile_rot(6, "nachricht_ticket_oder_bericht", datei, geheim)

    def test_s1770_zeile_7_konfiguration_und_kontaktdaten(self):
        adresse = "erfunden@" + "example.org"
        datei = self.ablegen(".cache/konfiguration.json", adresse + "\n")
        self.zeile_rot(7, "konfiguration", datei, adresse)
        self.zeile_rot(7, "kontaktadresse", datei, adresse)

    def test_s1770_ein_wert_im_dateinamen_wird_nicht_gemeldet(self):
        token = "ghp_" + "a" * 24
        self.ablegen(f".cache/{token}.eml")
        rote, meldung = self.rote()
        self.assertIn("pruefliste_ohne_funde", rote)
        self.assertNotIn(token, json.dumps(meldung))


class AktiveLaeufe(Pruefskript):
    """S-800 (F-216): Der SSH-Nachweis vor einer Pacht zählt, was einem laufenden Lauf gehört (Platz mit flock bei gültigem Bestand, darin Quellstand und
    Git-Objekte, der im Platz vermerkte Container), nicht als Laufrest; alles andere bleibt rot wie ohne Lauf. Nachgestellt wie in `Pruefskript`."""
    A, B = "coase-mess-" + "a" * 16, "coase-mess-" + "b" * 16

    def laufstand(self, platz, name):
        """Was ein Lauf während der Messung hält: Quellstand mit Git-Objekt, Image und Archiv im Platz, sein Container vermerkt und gestartet."""
        (platz.pfad / "quelle" / ".git" / "objects").mkdir(parents=True)
        (platz.pfad / "quelle" / "modul.py").write_text("x = 1\n", encoding="utf-8")
        (platz.pfad / "image.tar").write_bytes(b"i")
        (platz.pfad / "archiv.tar").write_bytes(b"a")
        skript._container_vermerken(platz, name)
        self.docker.container.append(name)

    def nachweis(self):
        """(Rückgabewert, Probe keine_laufreste ok, Ergebnis des Nachweises)."""
        wert, meldung = self.lauf()
        probe = {p["id"]: p["ok"] for p in meldung["proben"]}
        return wert, probe["keine_laufreste"], meldung["ergebnis"]

    def test_s800_k1_aktiver_lauf_ist_kein_laufrest_nachweis_gruen(self):
        gesehen = []

        def arbeit(platz):
            self.laufstand(platz, self.A)
            stand = skript.einrichtung_pruefen(self.rechner())
            gesehen.append((stand["aktive_laeufe"], stand["ohne_laufreste"], self.nachweis()))

        _, danach = skript.lauf_mit_aufraeumen(self.rechner(), arbeit)
        self.assertEqual(gesehen, [({"lauf-1": self.A}, True, (0, True, "gruen"))])
        self.assertEqual(danach["ergebnis"], "gruen")
        self.assertEqual(self.docker.container, [])

    def test_s800_k1_zwei_aktive_laeufe_nachweis_gruen(self):
        gesehen = []

        def zweiter(platz):
            self.laufstand(platz, self.B)
            gesehen.append((skript.einrichtung_pruefen(self.rechner())["aktive_laeufe"], self.nachweis()))

        def erster(platz):
            self.laufstand(platz, self.A)
            skript.lauf_mit_aufraeumen(self.rechner(), zweiter)

        skript.lauf_mit_aufraeumen(self.rechner(), erster)
        self.assertEqual(gesehen, [({"lauf-1": self.A, "lauf-2": self.B}, (0, True, "gruen"))])

    def test_s800_k1_ohne_lauf_und_ohne_reste_bleibt_gruen(self):
        self.assertEqual(self.nachweis(), (0, True, "gruen"))
        self.assertEqual(skript.einrichtung_pruefen(self.rechner())["aktive_laeufe"], {})

    def test_s800_k2_verwaister_container_ohne_lauf_ist_rot(self):
        self.docker.container = [self.A]
        self.assertEqual(self.nachweis(), (1, False, "rot"))

    def test_s800_k2_quellstand_ohne_aktiven_lauf_ist_rot(self):
        """Wie nach SIGKILL: Platz, Bestand und vermerkter Container liegen da, aber kein Lauf hält den Platz."""
        r = self.rechner()
        skript._bestand_merken(r)
        platz = skript.Platz(self.home / skript.ORDNER / "lauf-1", None)
        platz.pfad.mkdir()
        self.laufstand(platz, self.A)
        stand = skript.einrichtung_pruefen(r)
        self.assertEqual((stand["aktive_laeufe"], stand["ohne_laufreste"]), ({}, False))
        self.assertIn(str(platz.pfad), stand["laufreste"]["quellstand"])
        self.assertIn(self.A, stand["laufreste"]["container"])
        self.assertEqual(self.nachweis(), (1, False, "rot"))

    def test_s800_k2_fremder_rest_neben_aktivem_lauf_ist_rot(self):
        def fremder_container():
            self.docker.container.append(self.B)
            return lambda: self.docker.container.remove(self.B)

        def datei_im_arbeitsordner():
            (self.home / skript.ORDNER / "commit.bundle").write_bytes(b"x")
            return (self.home / skript.ORDNER / "commit.bundle").unlink

        def git_objekt_im_home():
            (self.home / "spiegel" / "objects").mkdir(parents=True)
            (self.home / "spiegel" / "HEAD").write_text("ref\n", encoding="utf-8")
            return lambda: skript.shutil.rmtree(self.home / "spiegel")

        def freier_platz_mit_quellstand():
            (self.home / skript.ORDNER / "lauf-2" / "quelle").mkdir(parents=True)
            return lambda: skript.shutil.rmtree(self.home / skript.ORDNER / "lauf-2")

        def volume():
            self.docker.volumes.append("messdaten")
            return self.docker.volumes.clear

        def arbeit(platz):
            self.laufstand(platz, self.A)
            self.assertEqual(self.nachweis(), (0, True, "gruen"))
            for legen in (fremder_container, datei_im_arbeitsordner, git_objekt_im_home, freier_platz_mit_quellstand, volume):
                with self.subTest(rest=legen.__name__):
                    entfernen = legen()
                    self.assertEqual(self.nachweis(), (1, False, "rot"))
                    entfernen()
            self.assertEqual(self.nachweis(), (0, True, "gruen"))

        skript.lauf_mit_aufraeumen(self.rechner(), arbeit)

    def test_s800_k2_ohne_gueltigen_bestand_ist_der_lauf_nicht_aktiv(self):
        bestand = self.home / skript.ORDNER / skript.BESTAND

        def arbeit(platz):
            self.laufstand(platz, self.A)
            gemerkt = bestand.read_bytes()
            for kaputt in (b"kein json", b"[]", b'{"container": []}', b'{"container": "x", "volumes": [], "git_objekte": [], "eintraege": []}'):
                with self.subTest(bestand=kaputt):
                    bestand.write_bytes(kaputt)
                    self.assertEqual(skript.einrichtung_pruefen(self.rechner())["aktive_laeufe"], {})
                    self.assertEqual(self.nachweis(), (1, False, "rot"))
            bestand.write_bytes(gemerkt)
            self.assertEqual(self.nachweis(), (0, True, "gruen"))

        skript.lauf_mit_aufraeumen(self.rechner(), arbeit)

    def test_s800_k2_nur_der_vermerkte_container_gehoert_zum_lauf(self):
        def arbeit(platz):
            self.laufstand(platz, self.A)
            for vermerk in ("fremder-container", self.B, ""):
                with self.subTest(vermerk=vermerk):
                    (platz.pfad / skript.CONTAINER_DATEI).write_text(vermerk, encoding="utf-8")
                    if vermerk == "fremder-container":
                        self.docker.container.append(vermerk)
                    self.assertEqual(self.nachweis(), (1, False, "rot"))  # der laufende Container A ist dann nicht zuzuordnen
                    if vermerk == "fremder-container":
                        self.docker.container.remove(vermerk)
            (platz.pfad / skript.CONTAINER_DATEI).write_text(self.A, encoding="utf-8")
            self.assertEqual(self.nachweis(), (0, True, "gruen"))

        skript.lauf_mit_aufraeumen(self.rechner(), arbeit)

    def test_s800_aufraeumen_bleibt_streng(self):
        """Die Ausnahme gilt nur für die Prüfung; das Aufräumen eines Laufs ohne andere zählt weiter alles."""
        def arbeit(platz):
            self.laufstand(platz, self.A)
            self.assertFalse(skript.ohne_laufreste(skript.laufreste(self.rechner())))

        skript.lauf_mit_aufraeumen(self.rechner(), arbeit)


class Zugangsdaten(Beschraenkt):
    """S-754: die feste Prüfliste. Nachgestellt: Home, andere Konten und /etc/gitconfig liegen im TMP."""

    def funde(self, umgebung=None):
        stand = skript.einrichtung_pruefen(self.rechner(umgebung=umgebung))
        rot = [p["id"] for p in stand["zugangsdaten"] if not p["ok"]]
        self.assertEqual(stand["ohne_zugangsdaten"], not rot)
        return rot

    def legen(self, pfad, inhalt="x\n"):
        pfad.parent.mkdir(parents=True, exist_ok=True)
        pfad.write_text(inhalt, encoding="utf-8")
        return pfad

    def test_nach_einem_lauf_meldet_die_pruefliste_nichts(self):
        def arbeit(platz):
            self.legen(platz.pfad / "quelle" / "laufzeit" / "firma.db")
            self.legen(self.home / "neu" / ".git-credentials")
            self.legen(self.wurzel / "tmp" / "klon" / "laufzeit" / "konfiguration.json")

        _, danach = skript.lauf_mit_aufraeumen(self.rechner(), arbeit)
        self.assertEqual((danach["ergebnis"], self.funde()), ("gruen", []))

    def test_jeder_punkt_der_pruefliste_macht_rot(self):
        schluessel = "-----BEGIN OPENSSH " + "PRIVATE KEY-----\nGEHEIM\n"  # geteilt: Die Sicherung scannt die eigenen Quellen
        for punkt, pfad, inhalt in (("private_schluessel", self.home / ".ssh" / "id_ed25519", "x\n"),
                                    ("private_schluessel", self.home / "ablage" / "mac", schluessel),
                                    ("private_schluessel", self.wurzel / "tmp" / "kopie", schluessel),
                                    ("zugangsdateien", self.home / ".git-credentials", "https://u:GEHEIM@x\n"),
                                    ("zugangsdateien", self.home / ".config" / "gh" / "hosts.yml", "x\n"),
                                    ("credential_helper", self.home / ".gitconfig", "[credential]\n\thelper = store\n"),
                                    ("credential_helper", self.wurzel / "gitconfig", '[credential "https://x"]\n\thelper = store\n'),
                                    ("docker_konto", self.home / ".docker" / "config.json", '{"auths": {"r": {}}}'),
                                    ("laufzeit_daten", self.home / "alt" / "laufzeit" / "kette.jsonl", "x\n"),
                                    ("laufzeit_daten", self.wurzel / "tmp" / "firma.db", "x\n"),
                                    ("andere_konten", self.wurzel / "konten" / "gruender" / ".netrc", "x\n"),
                                    ("andere_konten", self.wurzel / "root" / ".ssh" / "id_rsa", "x\n")):
            with self.subTest(punkt=punkt, pfad=pfad.name):
                self.legen(pfad, inhalt)
                self.assertEqual(self.funde(), [punkt])
                self.assertNotIn("GEHEIM", json.dumps(skript.einrichtung_pruefen(self.rechner())))
                pfad.unlink()
                for ordner in pfad.parents:  # auch ein leerer Ordner laufzeit/ wäre ein Fund
                    if ordner.name != "laufzeit":
                        break
                    ordner.rmdir()
                self.assertEqual(self.funde(), [])

    def test_agent_und_geheime_variablen_ohne_ihre_werte(self):
        umgebung = {"SSH_AUTH_SOCK": "/tmp/agent", "GH_TOKEN": "GEHEIM", "PATH": "/usr/bin"}
        self.assertEqual(self.funde(umgebung), ["ssh_agent", "geheime_variablen"])
        text = json.dumps(skript.einrichtung_pruefen(self.rechner(umgebung=umgebung)))
        self.assertIn("GH_TOKEN", text)
        self.assertNotIn("GEHEIM", text)

    @unittest.skipIf(os.getuid() == 0, "root liest jeden Ordner")
    def test_nicht_lesbares_fremdes_konto_wird_genannt(self):
        zu = self.wurzel / "konten" / "fremd"
        zu.mkdir(parents=True)
        os.chmod(zu, 0)
        self.addCleanup(os.chmod, zu, 0o700)
        self.assertEqual(skript.einrichtung_pruefen(self.rechner())["nicht_geprueft"], [str(zu)])

    @unittest.skipIf(os.getuid() == 0, "root liest jeden Ordner")
    def test_nicht_lesbarer_ordner_im_messkonto_ist_rot(self):
        (self.wurzel / "tmp" / "zu").mkdir()
        os.chmod(self.wurzel / "tmp" / "zu", 0)
        self.addCleanup(os.chmod, self.wurzel / "tmp" / "zu", 0o700)
        self.assertEqual(self.funde(), ["private_schluessel", "laufzeit_daten"])


class NetzsperreContainer(unittest.TestCase):
    """S-754: nur der Container-Teil. Für Windows-Host und WSL-Distribution baut das Produkt keine Netzsperre."""

    def test_der_messcontainer_hat_kein_netz(self):
        aufruf = skript.container_aufruf("sha256:" + "a" * 64, "/q", "/e", ["python3"], 60, CONTAINERNAME)
        self.assertEqual([aufruf[i + 1] for i, t in enumerate(aufruf) if t == "--network"], ["none"])
        self.assertFalse([t for t in aufruf if t.startswith(("--net=", "--network=", "--add-host", "--publish")) or t in ("--net", "-p", "-P")])


class U18LokalesImage(Beschraenkt):
    """U18 (k2, k3 am Rechner): `messen` mit `image_vorhanden` im Kopf. docker ist nachgestellt: `lokal` ist die Kennung, die `docker image inspect` für das
    Digest des Kopfs meldet (leer: kein Image); `lang` hält load und run fest, run schreibt die Meldung des Messausführers. Keine echte Laufzeit."""
    DIGEST = "sha256:" + "d" * 64

    def setUp(self):
        super().setUp()
        self.lokal, self.lang, self.kurz = self.DIGEST, [], []

    def lauf(self, argv):
        self.kurz.append(argv)
        if argv[0] == skript.POWERSHELL:
            return 0, skript.HOST_FREI
        if argv[1] == "version" or "{{.Architecture}}" in argv:
            return 0, "amd64\n"
        if argv[1:3] == ["image", "inspect"]:
            return (0, self.lokal + "\n") if self.lokal else (1, "")
        return 0, ""

    def langlauf(self, argv, zeitlimit_s):
        self.lang.append(argv)
        if argv[1] == "run":
            einhaengungen = dict(argv[i + 1].split(":")[1::-1] for i, teil in enumerate(argv) if teil == "-v")
            (Path(einhaengungen["/ergebnis"]) / "meldung.json").write_text(json.dumps({"exit": 0}), encoding="utf-8")
        return 0

    def archiv(self):
        puffer, daten = io.BytesIO(), b"x = 1\n"
        with tarfile.open(fileobj=puffer, mode="w", format=tarfile.PAX_FORMAT, pax_headers={"comment": "c" * 40}) as tar:
            info = tarfile.TarInfo("code.py")
            info.size = len(daten)
            tar.addfile(info, io.BytesIO(daten))
        return puffer.getvalue()

    def kopf(self, image=b"", **felder):
        return {"befehl": ["python3", "-m", "unittest"], "zeitlimit_s": 60, "image_digest": self.DIGEST, "image_bytes": len(image),
                "image_vorhanden": not image, "archiv_bytes": len(self.archiv()), **felder}

    def messen(self, kopf, image=b""):
        r = self.rechner()
        r.lauf, r.langlauf = self.lauf, self.langlauf
        aus = io.StringIO()
        wert = skript.main(["messen"], r, aus, ein=io.BytesIO(json.dumps(kopf).encode() + b"\n" + image + self.archiv()))
        return wert, json.loads(aus.getvalue())

    def test_u18_k2_lokales_image_mit_pin_ohne_image_in_der_sendung(self):
        wert, meldung = self.messen(self.kopf())
        self.assertEqual((wert, meldung["ergebnis"], meldung["image_digest"]), (0, "gruen", self.DIGEST))
        archiv = self.archiv()
        self.assertEqual(meldung["empfangen"], {"archiv_bytes": len(archiv), "archiv_sha256": hashlib.sha256(archiv).hexdigest()})
        self.assertEqual([a[1] for a in self.lang], ["run"])  # kein docker load
        self.assertIn(self.DIGEST, self.lang[0])
        self.assertIn(["docker", "image", "inspect", "--format", "{{.Id}}", self.DIGEST], self.kurz)  # selbst geprüft, nicht übernommen
        self.assertIn(["docker", "tag", self.DIGEST, skript.IMAGE], self.kurz)
        self.assertEqual(os.listdir(self.home / skript.ORDNER), [skript.SKRIPT])

    def test_u18_k2_negativ_anderes_oder_kein_lokales_image_ist_image_nicht_bereit(self):
        for lokal in ("sha256:" + "0" * 64, ""):
            with self.subTest(lokal=lokal):
                self.lokal, self.kurz = lokal, []
                wert, meldung = self.messen(self.kopf())
                self.assertEqual((wert, meldung["ergebnis"], meldung["grund"]), (2, "abgewiesen", "image_nicht_bereit"))
                self.assertEqual(self.lang, [])  # weder load noch run
                self.assertNotIn("tag", [a[1] for a in self.kurz])
                self.assertEqual(os.listdir(self.home / skript.ORDNER), [skript.SKRIPT])

    def test_u18_k2_negativ_kopf_mit_image_vorhanden(self):
        self.assertIn("image_vorhanden", skript.KOPF_FELDER)
        alt = {k: v for k, v in self.kopf(image=b"IMAGE").items() if k != "image_vorhanden"}  # der Kopf von vor U18
        for fall, kopf, image in (("vorhanden_mit_laenge", self.kopf(image_bytes=5), b"IMAGE"), ("nicht_vorhanden_ohne_laenge", self.kopf(image_vorhanden=False), b""),
                                  ("text", self.kopf(image_vorhanden="ja"), b""), ("zahl", self.kopf(image_vorhanden=1), b""),
                                  ("null", self.kopf(image_vorhanden=None), b""), ("ohne_feld", alt, b"IMAGE"),
                                  ("laenge_als_bool", self.kopf(image_bytes=False), b"")):
            with self.subTest(fall=fall):
                wert, meldung = self.messen(kopf, image)
                self.assertEqual((wert, meldung["grund"]), (2, "kopf_ungueltig"))
        self.assertEqual(self.lang, [])
        self.assertEqual(os.listdir(self.home / skript.ORDNER), [skript.SKRIPT])

    def test_u18_k3_ohne_image_vorhanden_laedt_wie_bisher(self):
        wert, meldung = self.messen(self.kopf(image=b"IMAGE"), b"IMAGE")
        self.assertEqual((wert, meldung["ergebnis"]), (0, "gruen"))
        self.assertEqual([a[1] for a in self.lang], ["load", "run"])
        self.assertEqual((meldung["empfangen"]["image_bytes"], meldung["empfangen"]["image_sha256"]), (5, hashlib.sha256(b"IMAGE").hexdigest()))
        self.lokal = ""
        self.assertEqual(self.messen(self.kopf(image=b"IMAGE"), b"IMAGE")[1]["grund"], "digest_abweichend")  # nach dem Laden wie bisher


RECHNER_1 = {"kennung": "rechner-beispiel-2", "betriebssystem": "windows11-wsl2", "architektur": "amd64",  # S-774: wählt den Pin
             "host_schluessel": "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFn5lJ5iTfD6DJZxZmH4jZa3tE7+TWr2b1+HLBjfJrxC",
             "host_fingerprint": "SHA256:0CP+8S8ZNNBqcXRJPVutXOJGHvJTSTgvap8YBvoKHOg",  # S-776
             "stichprobe_n": 5,  # S-748
             "parallel": 4,  # S-789; S-791: MR1 4 Plätze (Wort Gruender 09.12.)
             "laeufe": 2, "warten_s": 60,  # S-796; S-797: 2, der Messrechner hat je Lauf einen Platz
             "adresse": "konto-beispiel-2@192.0.2.2", "schluesseldatei": "~/.ssh/beispiel2_ed25519"}  # S-781: Werte aus AS-411


class VergabeRechner1(FirmaTest):
    """S-781: Mit adresse und schluesseldatei ist Rechner 1 vergabefähig; eine Pacht gibt es trotzdem nur mit gültigen Nachweisen. SSH ist nachgestellt."""

    def test_vergabe_nimmt_rechner_1_ohne_gueltige_nachweise_nicht(self):
        platforms = pruefskript.modell_abschnitte.laden(PLATTFORMEN.parent / "model")
        modell = {"platforms": platforms}
        self.assertEqual(messlauf.fern_rechner(modell)[0], RECHNER_1)
        modell = {"platforms": {**platforms, "messrechner": [RECHNER_1]}}  # S-755: nur Rechner 1 prüfen
        kern.konfiguration_setzen(messlauf_fernvergabe=True)  # S-782: ausgeliefert aus
        zeile = {"produkt": "probe", "story": "S-1", "commit_hash": "a" * 40, "pruefung": "p"}
        with kern.transaktion() as db:
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert, begonnen, rechner) "
                       "VALUES ('ML-901', 'probe', 'S-1', 1, 'O1', ?, 'p', 'laeuft', 'takt', ?, ?, 'firmen-mac')", ("a" * 40, kern.jetzt_iso(), kern.jetzt_iso()))
        for stderr, grund in (("Host key verification failed.\r\n", "host_schluessel_abweichend"),
                              ("Permission denied (publickey).\r\n", "ssh_nachweis_rot")):
            with self.subTest(grund=grund):
                aufrufe = []

                def ssh(argv, **_):
                    aufrufe.append(argv)
                    return subprocess.CompletedProcess(argv, 255, "", stderr)

                self.assertIsNone(messlauf.pacht_vergeben(modell, "ML-901", zeile, pruefen=lambda m, e: messlauf.nachweis_am_rechner(m, e, runner=ssh)))
                self.assertIn(RECHNER_1["adresse"], aufrufe[0])
                self.assertIn(os.path.expanduser(RECHNER_1["schluesseldatei"]), aufrufe[0])
                self.assertEqual(self.letzter(messlauf.PACHT_ABGEWIESEN)["daten"]["grund"], grund)
                with kern.transaktion() as db:
                    self.assertEqual(db.execute("SELECT rechner FROM messlaeufe WHERE id = 'ML-901'").fetchone()[0], "firmen-mac")


RECHNER_2 ={"kennung": "rechner-beispiel-3","betriebssystem": "windows11-wsl2", "architektur": "arm64",  # S-755: Werte aus AS-413
             "host_schluessel": "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIFoX9YiSKssBYKQumxjk/T/wzKtomP9ghjcV2hlLjaXh",
             "host_fingerprint": "SHA256:mHgzj0T5I8++T+C3Z4ZMyKAKDwr2FPANSU4yJx9MPeo",
             "stichprobe_n": 5,
             "parallel": 8,  # S-791: MR2 8 Plätze (Wort Gruender 09.12.)
             "laeufe": 2, "warten_s": 60,  # S-796; S-797: 2, der Messrechner hat je Lauf einen Platz
             "adresse": "konto-beispiel-2@192.0.2.3", "schluesseldatei": "~/.ssh/beispiel3_ed25519"}  # S-1770; Befund Architekt 9.12. 11:44


class VergabeRechner2(FirmaTest):
    """S-755: Rechner 2 ist mit adresse und schluesseldatei pachtfähig; eine Pacht gibt es trotzdem nur mit gültigem SSH-Nachweis und grüner Einrichtung.
    Ein abgebrochener Fernlauf endet als fehler messrechner_weg, die Anforderung läuft neu, der Rechner ist nicht gesperrt. SSH ist nachgestellt."""

    def setUp(self):
        super().setUp()
        self.platforms = pruefskript.modell_abschnitte.laden(PLATTFORMEN.parent / "model")
        self.modell = {"platforms": {**self.platforms, "messrechner": [RECHNER_2]}}  # nur Rechner 2 prüfen
        kern.konfiguration_setzen(messlauf_fernvergabe=True)  # S-782: ausgeliefert aus
        self.zeile = {"produkt": "probe", "story": "S-1", "commit_hash": "a" * 40, "pruefung": "p"}
        with kern.transaktion() as db:
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert, begonnen, rechner) "
                       "VALUES ('ML-901', 'probe', 'S-1', 1, 'O1', ?, 'p', 'laeuft', 'takt', ?, ?, 'firmen-mac')", ("a" * 40, kern.jetzt_iso(), kern.jetzt_iso()))

    def test_fern_rechner_liefert_rechner_2_als_pachtfaehig(self):
        self.assertEqual(pruefskript.eintrag(self.platforms, RECHNER_2["kennung"]), RECHNER_2)  # prüft auch Fingerprint gegen Host-Schlüssel
        self.assertEqual(messlauf.fern_rechner({"platforms": self.platforms}), [RECHNER_1, RECHNER_2])

    def test_abgebrochener_fernlauf_von_rechner_2_ist_messrechner_weg_und_laeuft_neu(self):
        self.assertEqual(messlauf.pacht_vergeben(self.modell, "ML-901", self.zeile, pruefen=lambda *_: None), RECHNER_2)
        messlauf.abgebrochene_schliessen()
        with kern.transaktion() as db:
            alt, neu = [dict(z) for z in db.execute("SELECT * FROM messlaeufe ORDER BY rowid")]
            self.assertFalse(messlauf.gesperrt(db, RECHNER_2["kennung"]))
        self.assertEqual((alt["zustand"], alt["grund"], alt["rechner"]), ("fehler", "messrechner_weg", RECHNER_2["kennung"]))
        self.assertEqual((neu["zustand"], neu["rechner"], neu["commit_hash"], neu["pruefung"], neu["angefordert"]),
                         ("angefordert", "firmen-mac", alt["commit_hash"], "p", alt["angefordert"]))

    def test_vergabe_nimmt_rechner_2_ohne_gueltige_nachweise_nicht(self):
        kennung = RECHNER_2["kennung"]
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        datei = str(Path(ordner.name) / "schluessel-2")
        Path(datei + ".pub").write_text(PUB + "\n", encoding="utf-8")
        eintrag, zeile = {**RECHNER_2, "schluesseldatei": datei}, self.zeile
        modell = {"platforms": {**self.platforms, "messrechner": [eintrag]}}
        skript_sha = hashlib.sha256((PLATTFORMEN / "messrechner" / skript.SKRIPT).read_bytes()).hexdigest()

        def am_rechner(name, einrichtung):
            def ssh(argv, **_):
                if "-tt" in argv:
                    return subprocess.CompletedProcess(argv, 255, "", pruefskript.PTY_VERWEIGERT)
                if "-R" in argv:
                    return subprocess.CompletedProcess(argv, 255, "", "remote port forwarding failed")
                if argv[-1] != "einrichtung_pruefen":
                    return subprocess.CompletedProcess(argv, 2, json.dumps({"rechner": name, "grund": "unterbefehl_unbekannt"}), "")
                stand = {"rechner": name, "skript_sha256": skript_sha, "ssh": [{"ok": True, "befund": "ok"}] * 3, "ohne_laufreste": True,
                         "ohne_zugangsdaten": True, "zugangsdaten": [{"id": "x", "ok": True, "befund": "keine"}], "ergebnis": einrichtung,
                         "schluessel_fingerprint": pruefskript.fingerprint(PUB), "nicht_erlaubt": [], "main": {"ok": True, "befund": "Main nicht erreichbar"},
                         "pruefliste": [{"zeile": z, "art": a, "ok": True, "funde": []} for z, a in skript.PRUEFLISTE]}
                return subprocess.CompletedProcess(argv, 0 if einrichtung == "gruen" else 1, json.dumps(stand), "")
            return ssh

        def abgelehnt(stderr):
            return lambda argv, **_: subprocess.CompletedProcess(argv, 255, "", stderr)

        def vergeben(runner):
            return messlauf.pacht_vergeben(modell, "ML-901", zeile, pruefen=lambda m, e: messlauf.nachweis_am_rechner(m, e, runner=runner))

        for fall, runner, grund in (("fremder Host-Schlüssel", abgelehnt("Host key verification failed.\r\n"), "host_schluessel_abweichend"),
                                    ("Anmeldung abgelehnt", abgelehnt("Permission denied (publickey).\r\n"), "ssh_nachweis_rot"),
                                    ("anderer Hostname", am_rechner("anderer-name", "gruen"), "ssh_nachweis_rot"),
                                    ("Einrichtung rot", am_rechner(kennung.upper(), "rot"), "einrichtung_rot")):
            with self.subTest(fall=fall):
                self.assertIsNone(vergeben(runner))
                daten = self.letzter(messlauf.PACHT_ABGEWIESEN)["daten"]
                self.assertEqual((daten["rechner"], daten["grund"]), (kennung, grund))
                with kern.transaktion() as db:
                    self.assertEqual(db.execute("SELECT rechner FROM messlaeufe WHERE id = 'ML-901'").fetchone()[0], "firmen-mac")
        # Gegenprobe: Mit beiden Nachweisen vergibt derselbe Aufbau die Pacht.
        self.assertEqual(vergeben(am_rechner(kennung.upper(), "gruen")), eintrag)


class ZweitePacht(FirmaTest):
    """S-800 k3 (F-216): Bei `laeufe` 2 bekommt ein zweiter, später angeforderter Lauf die Pacht auf demselben Messrechner, während der erste dort läuft; der
    frische Nachweis vor der Pacht läuft gegen den nachgestellten Rechner (wie `Pruefskript`), auf dem der erste Lauf seinen Platz hält. Ein dritter Lauf
    über `laeufe` bekommt keine Pacht."""

    def setUp(self):
        super().setUp()
        self.rechner = AktiveLaeufe("test_s800_k1_aktiver_lauf_ist_kein_laufrest_nachweis_gruen")
        self.rechner.setUp()
        self.addCleanup(self.rechner.doCleanups)
        platforms = pruefskript.modell_abschnitte.laden(PLATTFORMEN.parent / "model")
        self.eintrag = {**RECHNER_2, "kennung": "WEGWERF-1", "host_schluessel": HOSTKEY, "host_fingerprint": MODELL["messrechner"][0]["host_fingerprint"],
                        "adresse": "mess@haus.local", "laeufe": 2, "schluesseldatei": self.rechner.datei}
        self.modell = {"platforms": {**platforms, "messrechner": [self.eintrag]}}
        kern.konfiguration_setzen(messlauf_fernvergabe=True)
        with kern.transaktion() as db:
            for ml, rechner in (("ML-901", "WEGWERF-1"), ("ML-902", "firmen-mac"), ("ML-903", "firmen-mac")):
                db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert, begonnen, "
                           "rechner) VALUES (?, 'probe', 'S-1', 1, 'O1', ?, 'p', 'laeuft', 'takt', ?, ?, ?)", (ml, "a" * 40, kern.jetzt_iso(), kern.jetzt_iso(), rechner))

    def vergeben(self, kennung):
        zeile = {"produkt": "probe", "story": "S-1", "commit_hash": "a" * 40, "pruefung": "p"}
        return messlauf.pacht_vergeben(self.modell, kennung, zeile, pruefen=lambda m, e: messlauf.nachweis_am_rechner(m, e, runner=self.rechner.ssh))

    def rechner_von(self, kennung):
        with kern.transaktion() as db:
            return db.execute("SELECT rechner FROM messlaeufe WHERE id = ?", (kennung,)).fetchone()[0]

    def test_s800_k3_zweiter_lauf_verpachtet_dritter_nicht(self):
        gesehen = []

        def erster_lauf(platz):  # ML-901 misst auf dem Rechner
            self.rechner.laufstand(platz, self.rechner.A)
            gesehen.append(self.vergeben("ML-902"))
            vorher = len(self.rechner.aufrufe)
            gesehen.append(self.vergeben("ML-903"))
            gesehen.append(len(self.rechner.aufrufe) - vorher)

        skript.lauf_mit_aufraeumen(self.rechner.rechner(), erster_lauf)
        self.assertEqual(gesehen, [self.eintrag, None, 0])  # der dritte: kein Platz, kein Nachweis
        self.assertEqual((self.rechner_von("ML-902"), self.rechner_von("ML-903")), ("WEGWERF-1", "firmen-mac"))
        self.assertFalse([e for e in self.kette() if e["art"] == messlauf.PACHT_ABGEWIESEN])


class NachweisFristen(FirmaTest):
    """S-784 (F-215, M2): Gesamtfrist und Frist je Probe des Nachweises am Rechner; STOP und Pacht gelten zwischen den Proben und vor `docker save`."""

    def setUp(self):
        super().setUp()
        self.platforms = pruefskript.modell_abschnitte.laden(PLATTFORMEN.parent / "model")
        self.modell = {"platforms": self.platforms}
        self.zeit = [0.0]
        self.fristen = []

    def haengend(self, argv, **kw):
        """Jede Probe hängt bis zu ihrer Frist."""
        self.fristen.append(kw["timeout"])
        self.zeit[0] += kw["timeout"]
        raise subprocess.TimeoutExpired(argv, kw["timeout"])

    def nachweis(self, runner, **kw):
        return pruefskript.pruefen(self.platforms, RECHNER_1["kennung"], RECHNER_1["adresse"], "/nicht/gelesen", runner=runner, uhr=lambda: self.zeit[0], **kw)

    def test_haengende_probe_endet_nach_der_gesamtfrist(self):
        with self.assertRaisesRegex(pruefskript.Abgewiesen, "^nachweis_frist$"):
            self.nachweis(self.haengend)
        self.assertEqual(self.fristen, [pruefskript.PROBE_FRIST_S] * (pruefskript.GESAMTFRIST_S // pruefskript.PROBE_FRIST_S))
        self.assertEqual(self.zeit[0], pruefskript.GESAMTFRIST_S)
        self.assertLess(pruefskript.PROBE_FRIST_S, pruefskript.GESAMTFRIST_S)

    def test_probe_frist_nie_ueber_dem_rest_der_gesamtfrist(self):
        with self.assertRaisesRegex(pruefskript.Abgewiesen, "^nachweis_frist$"):
            self.nachweis(self.haengend, gesamtfrist_s=50, probe_frist_s=30)
        self.assertEqual(self.fristen, [30, 20])

    def test_nachweis_am_rechner_meldet_den_fristgrund_als_keine_pacht(self):
        self.assertEqual(messlauf.nachweis_am_rechner(self.modell, RECHNER_1, runner=self.haengend, gesamtfrist_s=60, probe_frist_s=30, uhr=lambda: self.zeit[0]),
                         "nachweis_frist")

    def test_stop_zwischen_den_proben_beendet_den_nachweis(self):
        aufrufe, stop = [], []

        def ssh(argv, **kw):
            aufrufe.append(argv)
            stop.append(True)  # STOP kommt nach der ersten Probe
            return subprocess.CompletedProcess(argv, 255, "", "")

        with self.assertRaisesRegex(pruefskript.Abgewiesen, "^stop$"):
            self.nachweis(ssh, abbruch=lambda: "stop" if stop else None)
        self.assertEqual(len(aufrufe), 1)
        self.assertEqual(messlauf.nachweis_am_rechner(self.modell, RECHNER_1, runner=ssh, abbruch=lambda: "stop"), "stop")
        self.assertEqual(len(aufrufe), 1)  # bei STOP vorab keine Verbindung

    def vergabe_aufbau(self):
        kern.konfiguration_setzen(messlauf_fernvergabe=True)
        begonnen = kern.jetzt_iso()
        with kern.transaktion() as db:
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert, begonnen, rechner) "
                       "VALUES ('ML-901', 'probe', 'S-1', 1, 'O1', ?, 'p', 'laeuft', 'takt', ?, ?, 'firmen-mac')", ("a" * 40, kern.jetzt_iso(), begonnen))
        return {"produkt": "probe", "story": "S-1", "commit_hash": "a" * 40, "pruefung": "p", "begonnen": begonnen}

    def rechner_der_zeile(self):
        with kern.transaktion() as db:
            return db.execute("SELECT rechner FROM messlaeufe WHERE id = 'ML-901'").fetchone()[0]

    def test_vergabe_gibt_dem_nachweis_stop_und_pacht_mit(self):
        zeile = self.vergabe_aufbau()
        gesehen = []

        def nachweis(m, e, abbruch=None, **_):
            gesehen.append((abbruch(), self.rechner_der_zeile()))
            return gesehen[-1][0]  # wie der echte Nachweis: der Abbruchgrund ist der Grund

        with mock.patch.object(messlauf, "nachweis_am_rechner", nachweis):
            self.assertEqual(messlauf.pacht_vergeben(self.modell, "ML-901", zeile)["kennung"], RECHNER_1["kennung"])
        self.assertEqual(gesehen, [(None, RECHNER_1["kennung"])])  # Pacht gültig, kein STOP
        with mock.patch.object(messlauf, "nachweis_am_rechner", nachweis), mock.patch.object(kern, "stop_aktiv", return_value=True):
            gesehen.clear()
            with kern.transaktion() as db:  # die erste Vergabe hält die Pacht noch: für die zweite zurück auf den Mac
                db.execute("UPDATE messlaeufe SET rechner = 'firmen-mac' WHERE id = 'ML-901'")
            with self.assertRaises(kern.Verweigert) as fehler:
                messlauf.pacht_vergeben(self.modell, "ML-901", zeile)
        self.assertEqual(fehler.exception.grund, "stop")
        self.assertEqual(self.rechner_der_zeile(), "firmen-mac")  # der Rechner ist wieder frei

    def test_entzogene_pacht_beendet_den_nachweis(self):
        zeile = self.vergabe_aufbau()

        def nachweis(m, e, abbruch=None, **_):
            with kern.transaktion() as db:  # eine andere Zeile hat die Zeile abgelöst
                db.execute("UPDATE messlaeufe SET zustand = 'fehler' WHERE id = 'ML-901'")
            return abbruch()

        with mock.patch.object(messlauf, "nachweis_am_rechner", nachweis):
            self.assertIsNone(messlauf.pacht_vergeben(self.modell, "ML-901", zeile))
        self.assertEqual(self.letzter(messlauf.PACHT_ABGEWIESEN)["daten"]["grund"], messlauf.ABGELOEST)

    def test_stop_vor_docker_save_sendet_nichts(self):
        aufrufe = []

        def runner(argv, **_):
            aufrufe.append(argv)
            return subprocess.CompletedProcess(argv, 0, "", "")

        def archivieren(ziel):
            with tarfile.open(ziel, "w", format=tarfile.PAX_FORMAT, pax_headers={"comment": "c" * 40}) as tar:
                tar.addfile(tarfile.TarInfo("datei"))  # ein leeres Archiv trägt keinen lesbaren Kopf

        daten = []
        res = fern_lauf.messen(self.platforms, RECHNER_1["kennung"], RECHNER_1["adresse"], "/nicht/gelesen", "c" * 40, ["true"], 60, archivieren, daten.append,
                               runner=runner, abbruch=lambda: "stop")
        self.assertEqual((res["ergebnis"], res["grund"]), ("fehler", "stop"))
        self.assertEqual((aufrufe, daten), ([], []))  # weder docker save noch eine Übertragung


class Schalter(unittest.TestCase):
    def test_ausgeliefert_traegt_der_schalter_messrechner_rechner_1_und_2(self):
        modell = pruefskript.modell_abschnitte.laden(PLATTFORMEN.parent / "model")  # S-780
        self.assertEqual(modell["messrechner"], [RECHNER_1, RECHNER_2])

    def test_eintrag_aus_dem_modell_traegt_den_passenden_fingerprint(self):
        modell = pruefskript.modell_abschnitte.laden(PLATTFORMEN.parent / "model")  # S-780
        self.assertEqual(pruefskript.eintrag(modell, "rechner-beispiel-2"), RECHNER_1)
        falsch = {"messrechner": [{**modell["messrechner"][0], "host_fingerprint": pruefskript.fingerprint(HOSTKEY)}]}
        with self.assertRaisesRegex(pruefskript.Abgewiesen, "^host_fingerprint_abweichend$"):
            pruefskript.eintrag(falsch, "rechner-beispiel-2")

    def test_image_und_containername_wie_auf_dem_firmen_mac(self):
        modell = pruefskript.modell_abschnitte.laden(PLATTFORMEN.parent / "model")  # S-780
        self.assertEqual(skript.IMAGE, modell["messimage"]["name"])
        quelle = (PLATTFORMEN / "container_lauf.py").read_text(encoding="utf-8")
        self.assertIn(f'NAME = re.compile(r"{skript.CONTAINER.pattern}")', quelle)


if __name__ == "__main__":
    unittest.main()
