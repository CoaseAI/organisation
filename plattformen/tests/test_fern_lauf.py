"""S-754 (F-215): Übertragung und Fernlauf. Auf den entfernten Rechner gehen nur Kopfzeile, Image und Archiv des Commits.

Der Rechner ist nachgestellt: Das nachgestellte ssh reicht die gesendeten Bytes an das echte Skript des Rechners (`messrechner.main`) mit eigenem Home;
docker und PowerShell antworten aus dem Speicher. Das Repo und `git archive` sind echt. An echter Hardware prüft dieser Test nichts."""
import ast
import base64
import fcntl
import hashlib
import inspect
import io
import json
import os
import re
import signal
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from hilfe import FirmaTest  # setzt sys.path auf plattformen/; muss vor fern_lauf stehen

import container_lauf
import fern_lauf
import kern
import messlauf
import modell_abschnitte
import nachweis
import plattformschalter
import prueflauf
import pruefumgebung

skript = fern_lauf.pruefskript().messrechner
KENNUNG = "WEGWERF-1"
DIGEST = "sha256:" + "d" * 64
HOSTKEY = "ssh-ed25519 " + base64.b64encode(b"host-schluessel").decode()
ARM = "sha256:" + "a" * 64  # der Pin des Firmen-Macs; der nachgestellte Rechner ist amd64 wie Rechner 1 (S-774)
MODELL = {"messimage": {"digests": {"arm64": ARM, "amd64": DIGEST}},
          "messrechner": [{"kennung": KENNUNG, "architektur": "amd64","host_schluessel": HOSTKEY, "host_fingerprint": fern_lauf.pruefskript().fingerprint(HOSTKEY)}]}
IMAGE_BYTES = b"IMAGE-DES-MESSLAUFS" * 100
BEFEHL = ["python3", "-m", "unittest"]
GEHEIM = ("GEHEIM-LAUFZEIT", "GEHEIM-SCHLUESSEL", "GEHEIM-UNCOMMITTET", "GEHEIM-ALTSTAND", "GEHEIM-FREMDER-ZWEIG", "GEHEIM-UMGEBUNG")


def git(repo, *args):
    umgebung = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True, text=True,
                          env=umgebung).stdout.strip()


class Fern(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.wurzel = Path(os.path.realpath(temp.name))
        self.repo = self.wurzel / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "alt.txt").write_text("GEHEIM-ALTSTAND\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "alt")
        git(self.repo, "checkout", "-q", "-b", "fremd")
        (self.repo / "fremd.txt").write_text("GEHEIM-FREMDER-ZWEIG\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "fremd")
        git(self.repo, "checkout", "-q", "main")
        (self.repo / "alt.txt").unlink()
        (self.repo / "code.py").write_text("print('commit')\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "neu")
        self.commit = git(self.repo, "rev-parse", "HEAD")
        for pfad, inhalt in (("repo/laufzeit/firma.db", GEHEIM[0]), ("repo/uncommittet.txt", GEHEIM[2]), ("id_ed25519", GEHEIM[1])):
            (self.wurzel / pfad).parent.mkdir(parents=True, exist_ok=True)
            (self.wurzel / pfad).write_text(inhalt, encoding="utf-8")
        self.home = self.wurzel / "rechner"
        (self.home / skript.ORDNER).mkdir(parents=True)
        (self.home / skript.ORDNER / skript.SKRIPT).write_text("# Skript\n", encoding="utf-8")
        (self.wurzel / "tmp").mkdir()
        self.protokoll, self.ssh, self.docker, self.gesehen = [], [], [], {}
        self.meldung = {"ausfuehrer_sha256": container_lauf.ausfuehrer_sha256(), "netz": False, "schreibbar_ausserhalb": False, "uebersprungen": 0,
                        "exit": 0, "ausgabe_ende": "Ran 1 test",
                        "isolation": {"probe_sha256": container_lauf.isolationsprobe_sha256(), "ergebnis": "gesperrt",  # S-795
                                      "erreicht": {"ssh": 0, "laufzeit": 0, "socket": 0}, "funde": []}}
        self.geladen_als = DIGEST
        self.maschine, self.image_am_rechner, self.image_am_mac = "amd64", "amd64", "amd64"
        self.verfaelschen = lambda antwort: antwort
        # U12b: Die Seite des Firmen-Macs mit `docker save`; unter linux/wsl (Linux-Container, Main) ginge sonst kein Image hinüber (wie U12a, U13a)
        p = mock.patch.object(kern, "betriebsart", return_value="macos"); p.start(); self.addCleanup(p.stop)

    # --- der nachgestellte Rechner ----------------------------------------

    def _lauf(self, argv):
        if argv[0] == skript.POWERSHELL:
            return 0, skript.HOST_FREI
        if argv[1] == "version":
            return 0, self.maschine + "\n"
        if "{{.Architecture}}" in argv:
            return 0, self.image_am_rechner + "\n"
        if argv[1:3] == ["image", "inspect"]:
            return 0, self.geladen_als + "\n"
        return 0, ""

    def _langlauf(self, argv, zeitlimit_s):
        self.docker.append(argv)
        if argv[1] == "load":
            self.gesehen["image"] = Path(argv[-1]).read_bytes()
        if argv[1] == "run":
            einhaengungen = dict(argv[i + 1].split(":")[1::-1] for i, teil in enumerate(argv) if teil == "-v")
            quelle = Path(einhaengungen["/src"])
            self.gesehen["quelle"] = sorted(str(p.relative_to(quelle)) for p in quelle.rglob("*"))
            if self.meldung is not None:
                (Path(einhaengungen["/ergebnis"]) / "meldung.json").write_text(json.dumps(self.meldung), encoding="utf-8")
        return 0

    def rechner(self):
        return skript.Rechner(home=self.home, lauf=self._lauf, langlauf=self._langlauf, umgebung={"SSH_ORIGINAL_COMMAND": fern_lauf.BEFEHL},
                              kennung=KENNUNG, temp=[self.wurzel / "tmp"])

    def runner(self, argv, **kw):
        if argv[0] == "docker":
            if "save" in argv:
                Path(argv[argv.index("-o") + 1]).write_bytes(IMAGE_BYTES)
                return subprocess.CompletedProcess(argv, 0, "", "")
            antwort = self.image_am_mac if "{{.Architecture}}" in argv else DIGEST
            return subprocess.CompletedProcess(argv, 0, antwort + "\n", "")
        sendung = kw["stdin"].read()
        self.ssh.append((argv, sendung, kw.get("env")))
        aus = io.StringIO()
        code = skript.main(["ssh"], self.rechner(), aus, io.BytesIO(sendung))
        antwort = self.verfaelschen(json.loads(aus.getvalue()))
        return subprocess.CompletedProcess(argv, code, json.dumps(antwort), "")

    def messen(self, **kw):
        werte = {"modell": MODELL, "kennung": KENNUNG, "adresse": "mess@rechner1", "schluesseldatei": self.wurzel / "id_ed25519", "commit": self.commit,
                 "befehl": BEFEHL, "zeitlimit_s": 60, "archivieren": lambda ziel: prueflauf._archiv(self.repo, self.commit, ziel),
                 "protokollieren": self.protokoll.append, "runner": self.runner, **kw}
        return fern_lauf.messen(**werte)


class NurArchivUndImage(Fern):
    """Der benannte Test zu S-754 k1."""

    def test_es_gehen_nur_kopfzeile_image_und_archiv_des_commits_hinueber(self):
        os.environ["COASE_TEST_TOKEN"] = GEHEIM[5]
        self.addCleanup(os.environ.pop, "COASE_TEST_TOKEN")
        ergebnis = self.messen()
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("gruen", ""))
        [(argv, sendung, umgebung)] = self.ssh  # genau eine Sitzung, nichts per scp oder zweitem Aufruf
        kopfzeile, _, rest = sendung.partition(b"\n")
        kopf = json.loads(kopfzeile)
        self.assertEqual(sorted(kopf), sorted(skript.KOPF_FELDER))
        self.assertEqual(len(rest), kopf["image_bytes"] + kopf["archiv_bytes"])
        self.assertEqual(rest[:kopf["image_bytes"]], IMAGE_BYTES)
        with tarfile.open(fileobj=io.BytesIO(rest[kopf["image_bytes"]:]), mode="r:") as tar:
            self.assertEqual(tar.pax_headers["comment"], self.commit)
            self.assertEqual(tar.getnames(), git(self.repo, "ls-tree", "-r", "--name-only", self.commit).split("\n"))
        for geheim in GEHEIM:
            self.assertNotIn(geheim.encode(), sendung)
            self.assertNotIn(geheim, " ".join(argv))
        self.assertEqual(self.gesehen["quelle"], ["code.py"])  # kein .git, kein laufzeit/, nichts Uncommittetes
        self.assertEqual(sorted(umgebung), ["PATH"])
        self.assertEqual(argv[-2:], ["mess@rechner1", "messen"])
        self.assertEqual(argv[:3], ["ssh", "-F", "/dev/null"])
        for option in ("IdentityAgent=none", "ForwardAgent=no", "ForwardX11=no", "ClearAllForwardings=yes", "StrictHostKeyChecking=yes"):
            self.assertIn(option, argv)

    def test_protokoll_je_lauf_nennt_genau_das_gesendete(self):
        self.messen()
        self.messen()
        self.assertEqual(len(self.protokoll), 2)
        for eintrag, (_, sendung, _) in zip(self.protokoll, self.ssh):
            self.assertEqual([t["art"] for t in eintrag["teile"]], ["kopf", "image", "archiv"])
            self.assertEqual(sum(t["bytes"] for t in eintrag["teile"]), len(sendung))
            self.assertEqual(eintrag["bytes_gesamt"], len(sendung))
            ab = 0
            for teil in eintrag["teile"]:
                self.assertEqual(hashlib.sha256(sendung[ab:ab + teil["bytes"]]).hexdigest(), teil["sha256"])
                ab += teil["bytes"]
            self.assertEqual((eintrag["rechner"], eintrag["commit"], eintrag["befehl_ssh"]), (KENNUNG, self.commit, "messen"))

    def test_laufzeit_im_commit_wird_nicht_gesendet(self):
        git(self.repo, "add", "-f", "laufzeit/firma.db")
        git(self.repo, "commit", "-q", "-m", "laufzeit")
        self.commit = git(self.repo, "rev-parse", "HEAD")
        self.assertEqual(self.messen()["grund"], "archiv_unzulaessig")
        self.assertEqual((self.ssh, self.protokoll), ([], []))

    def test_ohne_rechner_im_modell_keine_verbindung(self):
        self.assertEqual(self.messen(modell={**MODELL, "messrechner": ""})["grund"], "rechner_nicht_im_modell")
        self.assertEqual(self.ssh, [])


class Fernlauf(Fern):
    def test_nach_dem_lauf_bleibt_nur_das_skript(self):
        self.messen()
        self.assertEqual(os.listdir(self.home / skript.ORDNER), [skript.SKRIPT])
        self.assertIn(["docker", "load", "-q", "-i"], [a[:4] for a in self.docker])

    def test_container_aufruf_wie_auf_dem_mac(self):
        argv = skript.container_aufruf(DIGEST, "/x/coase-messraum/q", "/x/coase-messraum/e", BEFEHL, 60, "coase-mess-0123456789abcdef")
        mac = container_lauf.aufruf({"digest": DIGEST}, "/x/coase-messraum/q", "/x/coase-messraum/e", BEFEHL, 60, "coase-mess-0123456789abcdef")
        self.assertEqual(argv, [mac[0], *mac[3:]])  # ohne `--context colima`
        self.assertIn("--init", argv)  # S-788 (U1)
        container_lauf.aufruf_pruefen(argv)

    def test_rot_bleibt_rot(self):
        self.meldung["exit"] = 1
        self.assertEqual((self.messen()["ergebnis"]), "rot")

    def test_abweichende_rueckmeldung_zaehlt_nicht(self):
        for grund, aendern in (("commit_abweichend", {"commit": "0" * 40}), ("rechner_unbekannt", {"rechner": "ANDERER"}),
                               ("skript_pruefsumme_falsch", {"skript_sha256": "0" * 64}), ("digest_abweichend", {"image_digest": "sha256:" + "0" * 64}),
                               ("uebertragung_abweichend", {"empfangen": {}}), ("laufreste", {"aufraeumen": {"ergebnis": "rot"}})):
            with self.subTest(grund=grund):
                self.verfaelschen = lambda antwort: {**antwort, **aendern}
                ergebnis = self.messen()
                self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"], ergebnis["image_digest"]), ("fehler", grund, ""))

    def test_anderes_image_am_rechner_startet_keinen_container(self):
        self.geladen_als = "sha256:" + "0" * 64
        self.assertEqual(self.messen()["grund"], "fern_abgewiesen")
        self.assertEqual([a[1] for a in self.docker], ["load"])
        self.assertEqual(os.listdir(self.home / skript.ORDNER), [skript.SKRIPT])

    def test_sendung_mit_anderem_kopf_oder_laenge_wird_abgewiesen(self):
        self.messen()
        sendung = self.ssh[0][1]
        kopfzeile, _, rest = sendung.partition(b"\n")
        mehr = json.dumps({**json.loads(kopfzeile), "laufzeit": "x"}).encode() + b"\n" + rest
        for grund, falsch in (("kopf_ungueltig", mehr), ("uebertragung_zu_viel", sendung + b"x"), ("uebertragung_unvollstaendig", sendung[:-1]),
                              ("kopf_ungueltig", b"kein json\n")):
            with self.subTest(grund=grund):
                self.docker.clear()
                aus = io.StringIO()
                self.assertEqual(skript.main(["messen"], self.rechner(), aus, io.BytesIO(falsch)), 2)
                self.assertEqual(json.loads(aus.getvalue())["grund"], grund)
                self.assertEqual(self.docker, [])
                self.assertEqual(os.listdir(self.home / skript.ORDNER), [skript.SKRIPT])

    def test_verweis_als_meldung_wird_nicht_gelesen(self):
        ziel = self.wurzel / "fremd.json"
        ziel.write_text('{"geheim": 1}', encoding="utf-8")
        verweis = self.wurzel / "meldung.json"
        verweis.symlink_to(ziel)
        self.assertIsNone(skript._meldung_lesen(verweis))


class UhrAbStart(Fern):
    """S-752 (F-215:k8): Die Uhr von `zeitlimit_s` läuft ab `gestartet`; Übertragung und Container-Start liegen darin."""

    def verzoegert(self, sekunden):
        """Die Übertragung dauert `sekunden` länger; docker am Mac bleibt unberührt."""
        def runner(argv, **kw):
            if argv[0] != "docker":
                self.fristen.append(kw["timeout"])
                time.sleep(sekunden)
            return self.runner(argv, **kw)
        self.fristen = []
        return runner

    def test_verzoegerte_uebertragung_ueber_dem_zeitlimit_ist_fern_zeitlimit(self):
        ergebnis = self.messen(zeitlimit_s=1, runner=self.verzoegert(1.5))
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"], ergebnis["image_digest"]), ("fehler", "fern_zeitlimit", ""))
        self.assertIn("fern_zeitlimit", fern_lauf.OHNE_ERGEBNIS)
        self.assertIn("fern_zeitlimit", messlauf.OHNE_ERGEBNIS)

    def test_zeitlimit_nur_aus_der_meldung_des_messausfuehrers(self):
        self.meldung["zeitlimit"] = True
        ergebnis = self.messen()
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"], ergebnis["image_digest"]), ("fehler", "zeitlimit", DIGEST))
        self.assertNotIn("zeitlimit", fern_lauf.OHNE_ERGEBNIS)

    def test_verzoegerte_uebertragung_innerhalb_der_uhr_zaehlt(self):
        ergebnis = self.messen(runner=self.verzoegert(0.2))
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("gruen", ""))
        self.assertLessEqual(self.fristen[0], 60)  # keine Zugabe auf `zeitlimit_s`

    def test_zeit_nach_gestartet_zaehlt_von_der_frist_der_sitzung_ab(self):
        self.messen(protokollieren=lambda daten: time.sleep(1), runner=self.verzoegert(0))
        self.assertLessEqual(self.fristen[0], 59)

    def test_abgelaufene_uhr_sendet_nichts(self):
        ergebnis = self.messen(zeitlimit_s=1, protokollieren=lambda daten: time.sleep(1.2))
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("fehler", "fern_zeitlimit"))
        self.assertEqual(self.ssh, [])

    def test_haengende_uebertragung_endet_mit_dem_zeitlimit(self):
        def sitzung(argv, **kw):
            return fern_lauf.mit_herzschlag([sys.executable, "-c", "import time; time.sleep(60)"], herzschlag_s=30, **kw)
        beginn = time.monotonic()
        ergebnis = self.messen(zeitlimit_s=1, sitzung=sitzung)
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("fehler", "fern_zeitlimit"))
        self.assertLess(time.monotonic() - beginn, 30)


class PinJeArchitektur(Fern):
    """S-774 (c, d): Rechner 1 (amd64) bekommt den Pin amd64; passt Pin, Image oder Rechner nicht, zählt der Lauf nie."""

    def rechner_mit(self, **felder):
        return {**MODELL, "messrechner": [{**MODELL["messrechner"][0], **felder}]}

    def abgewiesen(self, grund, **kw):
        ergebnis = self.messen(**kw)
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"], ergebnis["image_digest"]), ("fehler", grund, ""))
        self.assertIn(grund, messlauf.OHNE_ERGEBNIS)

    def test_rechner_1_bekommt_den_pin_amd64(self):
        ergebnis = self.messen()
        self.assertEqual((ergebnis["ergebnis"], ergebnis["image_digest"]), ("gruen", DIGEST))
        self.assertEqual(json.loads(self.ssh[0][1].partition(b"\n")[0])["image_digest"], DIGEST)
        self.assertEqual(self.protokoll[0]["image_digest"], DIGEST)

    def test_ohne_pin_oder_architektur_geht_nichts_hinueber(self):
        self.abgewiesen("architektur_ohne_pin", modell={**MODELL, "messimage": {"digests": {"arm64": ARM, "amd64": ""}}})
        self.abgewiesen("architektur_ohne_pin", modell=self.rechner_mit(architektur="riscv64"))
        self.abgewiesen("architektur_ohne_pin", modell=self.rechner_mit(architektur=None))
        self.assertEqual((self.ssh, self.protokoll), ([], []))

    def test_unpassendes_image_geht_nicht_hinueber(self):
        self.image_am_mac = "arm64"
        self.abgewiesen("architektur_abweichend")
        self.assertEqual(self.ssh, [])

    def test_rechner_anderer_architektur_startet_keinen_container(self):
        for maschine, image in (("arm64", "amd64"), ("amd64", "arm64"), ("", "amd64")):
            with self.subTest(maschine=maschine, image=image):
                self.maschine, self.image_am_rechner = maschine, image
                self.docker.clear()
                self.abgewiesen("architektur_abweichend")
                self.assertEqual([a[1] for a in self.docker], ["load"])
                self.assertEqual(os.listdir(self.home / skript.ORDNER), [skript.SKRIPT])

    def test_rechner_ist_nicht_was_das_modell_sagt(self):
        self.maschine = self.image_am_rechner = "arm64"  # in sich stimmig, aber nicht die Architektur aus dem Modell
        self.abgewiesen("architektur_abweichend")


class U18Rechner(Fern):
    """U18: Wie `Fern`, dazu beantwortet der nachgestellte Rechner `einrichtung_pruefen` (Kopf wie `messrechner.main`, `reste.images` aus `images_rechner`).
    `mac_hat` False heißt: Im colima des Macs fehlt das gepinnte Image (jeder docker-Aufruf am Mac scheitert), wie bei MR1 seit 0.19.10. `folge` hält die
    Reihenfolge der Aufrufe fest. Keine Tests: `U18Abfrage`, `U18Senden` und `U18FernMessen` nutzen ihn."""

    def setUp(self):
        super().setUp()
        self.images_rechner, self.mac_hat, self.abfragen, self.mac_docker, self.folge = [DIGEST], True, [], [], []
        self.abfrage_antwort = None

    def einrichtung(self):
        return {"rechner": KENNUNG, "zeit": "2026-12-11T00:00:00+00:00", "unterbefehl": fern_lauf.ABFRAGE, "ergebnis": "gruen",
                "skript_sha256": hashlib.sha256((fern_lauf.HIER / "messrechner" / skript.SKRIPT).read_bytes()).hexdigest(),
                "reste": {"schluessel": 1, "container": [], "images": list(self.images_rechner), "ordner": True}}

    def runner_u18(self, argv, **kw):
        if argv[0] == "docker":
            self.mac_docker.append(argv)
            self.folge.append("docker")
            if not self.mac_hat:
                return subprocess.CompletedProcess(argv, 1, "", "Error response from daemon: No such image")
            return self.runner(argv, **kw)
        if argv[-1] == fern_lauf.ABFRAGE:
            self.abfragen.append((argv, kw))
            self.folge.append("abfrage")
            if self.abfrage_antwort is not None:
                return self.abfrage_antwort(argv)
            return subprocess.CompletedProcess(argv, 0, json.dumps(self.einrichtung()), "")
        self.folge.append("messen")
        return self.runner(argv, **kw)

    def kopf_gesendet(self):
        return json.loads(self.ssh[0][1].partition(b"\n")[0])


class U18Abfrage(U18Rechner):
    """U18 k1: Der Mac fragt über den bestehenden Unterbefehl `einrichtung_pruefen`, welche Image-IDs der Rechner hat (`fern_lauf.images_am_rechner`)."""

    def abfragen_bei(self, **kw):
        werte = {"modell": MODELL, "kennung": KENNUNG, "adresse": "mess@rechner1", "schluesseldatei": self.wurzel / "id_ed25519", "runner": self.runner_u18, **kw}
        return fern_lauf.images_am_rechner(**werte)

    def test_u18_k1_abfrage_ueber_einrichtung_pruefen_ohne_neuen_unterbefehl(self):
        self.images_rechner = [DIGEST, ARM, DIGEST]
        self.assertEqual(self.abfragen_bei(), sorted({DIGEST, ARM}))
        self.assertEqual(skript.UNTERBEFEHLE, ("messen", "einrichtung_pruefen", "rueckbau"))  # k5: kein neues Unterkommando
        self.assertIn(fern_lauf.ABFRAGE, skript.UNTERBEFEHLE)
        [(argv, kw)] = self.abfragen
        self.assertEqual(argv[-2:], ["mess@rechner1", "einrichtung_pruefen"])
        self.assertEqual(argv[:3], ["ssh", "-F", "/dev/null"])
        for option in ("IdentityAgent=none", "ForwardAgent=no", "ForwardX11=no", "ClearAllForwardings=yes", "StrictHostKeyChecking=yes"):
            self.assertIn(option, argv)
        self.assertEqual((kw["stdin"], sorted(kw["env"])), (subprocess.DEVNULL, ["PATH"]))  # nichts geht hinüber
        self.assertEqual((self.ssh, self.mac_docker), ([], []))

    def test_u18_k1_abfrage_mit_echtem_skript_des_rechners(self):
        """Die Rückmeldung von `messrechner.einrichtung_pruefen` selbst trägt die Images unter `reste.images`, im Kopf Kennung und Prüfsumme."""
        rechner = skript.Rechner(home=self.home, lauf=lambda argv: (0, DIGEST + "\n") if argv[:2] == ["docker", "images"] else self._lauf(argv),
                                 langlauf=self._langlauf, umgebung={}, kennung=KENNUNG, temp=[self.wurzel / "tmp"], konten=[self.wurzel / "konten"],
                                 osrelease=self.wurzel / "osrelease", mountinfo=self.wurzel / "mountinfo", system_gitconfig=self.wurzel / "gitconfig")
        aus = io.StringIO()
        skript.main(["einrichtung_pruefen"], rechner, aus)
        echte = json.loads(aus.getvalue())
        self.abfrage_antwort = lambda argv: subprocess.CompletedProcess(argv, 0 if echte["ergebnis"] == "gruen" else 1, json.dumps(echte), "")
        self.assertEqual(self.abfragen_bei(), [DIGEST])

    def test_u18_k1_negativ_ohne_auskunft_keine_liste(self):
        gut = self.einrichtung()
        for fall, antwort in (("anderer_rechner", {**gut, "rechner": "ANDERER"}), ("andere_pruefsumme", {**gut, "skript_sha256": "0" * 64}),
                              ("anderer_unterbefehl", {**gut, "unterbefehl": "messen"}), ("ohne_reste", {k: v for k, v in gut.items() if k != "reste"}),
                              ("reste_keine_liste", {**gut, "reste": []}), ("images_nicht_feststellbar", {**gut, "reste": {**gut["reste"], "images": None}}),
                              ("images_kein_digest", {**gut, "reste": {**gut["reste"], "images": ["coase-messimage:3.14"]}})):
            with self.subTest(fall=fall):
                self.abfrage_antwort = lambda argv, antwort=antwort: subprocess.CompletedProcess(argv, 0, json.dumps(antwort), "")
                self.assertIsNone(self.abfragen_bei())
        for fall, lauf in (("abgewiesen", subprocess.CompletedProcess([], 2, json.dumps({**gut, "ergebnis": "abgewiesen"}), "")),
                           ("host_schluessel", subprocess.CompletedProcess([], 255, "", "Host key verification failed.\r\n")),
                           ("kein_json", subprocess.CompletedProcess([], 0, "kaputt", ""))):
            with self.subTest(fall=fall):
                self.abfrage_antwort = lambda argv, lauf=lauf: lauf
                self.assertIsNone(self.abfragen_bei())
        for fehler in (OSError("ssh fehlt"), subprocess.TimeoutExpired(["ssh"], 30)):
            with self.subTest(fehler=type(fehler).__name__):
                def wirft(argv, fehler=fehler):
                    raise fehler
                self.abfrage_antwort = wirft
                self.assertIsNone(self.abfragen_bei())
        self.abfragen.clear()
        self.assertIsNone(self.abfragen_bei(abbruch=lambda: "stop"))
        self.assertIsNone(self.abfragen_bei(adresse="-oProxyCommand=id@x"))
        self.assertIsNone(self.abfragen_bei(modell={**MODELL, "messrechner": ""}))
        self.assertEqual(self.abfragen, [])  # ohne gültigen Rechner, Adresse oder bei STOP keine Verbindung


class U18Senden(U18Rechner):
    """U18 k1 bis k3 am Mac (`fern_lauf.messen` mit `vorhanden`) und das Gegenstück am nachgestellten Rechner (echtes `messrechner.main`)."""

    def u18_messen(self, vorhanden, **kw):
        return self.messen(runner=self.runner_u18, vorhanden=vorhanden, **kw)

    def test_u18_k1_pin_am_rechner_kein_image_gesendet(self):
        self.mac_hat = False  # wie MR1: der amd64-Pin liegt nur am Rechner
        ergebnis = self.u18_messen([ARM, DIGEST])
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"], ergebnis["image_digest"]), ("gruen", "", DIGEST))
        self.assertEqual(self.mac_docker, [])  # kein docker save, keine Abfrage im colima
        [(argv, sendung, _)] = self.ssh
        kopf = self.kopf_gesendet()
        self.assertEqual(sorted(kopf), sorted(skript.KOPF_FELDER))
        self.assertEqual((kopf["image_bytes"], kopf["image_vorhanden"], kopf["image_digest"]), (0, True, DIGEST))
        rest = sendung.partition(b"\n")[2]
        self.assertEqual(len(rest), kopf["archiv_bytes"])
        self.assertNotIn(IMAGE_BYTES, sendung)
        with tarfile.open(fileobj=io.BytesIO(rest), mode="r:") as tar:
            self.assertEqual(tar.pax_headers["comment"], self.commit)
        self.assertEqual([t["art"] for t in self.protokoll[0]["teile"]], ["kopf", "archiv"])
        self.assertEqual(self.protokoll[0]["bytes_gesamt"], len(sendung))
        self.assertEqual(self.protokoll[0]["kopf"]["image_vorhanden"], True)
        self.assertNotIn("load", [a[1] for a in self.docker])  # der Rechner lädt nichts
        self.assertIn(DIGEST, next(a for a in self.docker if a[1] == "run"))
        self.assertEqual(os.listdir(self.home / skript.ORDNER), [skript.SKRIPT])

    def test_u18_k1_ohne_pin_am_rechner_geht_das_image_mit(self):
        for vorhanden in ([], [ARM], None):
            with self.subTest(vorhanden=vorhanden):
                self.ssh.clear()
                self.docker.clear()
                ergebnis = self.u18_messen(vorhanden)
                self.assertEqual((ergebnis["ergebnis"], ergebnis["image_digest"]), ("gruen", DIGEST))
                kopf = self.kopf_gesendet()
                self.assertEqual((kopf["image_bytes"], kopf["image_vorhanden"]), (len(IMAGE_BYTES), False))
                self.assertIn(IMAGE_BYTES, self.ssh[0][1])
                self.assertIn("load", [a[1] for a in self.docker])
                self.assertIn("save", [t for a in self.mac_docker for t in a])

    def test_u18_k2_lokales_image_ohne_den_pin_ist_image_nicht_bereit(self):
        self.mac_hat = False
        for lokal in ("sha256:" + "0" * 64, ""):  # anderes Image unter dem Digest, oder keins (inspect ohne Kennung)
            with self.subTest(lokal=lokal):
                self.docker.clear()
                self.geladen_als = lokal
                ergebnis = self.u18_messen([DIGEST])
                self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"], ergebnis["image_digest"]), ("fehler", "image_nicht_bereit", ""))
                self.assertEqual(self.docker, [])  # weder load noch run
                self.assertEqual(os.listdir(self.home / skript.ORDNER), [skript.SKRIPT])
        self.assertIn("image_nicht_bereit", fern_lauf.OHNE_ERGEBNIS)
        self.assertIn("image_nicht_bereit", messlauf.OHNE_ERGEBNIS)

    def test_u18_k2_falsche_architektur_bleibt_abgewiesen(self):
        self.mac_hat, self.image_am_rechner = False, "arm64"
        ergebnis = self.u18_messen([DIGEST])
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("fehler", "architektur_abweichend"))
        self.assertNotIn("run", [a[1] for a in self.docker])

    def test_u18_k3_weder_am_rechner_noch_am_mac_image_nicht_bereit(self):
        self.mac_hat = False
        for vorhanden in ([], [ARM], None):
            with self.subTest(vorhanden=vorhanden):
                self.protokoll.clear()
                ergebnis = self.u18_messen(vorhanden)
                self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"], ergebnis["image_digest"]), ("fehler", "image_nicht_bereit", ""))
                self.assertEqual((self.ssh, self.protokoll), ([], []))  # nichts geht hinüber


class U18FernMessen(FirmaTest):
    """U18 k1 im Messlauf (`messlauf.fern_messen`): erst die Abfrage, dann ohne Image senden; die Kette nennt nur Kopf und Archiv. Der Rechner ist der aus
    `U18Rechner`."""

    def lauf(self, mac_hat=True, images=None):
        fern = U18Rechner()
        fern.setUp()
        self.addCleanup(fern.doCleanups)
        fern.mac_hat = mac_hat
        if images is not None:
            fern.images_rechner = images
        produkt = self.home / "produkte" / "probe"
        produkt.parent.mkdir()
        fern.repo.rename(produkt)
        with kern.transaktion() as db:
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert) "
                       "VALUES ('ML-1', 'probe', 'S-1', 1, 'O1', ?, 'p', 'laeuft', 'takt', ?)", (fern.commit, kern.jetzt_iso()))
        zeile = {"produkt": "probe", "story": "S-1", "commit_hash": fern.commit}
        definition = {"befehl": [*BEFEHL, "discover", "-s", "plattformen/tests"], "zeitlimit_s": 60}
        ergebnis = messlauf.fern_messen("ML-1", zeile, definition, {"platforms": MODELL}, KENNUNG, "mess@rechner1", fern.wurzel / "id_ed25519",
                                        runner=fern.runner_u18)
        return fern, ergebnis

    def test_u18_k1_fern_messen_fragt_vor_dem_senden(self):
        fern, ergebnis = self.lauf(mac_hat=False)
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"], ergebnis["image_digest"]), ("gruen", "", DIGEST))
        self.assertEqual(fern.folge, ["abfrage", "messen"])  # erst fragen, kein docker am Mac, dann eine Sitzung
        daten = self.letzter(messlauf.UEBERTRAGUNG)["daten"]
        self.assertEqual([t["art"] for t in daten["teile"]], ["kopf", "archiv"])
        self.assertEqual((daten["kopf"]["image_bytes"], daten["kopf"]["image_vorhanden"]), (0, True))
        self.assertEqual(daten["bytes_gesamt"], len(fern.ssh[0][1]))

    def test_u18_k3_fern_messen_ohne_image_hier_und_dort(self):
        fern, ergebnis = self.lauf(mac_hat=False, images=[])
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("fehler", "image_nicht_bereit"))
        self.assertEqual(fern.folge[0], "abfrage")
        self.assertNotIn("messen", fern.folge)


class ProtokollInDerKette(FirmaTest):
    """`messlauf.fern_messen`: Was hinübergeht, steht je Lauf als `messlauf.uebertragung` in der Kette. Der Rechner ist der aus `Fern`."""

    def fern_gemessen(self, ausgabe=None):
        fern = Fern()
        fern.setUp()
        self.addCleanup(fern.doCleanups)
        if ausgabe is not None:
            fern.meldung["ausgabe_ende"] = ausgabe
        produkt = self.home / "produkte" / "probe"
        produkt.parent.mkdir()
        fern.repo.rename(produkt)
        with kern.transaktion() as db:
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert) "
                       "VALUES ('ML-1', 'probe', 'S-1', 1, 'O1', ?, 'p', 'laeuft', 'takt', ?)", (fern.commit, kern.jetzt_iso()))
        zeile = {"produkt": "probe", "story": "S-1", "commit_hash": fern.commit}
        definition = {"befehl": [*BEFEHL, "discover", "-s", "plattformen/tests"], "zeitlimit_s": 60}  # `container_befehl` verlangt discover
        ergebnis = messlauf.fern_messen("ML-1", zeile, definition,{"platforms": MODELL}, KENNUNG, "mess@rechner1",
                                        fern.wurzel / "id_ed25519", runner=fern.runner)
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"], ergebnis["image_digest"]), ("gruen", "", DIGEST))
        return fern, ergebnis

    def test_gruener_fernlauf_nennt_null_uebersprungene(self):
        """S-1728: aus der geprüften Meldung und der Summe der Ausgabe."""
        self.assertEqual(self.fern_gemessen("Ran 2 tests in 0.1s\n\nOK\n")[1]["befund"]["uebersprungen"], 0)

    def test_gruener_fernlauf_ohne_summe_nennt_keine_zahl(self):
        self.assertNotIn("uebersprungen", self.fern_gemessen("keine Summe")[1]["befund"])

    def test_fern_messen_schreibt_uebertragung_und_rechner(self):
        fern, _ = self.fern_gemessen()
        eintrag = self.letzter(messlauf.UEBERTRAGUNG)
        daten = eintrag["daten"]
        self.assertEqual((daten["id"], daten["story"], daten["rechner"], daten["commit"]), ("ML-1", "S-1", KENNUNG, fern.commit))
        self.assertEqual([t["art"] for t in daten["teile"]], ["kopf", "image", "archiv"])
        self.assertEqual(daten["bytes_gesamt"], len(fern.ssh[0][1]))
        self.assertEqual(nachweis.auskunft_luecken(eintrag), [])
        with kern.transaktion() as db:
            self.assertEqual(db.execute("SELECT rechner FROM messlaeufe WHERE id = 'ML-1'").fetchone()["rechner"], KENNUNG)


# --- U3a: Linux-Prüfort --------------------------------------------------------------------------------------------------------------------------
# Die Testinstanz ist nachgestellt: eigenes Home mit Arbeitsordner, nachgestellte osrelease, die Naht `ausfuehren` schreibt eine vorgegebene Ausgabe und gibt
# einen vorgegebenen Exit zurück, `finden` nennt ein python3. Das nachgestellte ssh reicht die Sendung an das echte Skript (`linux_skript().main`). Repo und
# `git archive` sind echt. Kein Test braucht echtes ssh, bwrap, /proc von Linux oder ein System-python3.

linux = fern_lauf.linux_skript()
LINUX_KENNUNG = "LINUX-TEST-1"
LINUX_BEFEHL = ["python3", "-m", "unittest", "discover", "-s", "plattformen/linux_rest", "-t", "plattformen/linux_rest", "-p", "linux_rest_lauf.py"]  # = ORG_LINUX_BEFEHL
LINUX_UMGEBUNG = ["HOME", "LANG", "PATH", "PYTHONDONTWRITEBYTECODE", "TMPDIR"]
OSRELEASE = "6.6.87.2-microsoft-standard-WSL2"
PYTHON_INSTANZ = "/usr/local/bin/python3"
GRUEN = "Ran 2 tests in 0.1s\n\nOK\n"
# Ein Kind, das ein Enkelkind in derselben Gruppe startet und beide PIDs in die Datei argv[1] schreibt; mit argv[2] == "bleibt" schlafen beide 60 s,
# sonst endet das Kind sofort mit 3 und das Enkelkind schläft weiter.
KIND = ("import os, subprocess, sys, time\n"
        "enkel = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        "teil = sys.argv[1] + '.teil'\n"
        "with open(teil, 'w') as datei:\n"
        "    datei.write(f'{os.getpid()} {enkel.pid}')\n"
        "os.replace(teil, sys.argv[1])\n"
        "if sys.argv[2] != 'bleibt':\n"
        "    sys.exit(3)\n"
        "time.sleep(60)\n")


def tar_im_speicher(eintraege, kommentar="c" * 40):
    """Ein Archiv im Format PAX mit `kommentar` im Kopf (None: ohne). Ein Inhalt als Text ist ein Verweis auf diesen Text."""
    puffer = io.BytesIO()
    with tarfile.open(fileobj=puffer, mode="w", format=tarfile.PAX_FORMAT, pax_headers={} if kommentar is None else {"comment": kommentar}) as tar:
        for name, inhalt in eintraege:
            info = tarfile.TarInfo(name)
            if isinstance(inhalt, str):
                info.type, info.linkname = tarfile.SYMTYPE, inhalt
                tar.addfile(info)
            else:
                info.size = len(inhalt)
                tar.addfile(info, io.BytesIO(inhalt))
    return puffer.getvalue()


def linux_sendung(archiv, **kopf):
    return json.dumps({"zeitlimit_s": 60, "archiv_bytes": len(archiv), **kopf}).encode() + b"\n" + archiv


def schalter_ein(modell):
    """U3bb (Nachbesserung Runde 3): `modell` mit dem Schalter des Gründers an, so wie `plattformschalter.mischen` ihn aus plattformschalter.json in `platforms`
    setzt. Die Tests des Linux-Wegs prüfen den Weg bei eingeschaltetem Schalter; den Schalter selbst (aus, ungültig, nur aus der Datei) prüft `U3bbSchalter`."""
    return {**modell, fern_lauf.LINUX_SCHALTER: {"ein": True}} if isinstance(modell, dict) else modell


def lebt(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class Herz:
    """Die Fehlerausgabe der Sitzung; der Puls schreibt aus seinem Faden."""

    def __init__(self):
        self.daten, self.sperre = bytearray(), threading.Lock()

    def write(self, stueck):
        with self.sperre:
            self.daten += stueck
        return len(stueck)

    def flush(self):
        pass

    def zeilen(self):
        with self.sperre:
            return bytes(self.daten).split(b"\n")


class LinuxInstanz:
    """Die nachgestellte Linux-Testinstanz (für LinuxSkript und LinuxPruefung)."""

    def instanz_anlegen(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.wurzel = Path(os.path.realpath(temp.name))
        self.home = self.wurzel / "instanz"
        self.arbeitsordner = self.home / linux.ORDNER
        self.arbeitsordner.mkdir(parents=True)
        (self.arbeitsordner / linux.SKRIPT).write_text("# Skript\n", encoding="utf-8")
        self.osrelease = self.wurzel / "osrelease"
        self.osrelease.write_text(OSRELEASE + "\n", encoding="utf-8")
        self.aufrufe, self.ausgabe, self.exit, self.wirft, self.python, self.waehrend = [], GRUEN, 0, None, PYTHON_INSTANZ, None
        self.umgebung = {"SSH_ORIGINAL_COMMAND": linux.UNTERBEFEHL}

    def ausfuehren(self, argv, cwd, env, zeitlimit_s, ausgabe):
        cwd = Path(cwd)
        self.aufrufe.append({"argv": argv, "cwd": cwd, "env": dict(env), "zeitlimit_s": zeitlimit_s,
                             "dateien": sorted(p.relative_to(cwd).as_posix() for p in cwd.rglob("*") if p.is_file())})
        if self.waehrend:
            self.waehrend()
        if self.wirft is not None:
            raise self.wirft
        Path(ausgabe).write_text(self.ausgabe, encoding="utf-8")
        return self.exit

    def instanz(self):
        return linux.Rechner(home=self.home, umgebung=self.umgebung, osrelease=self.osrelease, kennung=LINUX_KENNUNG, ausfuehren=self.ausfuehren,
                             finden=lambda name: self.python)

    def an_instanz(self, sendung, argv=("ssh",), herz=None):
        aus = io.StringIO()
        code = linux.main(list(argv), self.instanz(), aus, io.BytesIO(sendung), herz)
        return code, json.loads(aus.getvalue())

    def nur_skript_bleibt(self):
        self.assertEqual(os.listdir(self.arbeitsordner), [linux.SKRIPT])


class LinuxSkript(LinuxInstanz, unittest.TestCase):
    """U3a: das Skript der Linux-Testinstanz allein."""

    def setUp(self):
        self.instanz_anlegen()
        self.archiv = tar_im_speicher([("code.py", b"print('commit')\n"), ("plattformen/linux_rest/linux_rest_lauf.py", b"# Sammler\n")])

    # k1
    def test_u3a_unbekannter_unterbefehl_abgewiesen(self):
        sendung = linux_sendung(self.archiv)
        for argv in ([], ["sh"], ["messen"], ["einrichtung_pruefen"], ["rueckbau"], ["linux_pruefen", "x"], ["linux_pruefen;id"]):
            with self.subTest(argv=argv):
                code, antwort = self.an_instanz(sendung, argv)
                self.assertEqual((code, antwort["ergebnis"], antwort["grund"], antwort["erlaubt"]), (2, "abgewiesen", "unterbefehl_unbekannt", ["linux_pruefen"]))
        for wunsch in ("id", "linux_pruefen; id", "linux_pruefen ", "messen", ""):
            with self.subTest(ssh=wunsch):
                self.umgebung = {"SSH_ORIGINAL_COMMAND": wunsch}
                code, antwort = self.an_instanz(sendung)
                self.assertEqual((code, antwort["grund"], antwort["erlaubt"]), (2, "unterbefehl_unbekannt", ["linux_pruefen"]))
        self.assertEqual(self.aufrufe, [])
        self.nur_skript_bleibt()
        # Gegenprobe ohne Änderung am Messrechner: Er nimmt `linux_pruefen` nicht an.
        mess_home = self.wurzel / "messrechner"
        (mess_home / skript.ORDNER).mkdir(parents=True)
        (self.wurzel / "tmp").mkdir()
        gerufen = []

        def lauf(argv):
            gerufen.append(argv)
            return 0, ""

        def langlauf(argv, zeitlimit_s):
            gerufen.append(argv)
            return 0

        for argv, umgebung in ((["linux_pruefen"], {}), (["ssh"], {"SSH_ORIGINAL_COMMAND": "linux_pruefen"})):
            with self.subTest(messrechner=argv):
                rechner = skript.Rechner(home=mess_home, lauf=lauf, langlauf=langlauf, umgebung=umgebung, kennung=KENNUNG, temp=[self.wurzel / "tmp"])
                aus = io.StringIO()
                self.assertEqual(skript.main(argv, rechner, aus, io.BytesIO(sendung)), 2)
                antwort = json.loads(aus.getvalue())
                self.assertEqual(antwort["grund"], "unterbefehl_unbekannt")
                self.assertNotIn("linux_pruefen", antwort["erlaubt"])
        self.assertEqual(gerufen, [])
        self.assertNotEqual(linux.MARKE, skript.MARKE)
        self.assertNotEqual(linux.ORDNER, skript.ORDNER)

    # k2
    def test_u3a_kopf_mit_befehl_abgewiesen(self):
        self.assertEqual(linux.KOPF_FELDER, ("zeitlimit_s", "archiv_bytes"))
        faelle = {"befehl": {"befehl": ["id"]}, "zeitlimit 0": {"zeitlimit_s": 0}, "zeitlimit 3601": {"zeitlimit_s": 3601},
                  "zeitlimit true": {"zeitlimit_s": True}, "archiv 0": {"archiv_bytes": 0}, "archiv true": {"archiv_bytes": True}}
        for fall, kopf in faelle.items():
            with self.subTest(fall):
                code, antwort = self.an_instanz(linux_sendung(self.archiv, **kopf))
                self.assertEqual((code, antwort["ergebnis"], antwort["grund"]), (2, "abgewiesen", "kopf_ungueltig"))
                self.nur_skript_bleibt()
        self.assertEqual(self.aufrufe, [])

    def test_u3a_sendung_abgewiesen(self):
        gueltig = linux_sendung(self.archiv)
        ausbruch = b"AUSBRUCH\n"
        faelle = {
            "kuerzer": (gueltig[:-1], "uebertragung_unvollstaendig"),
            "ein Byte mehr": (gueltig + b"x", "uebertragung_zu_viel"),
            "ohne Kommentar": (linux_sendung(tar_im_speicher([("code.py", b"x\n")], kommentar=None)), "archiv_ohne_commit"),
            "Kommentar ohne Commit": (linux_sendung(tar_im_speicher([("code.py", b"x\n")], kommentar="kein-commit")), "archiv_ohne_commit"),
            "kein Tar": (linux_sendung(bytes(range(1, 256)) * 8), "archiv_ungueltig"),
            "../": (linux_sendung(tar_im_speicher([("code.py", b"x\n"), ("../ausbruch.txt", ausbruch)])), "archiv_ungueltig"),
            "Verweis nach außen": (linux_sendung(tar_im_speicher([("x", "../../.."), ("x/ausbruch.txt", ausbruch)])), "archiv_ungueltig"),
            "python3 fehlt": (gueltig, "python3_fehlt"),
        }
        for fall, (sendung, grund) in faelle.items():
            with self.subTest(fall):
                self.python = None if grund == "python3_fehlt" else PYTHON_INSTANZ
                vorher = {p for p in self.wurzel.rglob("*") if not p.is_relative_to(self.arbeitsordner)}
                code, antwort = self.an_instanz(sendung)
                self.assertEqual((code, antwort["ergebnis"], antwort["grund"]), (2, "abgewiesen", grund))
                self.assertEqual(self.aufrufe, [])
                self.assertFalse(os.path.lexists(self.arbeitsordner / "lauf"))
                self.nur_skript_bleibt()
                self.assertEqual({p for p in self.wurzel.rglob("*") if not p.is_relative_to(self.arbeitsordner)}, vorher)
                self.assertEqual([p for p in self.wurzel.rglob("ausbruch.txt")], [])
        # Kein Abweisen: Einen absoluten Pfad packt `filter="data"` ohne führenden Schrägstrich unter lauf/quelle aus.
        self.python = PYTHON_INSTANZ
        ziel = self.wurzel / "absolut" / "ausbruch.txt"
        code, antwort = self.an_instanz(linux_sendung(tar_im_speicher([("code.py", b"x\n"), (str(ziel), ausbruch)])))
        self.assertEqual((code, antwort["ergebnis"]), (0, "gruen"))
        self.assertFalse(os.path.lexists(ziel.parent))
        [aufruf] = self.aufrufe
        self.assertIn(str(ziel).lstrip("/"), aufruf["dateien"])
        self.assertFalse(os.path.lexists(self.arbeitsordner / "lauf"))
        self.nur_skript_bleibt()

    # k7
    def test_u3a_nach_dem_lauf_bleibt_nur_das_skript(self):
        for code_naht, ergebnis, wert in ((0, "gruen", 0), (1, "rot", 1)):
            with self.subTest(ergebnis=ergebnis):
                self.exit = code_naht
                code, antwort = self.an_instanz(linux_sendung(self.archiv))
                self.assertEqual((code, antwort["ergebnis"], antwort["exit"]), (wert, ergebnis, code_naht))
                self.assertEqual(antwort["aufraeumen"], {"ergebnis": "gruen", "lauf_entfernt": True})
                self.nur_skript_bleibt()
        for ausnahme in (KeyboardInterrupt, SystemExit):
            with self.subTest(ausnahme=ausnahme.__name__):
                self.wirft = ausnahme()
                with self.assertRaises(ausnahme):
                    self.an_instanz(linux_sendung(self.archiv))
                self.assertFalse(os.path.lexists(self.arbeitsordner / "lauf"))
                self.nur_skript_bleibt()
        self.wirft = None
        zahl = len(self.aufrufe)
        sperre = os.open(self.arbeitsordner, os.O_RDONLY)
        self.addCleanup(os.close, sperre)
        fcntl.flock(sperre, fcntl.LOCK_EX | fcntl.LOCK_NB)
        code, antwort = self.an_instanz(linux_sendung(self.archiv))
        fcntl.flock(sperre, fcntl.LOCK_UN)
        self.assertEqual((code, antwort["grund"]), (2, "lauf_aktiv"))
        self.assertEqual(len(self.aufrufe), zahl)

    def kind(self, art):
        pids = self.wurzel / f"pids-{art}"
        return [sys.executable, "-c", KIND, str(pids), art], pids

    def echt_ausfuehren(self, argv, zeitlimit_s):
        return linux.pruefung_ausfuehren(argv, cwd=self.wurzel, env={"PATH": "/usr/bin:/bin"}, zeitlimit_s=zeitlimit_s, ausgabe=self.wurzel / "ausgabe.txt")

    def gruppe_beendet(self, pids):
        """Kind und Enkelkind leben nicht mehr. Das Enkelkind sammelt erst launchd bzw. init ein: Prüfung mit Frist."""
        self.assertTrue(pids.is_file(), "das Kind hat seine PIDs nicht geschrieben")
        kennungen = [int(t) for t in pids.read_text(encoding="utf-8").split()]
        self.assertEqual(len(kennungen), 2)
        frist = time.monotonic() + 5
        while any(lebt(p) for p in kennungen) and time.monotonic() < frist:
            time.sleep(0.05)
        self.assertEqual([p for p in kennungen if lebt(p)], [])

    def test_u3a_zeitlimit_beendet_die_prozessgruppe(self):
        with self.subTest("a: Zeitlimit"):
            argv, pids = self.kind("bleibt")
            beginn = time.monotonic()
            self.assertIsNone(self.echt_ausfuehren(argv, 1))
            self.assertLess(time.monotonic() - beginn, 10)
            self.gruppe_beendet(pids)
        with self.subTest("b: Abbruch während des Wartens"):
            argv, pids = self.kind("bleibt")
            frist = time.monotonic() + 5

            def wecker(_nummer, _rahmen):
                if not pids.is_file() and time.monotonic() < frist:  # erst, wenn das Kind seine PIDs geschrieben hat
                    signal.setitimer(signal.ITIMER_REAL, 0.05)
                    return
                raise SystemExit(142)

            alt = signal.signal(signal.SIGALRM, wecker)
            try:
                signal.setitimer(signal.ITIMER_REAL, 0.5)
                beginn = time.monotonic()
                with self.assertRaises(SystemExit):
                    self.echt_ausfuehren(argv, 30)
                self.assertLess(time.monotonic() - beginn, 10)
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
                signal.signal(signal.SIGALRM, alt)
            self.gruppe_beendet(pids)
        with self.subTest("c: normales Ende"):
            argv, pids = self.kind("endet")
            self.assertEqual(self.echt_ausfuehren(argv, 30), 3)
            self.gruppe_beendet(pids)
        with self.subTest("d: fehlendes Programm"):
            with self.assertRaises(linux.Abgewiesen) as fehler:
                self.echt_ausfuehren([str(self.wurzel / "fehlt")], 5)
            self.assertEqual(str(fehler.exception), "pruefbefehl_nicht_startbar")

    # k8
    def test_u3a_herzschlag_waehrend_des_laufs(self):
        self.assertEqual(linux.HERZSCHLAG, fern_lauf.pruefskript().messrechner.HERZSCHLAG)
        faeden = []

        def langsam():
            faeden.append([t.name for t in threading.enumerate()])
            time.sleep(0.3)

        self.waehrend = langsam
        herz = Herz()
        with mock.patch.object(linux, "HERZSCHLAG_TAKT_S", 0.05):
            mit, _ = self.an_instanz(linux_sendung(self.archiv), herz=herz)
            ohne, _ = self.an_instanz(linux_sendung(self.archiv))
        self.assertEqual((mit, ohne), (0, 0))
        self.assertGreaterEqual(herz.zeilen().count(linux.HERZSCHLAG.encode()), 2)
        self.assertIn(linux.Puls.NAME, faeden[0])
        self.assertNotIn(linux.Puls.NAME, faeden[1])

    # U3F k3, k4
    def test_u3f_ende_lesen_fifo_blockiert_nicht(self):
        fifo = self.wurzel / "fifo" / "ausgabe.txt"
        fifo.parent.mkdir()
        os.mkfifo(fifo)  # ohne Schreiber: ein blockierendes open kehrte nie zurück
        lang = self.wurzel / "lang.txt"
        lang.write_bytes(b"a" * linux.AUSGABE_ENDE_MAX + b"ENDE")
        kurz = self.wurzel / "kurz.txt"
        kurz.write_text(GRUEN, encoding="utf-8")
        verweis = self.wurzel / "verweis.txt"
        verweis.symlink_to(kurz)
        geoeffnet, geschlossen = [], []
        echt_open, echt_close = os.open, os.close

        def oeffnen(*args, **kw):
            fd = echt_open(*args, **kw)
            geoeffnet.append(fd)
            return fd

        def schliessen(fd):
            geschlossen.append(fd)
            echt_close(fd)

        def zu_lange(_nummer, _rahmen):
            raise TimeoutError("_ende_lesen blockiert an der FIFO")

        alt = signal.signal(signal.SIGALRM, zu_lange)
        try:
            signal.setitimer(signal.ITIMER_REAL, 2)
            beginn = time.monotonic()
            with mock.patch.object(linux.os, "open", oeffnen), mock.patch.object(linux.os, "close", schliessen):
                aus_fifo = linux._ende_lesen(fifo)
            dauer = time.monotonic() - beginn
            signal.setitimer(signal.ITIMER_REAL, 0)
            with mock.patch.object(linux.os, "open", oeffnen), mock.patch.object(linux.os, "close", schliessen):
                gelesen = {name: linux._ende_lesen(pfad) for name, pfad in (("lang", lang), ("kurz", kurz), ("verweis", verweis),
                                                                             ("ordner", self.wurzel / "fifo"), ("fehlt", self.wurzel / "fehlt"))}
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, alt)
        self.assertEqual(aus_fifo, "")
        self.assertLess(dauer, 2)
        # Gegenprobe: eine reguläre Datei wird wie bisher gelesen (die letzten AUSGABE_ENDE_MAX Bytes), alles andere ergibt "".
        self.assertEqual(gelesen["lang"], ("a" * linux.AUSGABE_ENDE_MAX + "ENDE")[-linux.AUSGABE_ENDE_MAX:])
        self.assertEqual(len(gelesen["lang"]), linux.AUSGABE_ENDE_MAX)
        self.assertEqual(gelesen["kurz"], GRUEN)
        self.assertEqual((gelesen["verweis"], gelesen["ordner"], gelesen["fehlt"]), ("", "", ""))
        # FIFO, lange und kurze Datei, Ordner: je ein fd, und jeder wird geschlossen (Verweis und fehlende Datei öffnen nicht)
        self.assertEqual(len(geoeffnet), 4)
        self.assertEqual(geschlossen, geoeffnet)


class LinuxPruefung(LinuxInstanz, unittest.TestCase):
    """U3a: die Seite des Macs (`fern_lauf.linux_pruefen`) gegen das echte Skript der Instanz."""

    def setUp(self):
        self.instanz_anlegen()
        self.repo = self.wurzel / "repo"
        (self.repo / "plattformen" / "linux_rest").mkdir(parents=True)
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "code.py").write_text("print('commit')\n", encoding="utf-8")
        (self.repo / "plattformen" / "linux_rest" / "linux_rest_lauf.py").write_text("# Sammler\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "neu")
        self.commit = git(self.repo, "rev-parse", "HEAD")
        for pfad, inhalt in (("repo/laufzeit/firma.db", GEHEIM[0]), ("repo/uncommittet.txt", GEHEIM[2]), ("id_ed25519", GEHEIM[1])):
            (self.wurzel / pfad).parent.mkdir(parents=True, exist_ok=True)
            (self.wurzel / pfad).write_text(inhalt, encoding="utf-8")
        self.umgebung = {"SSH_ORIGINAL_COMMAND": linux.UNTERBEFEHL, "WSL_INTEROP": "/run/WSL/1_interop", "WSLENV": "GEHEIM", "COASE_TEST_TOKEN": GEHEIM[5]}
        self.ssh, self.protokoll, self.reihenfolge, self.archiviert = [], [], [], []
        self.verfaelschen = lambda antwort: antwort
        self.modell = {"linux_pruefort": [self.instanz_eintrag()]}

    def instanz_eintrag(self, **felder):
        return {"kennung": LINUX_KENNUNG, "host_schluessel": HOSTKEY, "host_fingerprint": fern_lauf.pruefskript().fingerprint(HOSTKEY),
                "adresse": "linuxpruef@instanz", "schluesseldatei": str(self.wurzel / "id_ed25519"), **felder}

    def runner(self, argv, **kw):
        sendung = kw["stdin"].read()
        self.ssh.append((argv, sendung, kw.get("env")))
        self.reihenfolge.append("ssh")
        aus = io.StringIO()
        code = linux.main(["ssh"], self.instanz(), aus, io.BytesIO(sendung))
        antwort = self.verfaelschen(json.loads(aus.getvalue()))
        return subprocess.CompletedProcess(argv, code, json.dumps(antwort), "")

    def protokollieren(self, daten):
        self.protokoll.append(daten)
        self.reihenfolge.append("protokoll")

    def archivieren(self, ziel):
        self.archiviert.append(ziel)
        prueflauf._archiv(self.repo, self.commit, ziel)

    def pruefen(self, **kw):
        werte = {"modell": self.modell, "kennung": LINUX_KENNUNG, "commit": self.commit, "zeitlimit_s": 60, "archivieren": self.archivieren,
                 "protokollieren": self.protokollieren, "runner": self.runner, **kw}
        werte["modell"] = schalter_ein(werte["modell"])  # U3bb (Runde 3): der Weg bei eingeschaltetem Schalter
        return fern_lauf.linux_pruefen(**werte)

    def baum(self):
        return sorted(git(self.repo, "ls-tree", "-r", "--name-only", self.commit).split("\n"))

    def ohne_urteil(self, ergebnis, grund):
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("fehler", grund))
        self.assertEqual((ergebnis["tests"], ergebnis["uebersprungen"], ergebnis["kernel"], ergebnis["python"], ergebnis["ausgabe"], ergebnis["rueckmeldung"]),
                         (0, 0, "", "", "", {}))

    # k2
    def test_u3a_nur_fester_befehl(self):
        self.assertEqual([n for n in inspect.signature(fern_lauf.linux_pruefen).parameters if "befehl" in n], [])
        ergebnis = self.pruefen()
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("gruen", ""))
        [(_, sendung, _)] = self.ssh
        self.assertEqual(sorted(json.loads(sendung.partition(b"\n")[0])), sorted(linux.KOPF_FELDER))
        [aufruf] = self.aufrufe
        self.assertEqual(aufruf["argv"], ["python3", "-m", "unittest", "discover", "-s", "plattformen/linux_rest", "-t", "plattformen/linux_rest", "-p",
                                          "linux_rest_lauf.py"])
        lauf = self.arbeitsordner / "lauf"
        self.assertEqual(aufruf["cwd"], lauf / "quelle")
        self.assertEqual(aufruf["dateien"], self.baum())  # kein .git, kein laufzeit/, nichts Uncommittetes
        self.assertEqual(aufruf["zeitlimit_s"], 60)
        umgebung = aufruf["env"]
        self.assertEqual(sorted(umgebung), LINUX_UMGEBUNG)
        self.assertEqual(umgebung["PATH"], pruefumgebung.PFAD)
        self.assertEqual(linux.PFAD, pruefumgebung.PFAD)
        for name in ("HOME", "TMPDIR"):
            self.assertTrue(Path(umgebung[name]).is_relative_to(lauf), (name, umgebung[name]))
        self.assertEqual((umgebung["LANG"], umgebung["PYTHONDONTWRITEBYTECODE"]), ("C.UTF-8", "1"))
        self.assertTrue({"WSL_INTEROP", "WSLENV", "COASE_TEST_TOKEN"} <= set(self.umgebung))
        self.assertNotIn(GEHEIM[5], json.dumps(umgebung))

    # k3
    def test_u3a_uebersprung_rot(self):
        faelle = [("Ran 3 tests in 0.1s\n\nOK (skipped=1)\n", 0, "rot", "tests_uebersprungen", 3, 1),
                  ("Ran 0 tests in 0.000s\n\nNO TESTS RAN\n", 5, "rot", "keine_tests", 0, 0),
                  ("Ran 0 tests in 0.000s\n\nOK\n", 0, "rot", "keine_tests", 0, 0),
                  ("Ran 2 tests in 0.1s\n\nFAILED (failures=1)\n", 1, "rot", "exit 1", 2, 0),
                  (GRUEN, 3, "rot", "exit 3", 2, 0),
                  (GRUEN, 127, "rot", "exit 127", 2, 0),
                  ("ohne Summe\n", 0, "rot", "tests_ohne_summe", 0, 0),
                  (GRUEN, 0, "gruen", "", 2, 0)]
        for ausgabe, code, ergebnis, grund, tests, uebersprungen in faelle:
            with self.subTest(ausgabe=ausgabe, exit=code):
                self.ausgabe, self.exit = ausgabe, code
                gemeldet = self.pruefen()
                self.assertEqual((gemeldet["ergebnis"], gemeldet["grund"], gemeldet["tests"], gemeldet["uebersprungen"]),
                                 (ergebnis, grund, tests, uebersprungen))
                self.assertEqual(gemeldet["ausgabe"], ausgabe)
        self.assertEqual((gemeldet["kernel"], gemeldet["python"]), (OSRELEASE, PYTHON_INSTANZ))
        self.assertEqual((gemeldet["rueckmeldung"]["commit"], gemeldet["rueckmeldung"]["rechner"]), (self.commit, LINUX_KENNUNG))
        self.assertTrue(gemeldet["rueckmeldung"]["gestartet"])

    def test_u3a_zeitlimit_ist_fehler(self):
        self.exit = None
        self.ohne_urteil(self.pruefen(), "zeitlimit")
        self.exit, self.wirft = 0, linux.Abgewiesen("pruefbefehl_nicht_startbar")
        ergebnis = self.pruefen()
        self.ohne_urteil(ergebnis, "fern_abgewiesen")
        self.assertEqual(ergebnis["fern_grund"], "pruefbefehl_nicht_startbar")
        self.wirft, self.python = None, None
        ergebnis = self.pruefen()
        self.ohne_urteil(ergebnis, "fern_abgewiesen")
        self.assertEqual(ergebnis["fern_grund"], "python3_fehlt")

    # k4
    def test_u3a_nur_kopf_und_archiv_gehen_hinueber(self):
        os.environ["COASE_TEST_TOKEN"] = GEHEIM[5]
        self.addCleanup(os.environ.pop, "COASE_TEST_TOKEN")
        ergebnis = self.pruefen()
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("gruen", ""))
        [(argv, sendung, umgebung)] = self.ssh  # genau eine Sitzung
        kopfzeile, _, rest = sendung.partition(b"\n")
        kopf = json.loads(kopfzeile)
        self.assertEqual(len(rest), kopf["archiv_bytes"])  # nach der Kopfzeile nur das Archiv, kein Image
        with tarfile.open(fileobj=io.BytesIO(rest), mode="r:") as tar:
            self.assertEqual(tar.pax_headers["comment"], self.commit)
            self.assertEqual(sorted(m.name for m in tar.getmembers() if m.isfile()), self.baum())
        for geheim in GEHEIM:
            self.assertNotIn(geheim.encode(), sendung)
            self.assertNotIn(geheim, " ".join(argv))
        self.assertEqual(argv[-2:], ["linuxpruef@instanz", "linux_pruefen"])
        self.assertEqual(argv[:3], ["ssh", "-F", "/dev/null"])
        for option in ("IdentityAgent=none", "ForwardAgent=no", "ForwardX11=no", "ClearAllForwardings=yes", "StrictHostKeyChecking=yes"):
            self.assertIn(option, argv)
        self.assertEqual(sorted(umgebung), ["PATH"])
        self.assertEqual(self.reihenfolge, ["protokoll", "ssh"])
        [eintrag] = self.protokoll
        self.assertEqual((eintrag["rechner"], eintrag["commit"], eintrag["befehl_ssh"], eintrag["pruefbefehl"]),
                         (LINUX_KENNUNG, self.commit, "linux_pruefen", LINUX_BEFEHL))
        self.assertEqual([t["art"] for t in eintrag["teile"]], ["kopf", "archiv"])
        self.assertEqual(eintrag["bytes_gesamt"], len(sendung))
        ab = 0
        for teil in eintrag["teile"]:
            self.assertEqual(hashlib.sha256(sendung[ab:ab + teil["bytes"]]).hexdigest(), teil["sha256"])
            ab += teil["bytes"]
        self.assertEqual(ab, len(sendung))

    def test_u3a_abweichende_rueckmeldung_zaehlt_nicht(self):
        def setzen(**werte):
            return lambda antwort: {**antwort, **werte}

        def ohne(feld):
            return lambda antwort: {k: v for k, v in antwort.items() if k != feld}

        faelle = [("rechner_unbekannt", setzen(rechner="ANDERER")), ("skript_pruefsumme_falsch", setzen(skript_sha256="0" * 64)),
                  ("commit_abweichend", setzen(commit="0" * 40)), ("uebertragung_abweichend", setzen(empfangen={})),
                  ("laufreste", setzen(aufraeumen={"ergebnis": "rot", "lauf_entfernt": False})),
                  *[("rueckmeldung_feld_fehlt", ohne(feld)) for feld in fern_lauf.LINUX_ANTWORT_FELDER],
                  *[("rueckmeldung_ungueltig", setzen(**falsch)) for falsch in (
                      {"exit": "0"}, {"exit": True}, {"exit": 0.0}, {"zeitlimit": 0}, {"ausgabe_ende": None}, {"ausgabe_ende": ["Ran 2 tests"]},
                      {"kernel": None}, {"python": None}, {"rechner": 1}, {"aufraeumen": ["gruen"]}, {"aufraeumen": "gruen"}, {"empfangen": []},
                      {"exit": None, "zeitlimit": False})],
                  ("fern_abgewiesen", setzen(ergebnis="abgewiesen", grund="kopf_ungueltig")),
                  ("fern_abgewiesen", setzen(ergebnis="abgewiesen", grund=["liste"]))]
        self.assertEqual(len(fern_lauf.LINUX_ANTWORT_FELDER), 10)
        for nummer, (grund, aendern) in enumerate(faelle):
            with self.subTest(nummer=nummer, grund=grund):
                self.verfaelschen = aendern
                ergebnis = self.pruefen()
                self.ohne_urteil(ergebnis, grund)
                if grund == "fern_abgewiesen":
                    self.assertEqual(ergebnis["fern_grund"], "kopf_ungueltig" if nummer == len(faelle) - 2 else "")

    def test_u3a_mac_seite_weist_ab(self):
        def ssh_runner(fertig=None, wirft=None):
            def runner(argv, **kw):
                self.ssh.append((argv, kw["stdin"].read(), kw.get("env")))
                if wirft:
                    raise wirft
                return fertig
            return runner

        laufzeit_commit = None
        faelle = [("zeitlimit_ungueltig", {"zeitlimit_s": 0}, False, False), ("zeitlimit_ungueltig", {"zeitlimit_s": True}, False, False),
                  ("zeitlimit_ungueltig", {"zeitlimit_s": linux.ZEITLIMIT_MAX_S + 1}, False, False),
                  ("adresse_ungueltig", {"modell": {"linux_pruefort": [self.instanz_eintrag(adresse="linuxpruef@instanz;id")]}}, False, False),
                  ("archiv_unzulaessig", "laufzeit", True, False),
                  ("stop", {"abbruch": lambda: "stop"}, True, False), ("abgeloest", {"abbruch": lambda: "abgeloest"}, True, False),
                  ("abgeloest", {"beginn": lambda gestartet: False}, True, False),
                  ("fern_zeitlimit", {"runner": ssh_runner(wirft=subprocess.TimeoutExpired(["ssh"], 1))}, True, True),
                  ("host_schluessel_abweichend", {"runner": ssh_runner(subprocess.CompletedProcess(["ssh"], 255, "", "Host key verification failed.\n"))},
                   True, True),
                  ("rechner_nicht_erreichbar", {"runner": ssh_runner(subprocess.CompletedProcess(["ssh"], 0, "kein json", ""))}, True, True)]
        for grund, kw, archiviert, sitzung in faelle:
            with self.subTest(grund=grund, kw=kw):
                self.ssh.clear()
                self.archiviert.clear()
                self.protokoll.clear()
                if kw == "laufzeit":
                    if laufzeit_commit is None:
                        git(self.repo, "add", "-f", "laufzeit/firma.db")
                        git(self.repo, "commit", "-q", "-m", "laufzeit")
                        laufzeit_commit = git(self.repo, "rev-parse", "HEAD")
                    alt, self.commit = self.commit, laufzeit_commit
                    try:
                        ergebnis = self.pruefen()
                    finally:
                        self.commit = alt
                else:
                    ergebnis = self.pruefen(**kw)
                self.ohne_urteil(ergebnis, grund)
                self.assertEqual(bool(self.archiviert), archiviert)
                self.assertEqual(len(self.ssh), 1 if sitzung else 0)
                if not sitzung and grund in ("abgeloest", "stop", "archiv_unzulaessig", "zeitlimit_ungueltig", "adresse_ungueltig"):
                    self.assertEqual(self.protokoll, [])
        self.assertEqual(self.aufrufe, [])
        # Jeder Grund aus den Fehlerfällen von k2 (über fern_abgewiesen), k3, k4, k5 und diesem Test außer zeitlimit, stop und abgeloest ist ohne Urteil.
        erwartet = ["fern_abgewiesen", "rueckmeldung_feld_fehlt", "rueckmeldung_ungueltig", "rechner_unbekannt", "skript_pruefsumme_falsch", "commit_abweichend",
                    "uebertragung_abweichend", "laufreste", "zeitlimit_ungueltig", "adresse_ungueltig", "archiv_unzulaessig", "fern_zeitlimit",
                    "host_schluessel_abweichend", "rechner_nicht_erreichbar", "linux_pruefort_aus", "host_schluessel_fehlt", "rechner_nicht_im_modell",
                    "linux_pruefort_unvollstaendig", "host_schluessel_ungueltig"]
        self.assertEqual([g for g in erwartet if g not in fern_lauf.LINUX_OHNE_ERGEBNIS], [])
        for grund in ("zeitlimit", "stop", "abgeloest"):
            self.assertNotIn(grund, fern_lauf.LINUX_OHNE_ERGEBNIS)
        self.assertIn("abgeloest", messlauf.OHNE_ERGEBNIS)
        self.assertNotIn("rueckmeldung_ungueltig", fern_lauf.OHNE_ERGEBNIS)  # OHNE_ERGEBNIS bleibt unverändert

    # U3F k1, k2
    def test_u3f_host_schluessel_ungueltig_ohne_urteil(self):
        schluessel = "ssh-ed25519 AAAAA"  # passt auf messrechner.OEFFENTLICH, ist aber kein gültiges base64
        ssh_pruefen = fern_lauf.pruefskript()
        self.assertRegex(schluessel, "^" + ssh_pruefen.messrechner.OEFFENTLICH + "$")
        with self.assertRaises(ssh_pruefen.Abgewiesen) as fehler:
            ssh_pruefen.fingerprint(schluessel)
        self.assertEqual(str(fehler.exception), "host_schluessel_ungueltig")
        gerufen = []

        def naht(art):
            def merken(*_, **__):
                gerufen.append(art)
            return merken

        eintrag = self.instanz_eintrag(host_schluessel=schluessel, host_fingerprint="SHA256:" + "A" * 43)
        ergebnis = self.pruefen(modell={"linux_pruefort": [eintrag]}, runner=naht("runner"), sitzung=naht("sitzung"))
        self.ohne_urteil(ergebnis, "host_schluessel_ungueltig")
        self.assertIn("host_schluessel_ungueltig", fern_lauf.LINUX_OHNE_ERGEBNIS)
        self.assertEqual((gerufen, self.ssh, self.protokoll, self.archiviert, self.aufrufe), ([], [], [], [], []))

    # k5
    def test_u3a_ohne_linux_pruefort_keine_verbindung(self):
        gerufen = []

        def merken(art):
            def naht(*_, **__):
                gerufen.append(art)
            return naht

        for modell in ({}, {"linux_pruefort": []}, {"linux_pruefort": ""}, {"messrechner": self.modell["linux_pruefort"]}):
            with self.subTest(modell=modell):
                ergebnis = fern_lauf.linux_pruefen(modell, LINUX_KENNUNG, self.commit, 60, merken("archivieren"), merken("protokollieren"),
                                                   runner=merken("runner"), sitzung=merken("sitzung"))
                self.ohne_urteil(ergebnis, "linux_pruefort_aus")
        self.assertEqual(gerufen, [])
        ohne_schluessel = {k: v for k, v in self.instanz_eintrag().items() if k != "host_schluessel"}
        ohne_datei = {k: v for k, v in self.instanz_eintrag().items() if k != "schluesseldatei"}
        for grund, eintraege, kennung in (("host_schluessel_fehlt", [ohne_schluessel], LINUX_KENNUNG),
                                          ("rechner_nicht_im_modell", [self.instanz_eintrag()], "ANDERE-1"),
                                          ("linux_pruefort_unvollstaendig", [ohne_datei], LINUX_KENNUNG),
                                          ("linux_pruefort_unvollstaendig", [self.instanz_eintrag(schluesseldatei=" ")], LINUX_KENNUNG)):
            with self.subTest(grund=grund):
                self.ohne_urteil(self.pruefen(modell={"linux_pruefort": eintraege}, kennung=kennung), grund)
        self.assertEqual((self.ssh, self.protokoll, self.archiviert), ([], [], []))
        # Das echte Modell: org-linux und eine gültige Liste kommen zusammen (U3bb trägt beides ein; vorher fehlte beides).
        daten = modell_abschnitte.laden(fern_lauf.HIER.parent / "model")
        org_linux = [p for p in daten["pruefungen"] if p["id"] == "org-linux"]
        if not org_linux:
            self.assertNotIn("linux_pruefort", daten)
        self.assertEqual(len(org_linux), 1, "U3bb: org-linux im Modell")
        liste = daten.get("linux_pruefort")
        self.assertIsInstance(liste, list)
        self.assertTrue(liste)
        for eintrag in liste:
            for feld in ("kennung", "host_schluessel", "host_fingerprint", "adresse", "schluesseldatei"):
                self.assertTrue(isinstance(eintrag.get(feld), str) and eintrag[feld].strip(), (eintrag.get("kennung"), feld))
            fern_lauf.pruefskript().eintrag({"messrechner": liste}, eintrag["kennung"])
            fern_lauf.linux_port(eintrag)  # U3bb: ein Port im Eintrag ist gültig


# --- U3ba: getrennte Konten auf der Testinstanz, SSH-Nachweis ----------------------------------------------------------------------------------------
# Der getrennte Aufbau ist nachgestellt: Arbeitsordner `wurzel/opt/ORDNER` mit dem Skript, Laufordner `wurzel/laufhome/LAUFORDNER` (0700). `konto` und
# `veraenderbar` sind Nähte, `alle_beenden` ist ein Merker. Kein Test ruft `os.kill(-1, …)`, `os.execv`, `pwd` des Rechners, sudo oder ssh echt; wo der Code
# sie erreicht, sind sie ersetzt. Kein Test setzt root oder ein bestimmtes Konto voraus.


class Konto:
    """Ein Eintrag wie aus `pwd` (nur die gelesenen Felder)."""

    def __init__(self, name, verzeichnis="/"):
        self.pw_name, self.pw_dir = name, verzeichnis


class LinuxGetrennt(LinuxInstanz):
    """Der getrennte Aufbau der Instanz (für LinuxKonten und LinuxNachweis)."""

    def getrennt_anlegen(self):
        self.instanz_anlegen()
        self.opt = self.wurzel / "opt" / linux.ORDNER
        self.opt.mkdir(parents=True)
        (self.opt / linux.SKRIPT).write_text("# Skript\n", encoding="utf-8")
        self.laufordner = self.wurzel / "laufhome" / linux.LAUFORDNER
        self.laufordner.mkdir(parents=True)
        self.laufordner.chmod(0o700)
        self.lauf_konto, self.veraenderbare, self.beendet = linux.LAUFKONTO, set(), []
        self.archiv = tar_im_speicher([("code.py", b"print('commit')\n"), ("plattformen/linux_rest/linux_rest_lauf.py", b"# Sammler\n")])

    def beenden(self):
        self.beendet.append({"lauf_besteht": os.path.lexists(self.laufordner / linux.LAUF), "aufrufe": len(self.aufrufe)})

    def lauf_rechner(self, **anders):
        werte = {"home": self.wurzel / "laufhome", "umgebung": {}, "osrelease": self.osrelease, "kennung": LINUX_KENNUNG, "ausfuehren": self.ausfuehren,
                 "finden": lambda name: self.python, "arbeitsordner": self.opt, "laufordner": self.laufordner, "getrennt": True,
                 "konto": lambda: self.lauf_konto, "veraenderbar": lambda pfad: Path(pfad) in self.veraenderbare, "alle_beenden": self.beenden, **anders}
        return linux.Rechner(**werte)

    def am_lauf(self, sendung, rechner=None):
        aus, ein = io.StringIO(), io.BytesIO(sendung)
        code = linux.main([linux.UNTERBEFEHL], rechner or self.lauf_rechner(), aus, ein)
        return code, json.loads(aus.getvalue()), ein

    def nur_skript_im_opt(self):
        self.assertEqual(os.listdir(self.opt), [linux.SKRIPT])

    def laufordner_leer(self):
        self.assertEqual(os.listdir(self.laufordner), [])


class LinuxKonten(LinuxGetrennt, unittest.TestCase):
    """U3ba: die Instanz mit getrenntem SSH-Konto und Laufkonto."""

    def setUp(self):
        self.getrennt_anlegen()

    # k1
    def test_u3ba_betrieb_konstanten(self):
        self.assertEqual(linux.INSTALLATION, "/opt/" + linux.ORDNER)
        self.assertNotEqual(linux.SSH_KONTO, linux.LAUFKONTO)
        for konto in (linux.SSH_KONTO, linux.LAUFKONTO):
            self.assertRegex(konto, r"^[a-z_][a-z0-9_-]*$")
            self.assertTrue(fern_lauf.pruefskript().ADRESSE.fullmatch(konto + "@instanz"))
        self.assertEqual((linux.PYTHON, linux.SUDO), ("/usr/local/bin/python3", "/usr/bin/sudo"))
        self.assertEqual(linux.BEFEHL, "/usr/local/bin/python3 -I /opt/coase-linuxpruefung/linux_pruefort.py ssh")
        self.assertEqual(linux.WECHSEL, ("/usr/bin/sudo", "-n", "-u", "coase-linuxlauf", "--", "/usr/local/bin/python3", "-I",
                                         "/opt/coase-linuxpruefung/linux_pruefort.py", "linux_pruefen"))
        self.assertEqual(linux.SUDO_REGEL, "konto-beispiel-1 ALL=(coase-linuxlauf) NOPASSWD: /usr/local/bin/python3 -I "
                                           "/opt/coase-linuxpruefung/linux_pruefort.py linux_pruefen")
        self.assertTrue(linux.OPTIONEN.startswith(f'command="{linux.BEFEHL}",'))
        for option in ("no-pty", "no-agent-forwarding", "no-port-forwarding", "no-X11-forwarding", "no-user-rc"):
            self.assertIn(option, linux.OPTIONEN.split(","))
        for name in ("INSTALLATION", "SSH_KONTO", "LAUFKONTO", "LAUFORDNER", "PYTHON", "SUDO", "BEFEHL", "OPTIONEN", "WECHSEL", "SUDO_REGEL"):
            wert = " ".join(getattr(linux, name)) if name == "WECHSEL" else getattr(linux, name)
            for verboten in ("~", "/home/", "/Users/"):
                self.assertNotIn(verboten, wert, name)
        self.assertEqual(linux.UNTERBEFEHLE, ("linux_pruefen",))
        self.assertEqual(linux.KOPF_FELDER, ("zeitlimit_s", "archiv_bytes"))
        self.assertEqual(linux.PRUEFBEFEHL, tuple(LINUX_BEFEHL))

    def ssh_rechner(self, wechsel, konto=linux.SSH_KONTO):
        self.ssh_ausgefuehrt = []
        return linux.Rechner(home=self.wurzel / "sshhome", umgebung=self.umgebung, osrelease=self.osrelease, kennung=LINUX_KENNUNG,
                             ausfuehren=lambda *a, **kw: self.ssh_ausgefuehrt.append(a), finden=lambda name: self.python, wechsel=wechsel,
                             konto=lambda: konto)

    # k2
    def test_u3ba_ssh_konto_reicht_nur_weiter(self):
        gerufen = []

        def merken(*_):
            gerufen.append(True)
            return 7

        sendung = linux_sendung(self.archiv)
        for wunsch in ("id", "linux_pruefen; id", "linux_pruefen ", "messen", ""):
            with self.subTest(wunsch=wunsch):
                self.umgebung = {"SSH_ORIGINAL_COMMAND": wunsch}
                aus = io.StringIO()
                code = linux.main(["ssh"], self.ssh_rechner(merken), aus, io.BytesIO(sendung))
                antwort = json.loads(aus.getvalue())
                self.assertEqual((code, antwort["grund"], antwort["erlaubt"]), (2, "unterbefehl_unbekannt", ["linux_pruefen"]))
        self.assertEqual(gerufen, [])
        self.umgebung = {"SSH_ORIGINAL_COMMAND": linux.UNTERBEFEHL}
        # Die Naht kehrt zurück: main gibt ihren Wert zurück und schreibt selbst nichts.
        aus, ein = io.StringIO(), io.BytesIO(sendung)
        self.assertEqual(linux.main(["ssh"], self.ssh_rechner(merken), aus, ein), 7)
        self.assertEqual((gerufen, aus.getvalue(), ein.tell()), ([True], "", 0))
        # Der ganze Weg: die Naht startet den Lauf-Rechner mit derselben Ein- und Ausgabe.
        gesehen = []
        aus, ein = io.StringIO(), io.BytesIO(sendung)

        def wechsel():
            gesehen.append((ein.tell(), aus.getvalue()))
            return linux.main([linux.UNTERBEFEHL], self.lauf_rechner(), aus, ein)

        self.assertEqual(linux.main(["ssh"], self.ssh_rechner(wechsel), aus, ein), 0)
        self.assertEqual(gesehen, [(0, "")])
        self.assertEqual(json.loads(aus.getvalue())["ergebnis"], "gruen")
        self.assertEqual((len(self.aufrufe), self.ssh_ausgefuehrt), (1, []))
        for konto in (linux.LAUFKONTO, ""):
            with self.subTest(konto=konto):
                gerufen.clear()
                aus = io.StringIO()
                code = linux.main(["ssh"], self.ssh_rechner(merken, konto=konto), aus, io.BytesIO(sendung))
                self.assertEqual((code, json.loads(aus.getvalue())["grund"]), (2, "konten_nicht_getrennt"))
                self.assertEqual(gerufen, [])

        def kaputt():
            raise PermissionError("sudo")

        aus = io.StringIO()
        code = linux.main(["ssh"], self.ssh_rechner(kaputt), aus, io.BytesIO(sendung))
        self.assertEqual((code, json.loads(aus.getvalue())["grund"]), (2, "laufkonto_nicht_erreichbar"))
        self.assertEqual(len(self.aufrufe), 1)

    def abgewiesen_ohne_lauf(self, grund, rechner=None):
        code, antwort, ein = self.am_lauf(linux_sendung(self.archiv), rechner)
        self.assertEqual((code, antwort["ergebnis"], antwort["grund"]), (2, "abgewiesen", grund))
        self.assertEqual((self.aufrufe, self.beendet, ein.tell()), ([], [], 0))

    # k3
    def test_u3ba_trennung_vor_jedem_lauf(self):
        for konto in (linux.SSH_KONTO, ""):
            with self.subTest(konto=konto):
                self.lauf_konto = konto
                self.abgewiesen_ohne_lauf("konten_nicht_getrennt")
        self.lauf_konto = linux.LAUFKONTO
        verweis = self.wurzel / "verweis-opt"
        verweis.symlink_to(self.opt)
        for fall, ordner in (("Verweis", verweis), ("fehlt", self.wurzel / "fehlt")):
            with self.subTest(arbeitsordner=fall):
                self.abgewiesen_ohne_lauf("arbeitsordner_fehlt", self.lauf_rechner(arbeitsordner=ordner))
        for fall, pfad in (("Arbeitsordner", self.opt), ("Elternordner", self.opt.parent), ("Wurzel", Path("/"))):
            with self.subTest(veraenderbar=fall):
                self.veraenderbare = {pfad}
                self.abgewiesen_ohne_lauf("arbeitsordner_veraenderbar")
        skript, weg = self.opt / linux.SKRIPT, self.wurzel / "skript-weg"
        self.veraenderbare = set()
        os.replace(skript, weg)
        try:
            with self.subTest(skript="fehlt"):
                self.abgewiesen_ohne_lauf("skript_fehlt")
            skript.symlink_to(weg)
            with self.subTest(skript="Verweis"):
                self.abgewiesen_ohne_lauf("skript_fehlt")
            skript.unlink()
        finally:
            os.replace(weg, skript)
        with self.subTest(veraenderbar="Skript"):
            self.veraenderbare = {skript}
            self.abgewiesen_ohne_lauf("skript_veraenderbar")
        self.veraenderbare = set()
        anderer = self.wurzel / "anderer-lauf"
        anderer.mkdir(mode=0o700)
        verweis_lauf = self.wurzel / "laufhome" / "verweis-lauf"
        verweis_lauf.symlink_to(anderer)
        for fall, laufordner in (("fehlt", self.wurzel / "laufhome" / "fehlt"), ("Verweis", verweis_lauf)):
            with self.subTest(laufordner=fall):
                self.abgewiesen_ohne_lauf("laufordner_ungueltig", self.lauf_rechner(laufordner=laufordner))
        self.laufordner.chmod(0o750)
        try:
            with self.subTest(laufordner="0750"):
                self.abgewiesen_ohne_lauf("laufordner_ungueltig")
        finally:
            self.laufordner.chmod(0o700)
        self.opt.chmod(0o700)
        try:
            with self.subTest(laufordner="im Arbeitsordner"):
                self.abgewiesen_ohne_lauf("laufordner_ungueltig", self.lauf_rechner(laufordner=self.opt))
        finally:
            self.opt.chmod(0o755)
        self.assertEqual(os.listdir(anderer), [])
        self.laufordner_leer()
        self.nur_skript_im_opt()
        # Gegenprobe: derselbe Aufbau ohne Befund läuft
        code, antwort, _ = self.am_lauf(linux_sendung(self.archiv))
        self.assertEqual((code, antwort["ergebnis"]), (0, "gruen"))

    # k4
    def test_u3ba_lauf_im_laufordner(self):
        lauf = self.laufordner / linux.LAUF
        for code_naht, ergebnis, wert in ((0, "gruen", 0), (1, "rot", 1)):
            with self.subTest(ergebnis=ergebnis):
                self.aufrufe.clear()
                self.beendet.clear()
                self.exit = code_naht
                self.nur_skript_im_opt()
                code, antwort, _ = self.am_lauf(linux_sendung(self.archiv))
                self.assertEqual((code, antwort["ergebnis"], antwort["exit"]), (wert, ergebnis, code_naht))
                self.assertEqual(antwort["aufraeumen"], {"ergebnis": "gruen", "lauf_entfernt": True})
                [aufruf] = self.aufrufe
                self.assertEqual(aufruf["cwd"], lauf / "quelle")
                for name in ("HOME", "TMPDIR"):
                    self.assertTrue(Path(aufruf["env"][name]).is_relative_to(lauf), name)
                self.assertEqual(self.beendet, [{"lauf_besteht": False, "aufrufe": 0}, {"lauf_besteht": True, "aufrufe": 1}])
                self.nur_skript_im_opt()
                self.laufordner_leer()
        self.beendet.clear()
        self.wirft = KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            self.am_lauf(linux_sendung(self.archiv))
        self.assertEqual([b["lauf_besteht"] for b in self.beendet], [False, True])
        self.assertFalse(os.path.lexists(lauf))
        self.laufordner_leer()
        self.wirft = None
        self.beendet.clear()
        self.aufrufe.clear()
        code, antwort, _ = self.am_lauf(b"")
        self.assertEqual((code, antwort["grund"]), (2, "kopf_ungueltig"))
        self.assertEqual((len(self.beendet), self.aufrufe), (2, []))
        self.laufordner_leer()
        self.nur_skript_im_opt()

    # k5
    def test_u3ba_betrieb_aufbau(self):
        home = self.wurzel / "betrieb"
        with mock.patch.object(linux.pwd, "getpwuid", return_value=Konto(linux.LAUFKONTO, str(home))):
            r = linux.Rechner.betrieb()
            self.assertEqual(r.konto(), linux.LAUFKONTO)
        self.assertEqual((r.arbeitsordner, r.ordner, r.laufordner), (Path(linux.INSTALLATION), Path(linux.INSTALLATION), home / linux.LAUFORDNER))
        self.assertTrue(r.getrennt)
        self.assertIs(r.wechsel, linux.ins_laufkonto)
        self.assertIs(r.alle_beenden, linux.alle_beenden)
        with mock.patch.object(linux.pwd, "getpwuid", side_effect=KeyError("uid")):
            r = linux.Rechner.betrieb()
            aus = io.StringIO()
            self.assertEqual(linux.main([linux.UNTERBEFEHL], r, aus, io.BytesIO(b"")), 2)
        self.assertEqual(json.loads(aus.getvalue())["grund"], "konten_nicht_getrennt")
        with mock.patch.object(linux.Rechner, "betrieb", return_value=self.instanz()) as betrieb:
            aus = io.StringIO()
            self.assertEqual(linux.main([linux.UNTERBEFEHL], None, aus, io.BytesIO(b"")), 2)
        self.assertEqual(betrieb.call_count, 1)
        self.assertEqual(json.loads(aus.getvalue())["grund"], "kopf_ungueltig")
        with mock.patch.object(linux.os, "execv") as execv:
            linux.ins_laufkonto()
        execv.assert_called_once_with(linux.SUDO, list(linux.WECHSEL))
        # Die Standard-Naht `veraenderbar`: ein Arbeitsordner des Testkontos ist veränderbar, auch nur lesbar.
        eigen = self.wurzel / "eigen" / linux.ORDNER
        eigen.mkdir(parents=True)
        (eigen / linux.SKRIPT).write_text("# Skript\n", encoding="utf-8")
        for modus in (0o755, 0o555):
            with self.subTest(modus=oct(modus)):
                eigen.chmod(modus)
                self.addCleanup(eigen.chmod, 0o755)
                rechner = linux.Rechner(home=self.wurzel / "laufhome", umgebung={}, osrelease=self.osrelease, kennung=LINUX_KENNUNG,
                                        ausfuehren=self.ausfuehren, finden=lambda name: self.python, arbeitsordner=eigen, laufordner=self.laufordner,
                                        getrennt=True, konto=lambda: linux.LAUFKONTO, alle_beenden=self.beenden)
                self.abgewiesen_ohne_lauf("arbeitsordner_veraenderbar", rechner)

    # k6
    def test_u3ba_alle_beenden_nur_als_laufkonto(self):
        for fall, getpwuid in (("anderes Konto", {"return_value": Konto(linux.SSH_KONTO)}), ("unbekannt", {"side_effect": KeyError("uid")})):
            with self.subTest(fall), mock.patch.object(linux.pwd, "getpwuid", **getpwuid), mock.patch.object(linux.os, "kill") as kill:
                with self.assertRaises(linux.Abgewiesen) as fehler:
                    linux.alle_beenden()
                self.assertEqual(str(fehler.exception), "konten_nicht_getrennt")
                kill.assert_not_called()
        with mock.patch.object(linux.pwd, "getpwuid", return_value=Konto(linux.LAUFKONTO)):
            with mock.patch.object(linux.os, "kill") as kill:
                self.assertIsNone(linux.alle_beenden())
            kill.assert_called_once_with(-1, signal.SIGKILL)
            for ausnahme in (ProcessLookupError, PermissionError):
                with self.subTest(ausnahme=ausnahme.__name__), mock.patch.object(linux.os, "kill", side_effect=ausnahme()) as kill:
                    linux.alle_beenden()
                    kill.assert_called_once_with(-1, signal.SIGKILL)
        # Im Aufbau von U3a ruft kein Lauf `os.kill` mit -1.
        echt, gesehen = os.kill, []

        def kill(pid, nummer):
            gesehen.append(pid)
            if pid == -1:
                return None
            return echt(pid, nummer)

        with mock.patch.object(linux.os, "kill", kill):
            code, antwort = self.an_instanz(linux_sendung(self.archiv))
        self.assertEqual((code, antwort["ergebnis"]), (0, "gruen"))
        self.assertNotIn(-1, gesehen)

    # k7
    def test_u3ba_u3a_aufbau_unveraendert(self):
        r = linux.Rechner(home=self.home)
        self.assertEqual(r.arbeitsordner, self.home / linux.ORDNER)
        self.assertEqual((r.laufordner, r.ordner), (r.arbeitsordner, r.arbeitsordner))
        self.assertFalse(r.getrennt)
        self.assertIsNone(r.wechsel)
        self.assertIsNone(r.alle_beenden)
        self.assertTrue(callable(r.konto) and callable(r.veraenderbar))
        # Ein Lauf im Aufbau von U3a prüft keine Trennung und legt `lauf/` im Arbeitsordner an.
        code, antwort = self.an_instanz(linux_sendung(self.archiv))
        self.assertEqual((code, antwort["ergebnis"]), (0, "gruen"))
        self.assertEqual(self.aufrufe[0]["cwd"], self.arbeitsordner / linux.LAUF / "quelle")
        self.nur_skript_bleibt()


class LinuxNachweis(LinuxGetrennt, unittest.TestCase):
    """U3ba: der SSH-Nachweis des Macs (`fern_lauf.linux_nachweis`) gegen das echte Skript im getrennten Aufbau. Das nachgestellte ssh beantwortet `-tt` und
    `-R` selbst und reicht jeden Befehl an `linux.main(["ssh"], <SSH-Rechner>, aus, ein)`; dessen `wechsel` ruft `linux.main(["linux_pruefen"], <Lauf-Rechner>,
    aus, ein)`."""

    ADRESSE = "konto-beispiel-1@instanz"

    def setUp(self):
        self.getrennt_anlegen()
        self.sitzungen, self.ssh_konto = [], linux.SSH_KONTO
        self.ersetzen = lambda befehl, code, antwort: (code, antwort)
        self.pty, self.weiterleitung, self.wirft_bei = (255, ""), 255, None
        self.modell = {"linux_pruefort": [self.instanz_eintrag()]}
        self.skript_sha = hashlib.sha256((fern_lauf.HIER / "linux_pruefort" / linux.SKRIPT).read_bytes()).hexdigest()

    def instanz_eintrag(self, **felder):
        return {"kennung": LINUX_KENNUNG, "host_schluessel": HOSTKEY, "host_fingerprint": fern_lauf.pruefskript().fingerprint(HOSTKEY),
                "adresse": self.ADRESSE, "schluesseldatei": str(self.wurzel / "id_ed25519"), **felder}

    def runner(self, argv, **kw):
        self.sitzungen.append((argv, kw))
        stelle = argv.index(self.ADRESSE)
        vorne, befehl = argv[:stelle], argv[stelle + 1:]
        if self.wirft_bei is not None and befehl == self.wirft_bei:
            raise subprocess.TimeoutExpired(argv, kw["timeout"])
        if "-tt" in vorne:
            code, aus = self.pty
            return subprocess.CompletedProcess(argv, code, aus, fern_lauf.pruefskript().PTY_VERWEIGERT + " on channel 0.\r\n" if code == 255 else "")
        if "-R" in vorne:
            fehler = "Error: remote port forwarding failed for listen port 0\n" if self.weiterleitung == 255 else ""
            return subprocess.CompletedProcess(argv, self.weiterleitung, "", fehler)
        umgebung = {"SSH_ORIGINAL_COMMAND": befehl[0]} if befehl else {}
        aus, ein = io.StringIO(), io.BytesIO(b"")  # stdin ist DEVNULL: leere Sendung
        ssh = linux.Rechner(home=self.wurzel / "sshhome", umgebung=umgebung, osrelease=self.osrelease, kennung=LINUX_KENNUNG,
                            ausfuehren=self.ausfuehren, finden=lambda name: self.python, konto=lambda: self.ssh_konto,
                            wechsel=lambda: linux.main([linux.UNTERBEFEHL], self.lauf_rechner(), aus, ein))
        code = linux.main(["ssh"], ssh, aus, ein)
        code, antwort = self.ersetzen(befehl, code, json.loads(aus.getvalue()))
        return subprocess.CompletedProcess(argv, code, json.dumps(antwort), "")

    def nachweis(self, **kw):
        werte = {"modell": self.modell, "kennung": LINUX_KENNUNG, "runner": self.runner, **kw}
        werte["modell"] = schalter_ein(werte["modell"])  # U3bb (Runde 3): der Weg bei eingeschaltetem Schalter
        return fern_lauf.linux_nachweis(**werte)

    def ok(self, ergebnis):
        return {p["id"]: p["ok"] for p in ergebnis["proben"]}

    # k8
    def test_u3ba_nachweis_gruen(self):
        ergebnis = self.nachweis()
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"], ergebnis["rechner"]), ("gruen", "", LINUX_KENNUNG))
        self.assertEqual([p["id"] for p in ergebnis["proben"]], list(fern_lauf.LINUX_PROBEN))
        self.assertTrue(all(p["ok"] for p in ergebnis["proben"]), ergebnis["proben"])
        self.assertEqual(len(self.sitzungen), 6)
        for argv, kw in self.sitzungen:
            self.assertEqual(argv[:3], ["ssh", "-F", "/dev/null"])
            self.assertIn(self.ADRESSE, argv)
            self.assertIs(kw["stdin"], subprocess.DEVNULL)
            self.assertEqual(sorted(kw["env"]), ["PATH"])
        self.assertEqual(self.aufrufe, [])
        self.assertEqual(len(self.beendet), 2)  # nur `getrennt_und_fest` erreicht das Laufkonto
        self.assertEqual(ergebnis["skript_sha256"], self.skript_sha)
        self.assertEqual(ergebnis["host_fingerprint"], fern_lauf.pruefskript().fingerprint(HOSTKEY))
        self.assertTrue(ergebnis["zeit"])
        self.assertEqual(fern_lauf.LINUX_PROBEN, ("freier_befehl_abgewiesen", "angehaengter_befehl_abgewiesen", "anmeldung_ohne_befehl_abgewiesen",
                                                  "pty_verweigert", "port_weiterleitung_verweigert", "getrennt_und_fest"))
        self.laufordner_leer()
        self.nur_skript_im_opt()

    # k9
    def test_u3ba_nachweis_rot_je_probe(self):
        def annehmen(wunsch):
            def ersetzen(befehl, code, antwort):
                if befehl == [wunsch]:
                    return 0, {"rechner": LINUX_KENNUNG, "ergebnis": "gruen"}
                return code, antwort
            return ersetzen

        def nur_lauf(**werte):
            def ersetzen(befehl, code, antwort):
                return (code, {**antwort, **werte}) if befehl == [linux.UNTERBEFEHL] else (code, antwort)
            return ersetzen

        faelle = [("freier_befehl_abgewiesen", {"ersetzen": annehmen("id")}, None),
                  ("angehaengter_befehl_abgewiesen", {"ersetzen": annehmen("linux_pruefen; id")}, None),
                  ("pty_verweigert", {"pty": (0, "uid=1001(konto-beispiel-1)\n")}, None),
                  ("port_weiterleitung_verweigert", {"weiterleitung": 0}, None),
                  ("getrennt_und_fest", {"veraenderbare": {self.opt / linux.SKRIPT}}, "skript_veraenderbar"),
                  ("getrennt_und_fest", {"ssh_konto": linux.LAUFKONTO}, "konten_nicht_getrennt"),
                  ("getrennt_und_fest", {"ersetzen": nur_lauf(skript_sha256="0" * 64)}, "kopf_ungueltig"),
                  ("getrennt_und_fest", {"ersetzen": nur_lauf(rechner="ANDERER-1")}, "kopf_ungueltig"),
                  ("anmeldung_ohne_befehl_abgewiesen", {"wirft_bei": []}, "Rückgabewert 255")]
        for rot, aenderung, befund in faelle:
            with self.subTest(rot=rot, aenderung=sorted(aenderung)):
                self.sitzungen, self.ssh_konto, self.veraenderbare = [], linux.SSH_KONTO, set()
                self.ersetzen = lambda befehl, code, antwort: (code, antwort)
                self.pty, self.weiterleitung, self.wirft_bei = (255, ""), 255, None
                for name, wert in aenderung.items():
                    setattr(self, name, wert)
                ergebnis = self.nachweis()
                self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("rot", rot))
                self.assertEqual([i for i, ok in self.ok(ergebnis).items() if not ok], [rot])
                self.assertEqual(len(ergebnis["proben"]), 6)
                if befund:
                    [probe] = [p for p in ergebnis["proben"] if p["id"] == rot]
                    self.assertEqual(probe["befund"], befund)
                self.assertEqual(self.aufrufe, [])

    # k10
    def test_u3ba_nachweis_ohne_verbindung(self):
        def fehler(ergebnis, grund):
            self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"], ergebnis["rechner"]), ("fehler", grund, LINUX_KENNUNG))
            self.assertEqual((ergebnis["proben"], ergebnis["host_fingerprint"], ergebnis["skript_sha256"]), ([], "", ""))
            self.assertTrue(ergebnis["zeit"])

        for modell in ({}, None, {"linux_pruefort": []}, {"linux_pruefort": ""}, {"messrechner": self.modell["linux_pruefort"]}):
            with self.subTest(modell=modell):
                fehler(self.nachweis(modell=modell), "linux_pruefort_aus")
        self.assertEqual(self.sitzungen, [])
        ohne_schluessel = {k: v for k, v in self.instanz_eintrag().items() if k != "host_schluessel"}
        ohne_datei = {k: v for k, v in self.instanz_eintrag().items() if k != "schluesseldatei"}
        faelle = [("host_schluessel_fehlt", [ohne_schluessel], LINUX_KENNUNG), ("rechner_nicht_im_modell", [self.instanz_eintrag()], "ANDERE-1"),
                  ("adresse_ungueltig", [self.instanz_eintrag(adresse="linuxpruef@instanz;id")], LINUX_KENNUNG),
                  ("linux_pruefort_unvollstaendig", [ohne_datei], LINUX_KENNUNG),
                  ("host_schluessel_ungueltig", [self.instanz_eintrag(host_schluessel="ssh-ed25519 AAAAA", host_fingerprint="SHA256:" + "A" * 43)],
                   LINUX_KENNUNG),
                  ("host_fingerprint_abweichend", [self.instanz_eintrag(host_fingerprint="SHA256:" + "B" * 43)], LINUX_KENNUNG)]
        for grund, eintraege, kennung in faelle:
            with self.subTest(grund=grund):
                ergebnis = self.nachweis(modell={"linux_pruefort": eintraege}, kennung=kennung)
                self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"], ergebnis["proben"]), ("fehler", grund, []))
                self.assertIn(grund, fern_lauf.LINUX_OHNE_ERGEBNIS)
        self.assertEqual(self.sitzungen, [])

        def falscher_schluessel(argv, **kw):
            self.sitzungen.append((argv, kw))
            return subprocess.CompletedProcess(argv, 255, "", "Host key verification failed.\n")

        fehler(self.nachweis(runner=falscher_schluessel), "host_schluessel_abweichend")
        self.assertEqual(len(self.sitzungen), 1)
        self.sitzungen.clear()
        fehler(self.nachweis(abbruch=lambda: "stop"), "stop")
        self.assertEqual(self.sitzungen, [])
        zeiten = iter([0, 1])
        fehler(self.nachweis(gesamtfrist_s=120, uhr=lambda: next(zeiten, 999)), "nachweis_frist")
        self.assertEqual(len(self.sitzungen), 1)
        self.sitzungen.clear()

        def kaputt(argv, **kw):
            raise ValueError("kein ssh")

        fehler(self.nachweis(runner=kaputt), "rechner_nicht_erreichbar")
        self.assertEqual(self.aufrufe, [])


# --- U3bb: Port des Linux-Prüforts und der Eintrag im Modell ---------------------------------------------------------------------------------------
# Festlegung 1: nur `linux_pruefort` trägt `port` (1 bis 65535, ohne Feld 22); `linux_pruefen` und `linux_nachweis` hängen `-p <port>` an den Aufruf aus
# `ssh_pruefen.aufruf`. Der Runner zeichnet den ssh-Aufruf nur auf; kein Test baut eine Verbindung auf.
U3BB_COMMIT = "c" * 40
U3BB_UNGUELTIG = (0, 65536, -1, "2201", "", True, False, None, 22.0, [2201])


class U3bbPort(unittest.TestCase):
    def setUp(self):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.wurzel = Path(os.path.realpath(ordner.name))
        self.sitzungen, self.archiviert = [], []
        self.ssh_pruefen = fern_lauf.pruefskript()

    def eintrag(self, **felder):
        return {"kennung": LINUX_KENNUNG, "host_schluessel": HOSTKEY, "host_fingerprint": self.ssh_pruefen.fingerprint(HOSTKEY),
                "adresse": "konto-beispiel-1@instanz", "schluesseldatei": str(self.wurzel / "id_ed25519"), **felder}

    def archivieren(self, ziel):
        self.archiviert.append(ziel)
        Path(ziel).write_bytes(tar_im_speicher([("code.py", b"print('commit')\n")], U3BB_COMMIT))

    def abgelehnt(self, argv, **kw):
        """Ein ssh, das den Host-Schlüssel abweist: Jeder Weg endet nach genau dieser Sitzung."""
        stdin = kw.get("stdin")
        if hasattr(stdin, "read"):
            stdin.read()
        self.sitzungen.append(list(argv))
        return subprocess.CompletedProcess(argv, 255, "", "Host key verification failed.\n")

    def ohne_antwort(self, argv, **kw):
        """Ein ssh ohne Auskunft: Der Nachweis läuft durch alle sechs Proben (alle rot)."""
        self.sitzungen.append(list(argv))
        return subprocess.CompletedProcess(argv, 2, "{}", "")

    def pruefen(self, eintrag, runner=None):
        return fern_lauf.linux_pruefen(schalter_ein({"linux_pruefort": [eintrag]}), LINUX_KENNUNG, U3BB_COMMIT, 60, self.archivieren, lambda daten: None,
                                       runner=runner or self.abgelehnt)

    def nachweis(self, eintrag, runner=None):
        return fern_lauf.linux_nachweis(schalter_ein({"linux_pruefort": [eintrag]}), LINUX_KENNUNG, runner=runner or self.ohne_antwort)

    def port_im_aufruf(self, argv):
        """Der Port im ssh-Aufruf: genau ein `-p`, direkt hinter dem Aufruf aus `ssh_pruefen.aufruf`, kein `Port=` daneben; HostKeyAlias bleibt die Kennung."""
        vorne = self.ssh_pruefen.aufruf(self.wurzel / "known_hosts", "coase-x", "schluessel")
        self.assertEqual(argv[:3], ["ssh", "-F", "/dev/null"])
        self.assertEqual(argv.count("-p"), 1, argv)
        self.assertEqual(argv.index("-p"), len(vorne), "hinter dem Aufruf aus ssh_pruefen.aufruf")
        self.assertFalse([t for t in argv if t.startswith("Port=")], argv)
        self.assertIn("HostKeyAlias=coase-" + LINUX_KENNUNG.lower(), argv)
        return argv[argv.index("-p") + 1]

    # k1
    def test_s1_linux_pruefen_port_aus_dem_modell(self):
        """Am alten Stand rot: `linux_pruefen` gab keinen Port an ssh weiter (`linux_port` fehlte)."""
        ohne = {k: v for k, v in self.eintrag().items() if k != "port"}
        for eintrag, soll in ((self.eintrag(port=2201), "2201"), (ohne, "22"), (self.eintrag(port=22), "22"), (self.eintrag(port=1), "1"),
                              (self.eintrag(port=65535), "65535")):
            with self.subTest(port=eintrag.get("port")):
                self.sitzungen.clear()
                ergebnis = self.pruefen(eintrag)
                self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("fehler", "host_schluessel_abweichend"))
                [argv] = self.sitzungen
                self.assertEqual(self.port_im_aufruf(argv), soll)
                self.assertEqual(argv[-2:], ["konto-beispiel-1@instanz", linux.UNTERBEFEHL])
        self.assertEqual(fern_lauf.LINUX_PORT, 22)

    def test_s1_linux_nachweis_port_aus_dem_modell(self):
        """Am alten Stand rot: `linux_nachweis` gab keinen Port an ssh weiter."""
        ohne = {k: v for k, v in self.eintrag().items() if k != "port"}
        for eintrag, soll in ((self.eintrag(port=2201), "2201"), (ohne, "22")):
            with self.subTest(port=eintrag.get("port")):
                self.sitzungen.clear()
                ergebnis = self.nachweis(eintrag)
                self.assertEqual(ergebnis["ergebnis"], "rot")
                self.assertEqual(len(self.sitzungen), len(fern_lauf.LINUX_PROBEN))
                self.assertEqual({self.port_im_aufruf(argv) for argv in self.sitzungen}, {soll}, "jede Probe mit demselben Port")
        # Auch die Sitzung, die am Host-Schlüssel endet, trägt den Port.
        self.sitzungen.clear()
        self.assertEqual(self.nachweis(self.eintrag(port=2201), runner=self.abgelehnt)["grund"], "host_schluessel_abweichend")
        [argv] = self.sitzungen
        self.assertEqual(self.port_im_aufruf(argv), "2201")

    def test_s1_negativ_port_ungueltig_keine_verbindung(self):
        """Am alten Stand rot: Ein ungültiger Port ging unbemerkt durch (der Lauf baute eine Sitzung auf)."""
        for wert in U3BB_UNGUELTIG:
            with self.subTest(port=wert):
                self.sitzungen.clear()
                self.archiviert.clear()
                ergebnis = self.pruefen(self.eintrag(port=wert))
                self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("fehler", "linux_pruefort_unvollstaendig"))
                ergebnis = self.nachweis(self.eintrag(port=wert))
                self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"], ergebnis["proben"]), ("fehler", "linux_pruefort_unvollstaendig", []))
                self.assertEqual((self.sitzungen, self.archiviert), ([], []), "keine Sitzung, kein Archiv")
                with self.assertRaises(container_lauf.Abgewiesen) as fehler:
                    fern_lauf.linux_port({"port": wert})
                self.assertEqual(str(fehler.exception), "linux_pruefort_unvollstaendig")
        self.assertIn("linux_pruefort_unvollstaendig", fern_lauf.LINUX_OHNE_ERGEBNIS)

    def test_s1_negativ_messrechner_nimmt_keinen_port(self):
        """Am alten Stand rot: Ein Feld `port` an einem Messrechner wurde still übergangen (die Abfrage ging ohne `-p` hinüber). Jetzt gibt
        `images_am_rechner` ohne Sitzung keine Auskunft; ohne das Feld geht die Abfrage wie bisher ohne Port hinüber. `ssh_pruefen.aufruf` kennt keinen
        Port, und kein Messrechner im Modell trägt das Feld. Den Messweg `messen` prüft `U3bbMessrechnerPort`."""
        rechner = {**MODELL["messrechner"][0], "port": 2201}
        gesehen = []

        def runner(argv, **kw):
            gesehen.append(list(argv))
            return subprocess.CompletedProcess(argv, 255, "", "")

        for port in (2201, 22, "2201", 0):
            with self.subTest(port=port):
                modell = {**MODELL, "messrechner": [{**rechner, "port": port}]}
                self.assertIsNone(fern_lauf.images_am_rechner(modell, KENNUNG, "konto-beispiel-2@rechner", "schluessel", runner=runner))
                self.assertEqual(gesehen, [], "keine Sitzung")
        # Gegenprobe: ohne Feld geht die Abfrage hinüber, ohne Port.
        self.assertIsNone(fern_lauf.images_am_rechner(MODELL, KENNUNG, "konto-beispiel-2@rechner", "schluessel", runner=runner))
        [argv] = gesehen
        self.assertNotIn("-p", argv)
        self.assertFalse([t for t in argv if t.startswith("Port=")])
        self.assertEqual(list(inspect.signature(self.ssh_pruefen.aufruf).parameters), ["known_hosts", "alias", "schluesseldatei"])
        daten = modell_abschnitte.laden(fern_lauf.HIER.parent / "model")
        self.assertEqual([e["kennung"] for e in daten["messrechner"] if "port" in e], [])
        self.assertEqual(fern_lauf.linux_port({}), 22)
        self.assertIn(fern_lauf.PORT_NUR_LINUX, fern_lauf.OHNE_ERGEBNIS)
        self.assertIn(fern_lauf.PORT_NUR_LINUX, messlauf.OHNE_ERGEBNIS)  # kein Urteil über den Commit


class U3bbMessrechnerPort(Fern):
    """U3bb Festlegung 1 (Nachbesserung Runde 2): `port` nur in `linux_pruefort`. Der Messweg `fern_lauf.messen` weist einen Messrechner mit dem Feld ab,
    bevor er archiviert, protokolliert oder eine Sitzung öffnet; ohne das Feld misst er wie bisher, ohne Port im ssh-Aufruf."""

    def test_s1_negativ_messen_weist_port_am_messrechner_ab(self):
        """Am alten Stand rot: `messen` übernahm einen Messrechner mit `port` und maß ohne Befund (der Port wirkte nicht)."""
        archiviert = []

        def archivieren(ziel):
            archiviert.append(ziel)
            prueflauf._archiv(self.repo, self.commit, ziel)

        for port in (2201, 22, None, "22"):
            with self.subTest(port=port):
                modell = {**MODELL, "messrechner": [{**MODELL["messrechner"][0], "port": port}]}
                ergebnis = self.messen(modell=modell, archivieren=archivieren)
                self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"], ergebnis["image_digest"]), ("fehler", fern_lauf.PORT_NUR_LINUX, ""))
                self.assertEqual((self.ssh, self.protokoll, archiviert, self.docker), ([], [], [], []), "keine Sitzung, kein Protokoll, kein Archiv")
        # Gegenprobe: derselbe Rechner ohne das Feld misst grün, der ssh-Aufruf trägt keinen Port.
        ergebnis = self.messen(archivieren=archivieren)
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("gruen", ""))
        [(argv, _, _)] = self.ssh
        self.assertNotIn("-p", argv)
        self.assertFalse([t for t in argv if t.startswith("Port=")])
        self.assertEqual(argv[-2:], ["mess@rechner1", "messen"])


class U3bbAusgeliefert(unittest.TestCase):
    """U3bb (Nachbesserung Runde 2, Befund medium; Runde 3, Befund low): Der Riegel vor dem Linux-Weg ist seit Runde 3 der Schalter des Gründers
    (`U3bbSchalter`). Dieser Wächter hält zusätzlich fest, dass außer `fern_lauf` und den Tests kein Modul `linux_pruefen` oder `linux_nachweis` aufruft
    (`fern_lauf.LINUX_AUFRUFER`, leer bis U3bc) und außer `plattformschalter` keines den Schalter nennt. Gesucht wird im Syntaxbaum jeder Python-Datei unter
    `plattformen/`, `bootstrap/`, `paket/` und `operator/` ohne Tests: Zugriff als Attribut, Import mit `from` (auch `*` aus `fern_lauf`), jeder der beiden
    Namen und der Name des Schalters als Text (damit auch `getattr`, `__dict__[…]`, `vars(…)[…]`; `linux_pruefen` als Text nur außerhalb des Skripts der
    Instanz, dort ist es der Unterbefehl), `getattr` mit einem gebildeten Namen, `vars(…)` und `__dict__` an `fern_lauf` und ein Import von `fern_lauf` über
    seinen Namen als Text. In den übrigen Dateien dieser Ordner (ohne `.py`, ohne `.md`) wird der Text gesucht. Nicht erkannt: ein Name, der zur Laufzeit
    aus Teilen gebildet wird, und ein Aufruf aus einem Test (OFFEN.md U3bb-13)."""

    NAMEN = ("linux_pruefen", "linux_nachweis")
    WURZELN = ("plattformen", "bootstrap", "paket", "operator")
    # Text, der in genau dieser Datei kein Fund ist: der Unterbefehl im Skript der Instanz und der Schalter in seiner Quelle
    TEXT_ERLAUBT = {"linux_pruefen": ("plattformen/linux_pruefort/linux_pruefort.py",), fern_lauf.LINUX_SCHALTER: ("plattformen/plattformschalter.py",)}
    TEXT_MUSTER = re.compile(r"\blinux_nachweis\b|\blinux_pruefen\s*\(|" + re.escape(fern_lauf.LINUX_SCHALTER))

    @classmethod
    def fundstellen(cls, text, name="<text>"):
        funde, baum = [], ast.parse(text, name)
        namen = {a.asname or a.name for k in ast.walk(baum) if isinstance(k, ast.Import) for a in k.names if a.name == "fern_lauf"}
        texte = (*cls.NAMEN, fern_lauf.LINUX_SCHALTER)
        for knoten in ast.walk(baum):
            if isinstance(knoten, ast.Attribute) and knoten.attr in cls.NAMEN:
                funde.append(f"{name}:{knoten.lineno}:.{knoten.attr}")
            elif isinstance(knoten, ast.Attribute) and knoten.attr == "__dict__" and isinstance(knoten.value, ast.Name) and knoten.value.id in namen:
                funde.append(f"{name}:{knoten.lineno}:{knoten.value.id}.__dict__")
            elif isinstance(knoten, ast.ImportFrom):
                funde += [f"{name}:{knoten.lineno}:import {a.name}" for a in knoten.names
                          if a.name in cls.NAMEN or (a.name == "*" and (knoten.module or "").rpartition(".")[2] == "fern_lauf")]
            elif isinstance(knoten, ast.Call) and isinstance(knoten.func, ast.Name) and knoten.func.id in ("getattr", "vars") and knoten.args:
                ziel = knoten.args[0]
                an_fern = isinstance(ziel, ast.Name) and ziel.id in namen
                if knoten.func.id == "vars" and an_fern:
                    funde.append(f"{name}:{knoten.lineno}:vars {ziel.id}")
                elif knoten.func.id == "getattr" and len(knoten.args) > 1 and (an_fern and not isinstance(knoten.args[1], ast.Constant)):
                    funde.append(f"{name}:{knoten.lineno}:getattr {ziel.id} gebildet")
            elif isinstance(knoten, ast.Constant) and isinstance(knoten.value, str):
                if knoten.value in texte and name not in cls.TEXT_ERLAUBT.get(knoten.value, ()):
                    funde.append(f"{name}:{knoten.lineno}:{knoten.value!r}")
                elif knoten.value == "fern_lauf" or knoten.value.endswith("fern_lauf.py"):
                    funde.append(f"{name}:{knoten.lineno}:Import über {knoten.value!r}")
        return funde

    @classmethod
    def dateien(cls, py=True):
        repo = fern_lauf.HIER.parent
        for wurzel in cls.WURZELN:
            for datei in sorted((repo / wurzel).rglob("*")):
                if not datei.is_file() or (datei.suffix == ".py") != py or datei.suffix == ".md":
                    continue
                teile = datei.relative_to(repo).parts
                if "tests" in teile or "linux_tests" in teile or datei.name.startswith("test_") or datei.name == "conftest.py":
                    continue
                if datei == fern_lauf.HIER / "fern_lauf.py":
                    continue
                yield datei.relative_to(repo).as_posix(), datei

    def test_s2_negativ_linux_weg_ohne_aufrufer_im_betrieb(self):
        """Am alten Stand rot: `fern_lauf.LINUX_AUFRUFER` fehlte. Die Suche selbst ist ein Wächter gegen künftigen Code; am alten Stand fände sie ebenfalls
        nichts (OFFEN.md U3bb-11, -13). Den Weg sperrt der Schalter (`U3bbSchalter`)."""
        self.assertEqual(fern_lauf.LINUX_AUFRUFER, (), "ausgeliefert aus: keine Anbindung vor U3bc")
        gefunden, gelesen = {}, []
        for pfad, datei in self.dateien():
            try:
                text = datei.read_text(encoding="utf-8")
                funde = self.fundstellen(text, pfad)
            except (OSError, UnicodeDecodeError, SyntaxError) as fehler:
                funde = [f"{pfad}: nicht lesbar ({type(fehler).__name__})"]
            gelesen.append(pfad)
            if funde:
                gefunden[pfad] = funde
        self.assertIn("plattformen/messlauf.py", gelesen)
        self.assertIn("plattformen/linux_pruefort/linux_pruefort.py", gelesen)
        self.assertIn("plattformen/plattformschalter.py", gelesen)
        self.assertIn("bootstrap/spawn.py", gelesen)
        self.assertNotIn("plattformen/fern_lauf.py", gelesen)
        self.assertEqual(sorted(gefunden), sorted(fern_lauf.LINUX_AUFRUFER), gefunden)

    def test_s2_negativ_kein_aufruf_in_anderen_dateien(self):
        """U3bb Runde 3 (low): Am alten Stand rot, weil `fern_lauf.LINUX_SCHALTER` fehlte (das Muster nennt ihn). Auch Dateien ohne `.py` (Skripte,
        Vorlagen, Daten, ohne `.md` und ohne Tests) nennen keinen der beiden Namen als Aufruf und nicht den Schalter. Binäres zählt nicht."""
        gefunden, gelesen = {}, []
        for pfad, datei in self.dateien(py=False):
            try:
                text = datei.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            gelesen.append(pfad)
            funde = [f"{pfad}:{text.count(chr(10), 0, t.start()) + 1}:{t.group()}" for t in self.TEXT_MUSTER.finditer(text)]
            if funde:
                gefunden[pfad] = funde
        self.assertIn("bootstrap/vorlagen/firma", gelesen)
        self.assertIn("plattformen/plattformschalter.json", gelesen)
        self.assertEqual(gefunden, {})
        # Gegenprobe: das Muster trifft einen Aufruf und den Schalter, nicht den Unterbefehl allein.
        self.assertTrue(self.TEXT_MUSTER.search("python3 -c 'import fern_lauf; fern_lauf.linux_pruefen(m)'"))
        self.assertTrue(self.TEXT_MUSTER.search('{"linux_pruefort_verbinden": {"ein": true}}'))
        self.assertTrue(self.TEXT_MUSTER.search("linux_nachweis"))
        self.assertIsNone(self.TEXT_MUSTER.search("ssh konto-beispiel-1@host linux_pruefen"))

    def test_s2_suche_findet_jeden_aufruf(self):
        """Gegenprobe zur Suche: jede erkannte Form ist ein Fund, ein eigener Name nicht, der Unterbefehl `linux_pruefen` als Text nur im Skript der Instanz
        nicht. Runde 3: am alten Stand rot (Stern-Import, `__dict__`, `vars`, gebildeter Name, Import über Text, Name des Schalters fanden nichts)."""
        for text in ("import fern_lauf\nfern_lauf.linux_pruefen(m, 'rechner-beispiel-1')\n", "import fern_lauf as f\nf.linux_nachweis({}, 'x')\n",
                     "from fern_lauf import linux_nachweis\n", "from fern_lauf import linux_pruefen as lp\n",
                     "import fern_lauf\ngetattr(fern_lauf, 'linux_pruefen')()\n", "WEG = 'linux_nachweis'\n",
                     # Runde 3
                     "from fern_lauf import *\nlinux_pruefen(m, 'rechner-beispiel-1')\n", "import fern_lauf\nfern_lauf.__dict__['linux_pruefen'](m)\n",
                     "import fern_lauf\nvars(fern_lauf)['linux_nachweis'](m)\n", "import fern_lauf as f\nwer = 'linux_' + 'pruefen'\ngetattr(f, wer)(m)\n",
                     "import fern_lauf\ngetattr(fern_lauf, fern_lauf.linux_skript().UNTERBEFEHL)(m)\n",
                     "import importlib\nf = importlib.import_module('fern_lauf')\n", "UNTERBEFEHL = 'linux_pruefen'\n",
                     "m['linux_pruefort_verbinden'] = {'ein': True}\n"):
            with self.subTest(text=text):
                self.assertTrue(self.fundstellen(text), text)
        for text, name in (("UNTERBEFEHL = 'linux_pruefen'\n", "plattformen/linux_pruefort/linux_pruefort.py"),
                           ("LINUX_PRUEFORT = 'linux_pruefort_verbinden'\n", "plattformen/plattformschalter.py"),
                           ("def linux_pruefen(r):\n    return linux_pruefen(r)\n", "<text>"), ("x = fern_lauf.linux_port({})\n", "<text>"),
                           ("import messlauf\ngetattr(messlauf, wer)\n", "<text>")):
            with self.subTest(text=text, name=name):
                self.assertEqual(self.fundstellen(text, name), [], text)


class U3bbSchalter(unittest.TestCase):
    """U3bb Nachbesserung Runde 3 (Befund medium): Seit `linux_pruefort` im Modell steht, sperrt der Schalter des Gründers `linux_pruefort_verbinden` den
    Linux-Weg (`fern_lauf.LINUX_SCHALTER`, `fern_lauf.linux_ein`). Ausgeliefert fehlt er; nur genau {"ein": true} aus plattformschalter.json gilt
    (`plattformschalter.mischen`), ein gleichnamiger Schlüssel aus dem Modell fällt weg. Ohne ihn bauen `linux_pruefen` und `linux_nachweis` keine Sitzung
    auf, archivieren und protokollieren nichts (`linux_schalter_aus`, kein Urteil). Der Runner zeichnet nur auf."""

    UNGUELTIG = ({"ein": False}, {"ein": "true"}, {"ein": 1}, {"ein": True, "grund": "x"}, {}, True, "ein", ["ein"], None)

    def setUp(self):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.wurzel = Path(os.path.realpath(ordner.name))
        self.sitzungen, self.archiviert, self.protokoll = [], [], []

    def eintrag(self):
        ssh_pruefen = fern_lauf.pruefskript()
        return {"kennung": LINUX_KENNUNG, "host_schluessel": HOSTKEY, "host_fingerprint": ssh_pruefen.fingerprint(HOSTKEY), "adresse": "konto-beispiel-1@instanz",
                "port": 2201, "schluesseldatei": str(self.wurzel / "id_ed25519")}

    def runner(self, argv, **kw):
        stdin = kw.get("stdin")
        if hasattr(stdin, "read"):
            stdin.read()
        self.sitzungen.append(list(argv))
        return subprocess.CompletedProcess(argv, 255, "", "Host key verification failed.\n")

    def archivieren(self, ziel):
        self.archiviert.append(ziel)
        Path(ziel).write_bytes(tar_im_speicher([("code.py", b"print('commit')\n")], U3BB_COMMIT))

    def beide(self, modell):
        pruefen = fern_lauf.linux_pruefen(modell, LINUX_KENNUNG, U3BB_COMMIT, 60, self.archivieren, self.protokoll.append, runner=self.runner)
        nachweis = fern_lauf.linux_nachweis(modell, LINUX_KENNUNG, runner=self.runner)
        return pruefen, nachweis

    def test_s2_negativ_ohne_schalter_keine_sitzung(self):
        """Am alten Stand rot: `fern_lauf.LINUX_SCHALTER` fehlte; mit dem Eintrag im Modell bauten beide Wege eine Sitzung auf."""
        basis = {"linux_pruefort": [self.eintrag()]}
        for wert in ("fehlt", *self.UNGUELTIG):
            with self.subTest(schalter=wert):
                modell = dict(basis) if wert == "fehlt" else {**basis, fern_lauf.LINUX_SCHALTER: wert}
                self.assertFalse(fern_lauf.linux_ein(modell))
                pruefen, nachweis = self.beide(modell)
                self.assertEqual((pruefen["ergebnis"], pruefen["grund"], pruefen["tests"], pruefen["rueckmeldung"]),
                                 ("fehler", fern_lauf.LINUX_SCHALTER_AUS, 0, {}))
                self.assertEqual((nachweis["ergebnis"], nachweis["grund"], nachweis["proben"], nachweis["host_fingerprint"]),
                                 ("fehler", fern_lauf.LINUX_SCHALTER_AUS, [], ""))
                self.assertEqual((self.sitzungen, self.archiviert, self.protokoll), ([], [], []), "keine Sitzung, kein Archiv, kein Protokoll")
        self.assertIn(fern_lauf.LINUX_SCHALTER_AUS, fern_lauf.LINUX_OHNE_ERGEBNIS)
        self.assertNotIn(fern_lauf.LINUX_SCHALTER_AUS, fern_lauf.OHNE_ERGEBNIS, "der Messweg kennt den Schalter nicht")
        # Gegenprobe: genau {"ein": true} gibt den Weg frei; beide enden erst an der Sitzung (Host-Schlüssel), mit dem Port aus dem Eintrag.
        modell = {**basis, fern_lauf.LINUX_SCHALTER: {"ein": True}}
        self.assertTrue(fern_lauf.linux_ein(modell))
        pruefen, nachweis = self.beide(modell)
        self.assertEqual((pruefen["grund"], nachweis["grund"]), ("host_schluessel_abweichend", "host_schluessel_abweichend"))
        self.assertEqual((len(self.sitzungen), len(self.archiviert), len(self.protokoll)), (2, 1, 1))
        self.assertEqual({argv[argv.index("-p") + 1] for argv in self.sitzungen}, {"2201"})

    def test_s2_schalter_nur_aus_der_datei_des_gruenders(self):
        """Am alten Stand rot: `plattformschalter.LINUX_PRUEFORT` fehlte. Ausgeliefert ist der Schalter aus (Datei der Plattform und Modell tragen ihn nicht);
        nur genau {"ein": true} aus plattformschalter.json schaltet ihn ein, ein Schlüssel gleichen Namens im Modell fällt beim Mischen weg."""
        schalter = fern_lauf.LINUX_SCHALTER
        self.assertEqual(plattformschalter.LINUX_PRUEFORT, schalter)
        self.assertIn(schalter, plattformschalter.NUR_AUS_DER_DATEI)
        self.assertNotIn(schalter, plattformschalter.laden(fern_lauf.HIER), "ausgeliefert aus")
        daten = modell_abschnitte.laden(fern_lauf.HIER.parent / "model")
        self.assertNotIn(schalter, daten)
        self.assertFalse(fern_lauf.linux_ein(plattformschalter.mischen(daten, fern_lauf.HIER)), "das ausgelieferte Gerüst ist aus")
        datei = self.wurzel / plattformschalter.NAME
        # Aus dem Modell zählt er nicht, auch nicht genau {"ein": true}.
        self.assertFalse(fern_lauf.linux_ein(plattformschalter.mischen({**daten, schalter: {"ein": True}}, self.wurzel)))
        for wert in self.UNGUELTIG:
            with self.subTest(datei=wert):
                datei.write_text(json.dumps({schalter: wert}), encoding="utf-8")
                self.assertNotIn(schalter, plattformschalter.laden(self.wurzel))
                self.assertFalse(fern_lauf.linux_ein(plattformschalter.mischen({**daten, schalter: {"ein": True}}, self.wurzel)))
        # Gegenprobe: der Gründer schreibt genau {"ein": true} in die Datei.
        datei.write_text(json.dumps({schalter: {"ein": True}}), encoding="utf-8")
        self.assertEqual(plattformschalter.laden(self.wurzel)[schalter], {"ein": True})
        self.assertTrue(fern_lauf.linux_ein(plattformschalter.mischen(daten, self.wurzel)))


class U3bbModell(unittest.TestCase):
    """U3bb k2 und Festlegung 5: `linux_pruefort` im echten Modell mit den Werten der Messung U3ba-M2, und die Kennung kollidiert mit keinem anderen Eintrag."""

    SOLL = {"kennung": "rechner-beispiel-1", "betriebssystem": "linux-wsl2",
            "host_schluessel": "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIBIAvp77xq8uLsN7cIjRx4fsKM6OgllNJp6f2JA96b8k",
            "host_fingerprint": "SHA256:/enWL4nArPH/9MlzGTnV2ZSbl/rahZppwlG1x8pi9lk", "adresse": "konto-beispiel-1@192.0.2.1", "port": 2201,
            "schluesseldatei": "~/.ssh/beispiel1_ed25519"}

    def daten(self):
        return modell_abschnitte.laden(fern_lauf.HIER.parent / "model")

    # k2
    def test_s2_linux_pruefort_im_modell(self):
        """Am alten Stand rot: `linux_pruefort` fehlte im Modell."""
        daten = self.daten()
        self.assertEqual(daten.get("linux_pruefort"), [self.SOLL])
        [eintrag] = daten["linux_pruefort"]
        ssh_pruefen = fern_lauf.pruefskript()
        self.assertEqual(ssh_pruefen.fingerprint(eintrag["host_schluessel"]), eintrag["host_fingerprint"], "Fingerprint passt zum Host-Schlüssel")
        self.assertIs(ssh_pruefen.eintrag({"messrechner": daten["linux_pruefort"]}, "rechner-beispiel-1"), eintrag)
        self.assertTrue(ssh_pruefen.ADRESSE.fullmatch(eintrag["adresse"]))
        self.assertEqual(eintrag["adresse"].partition("@")[0], linux.SSH_KONTO)
        self.assertEqual(fern_lauf.linux_port(eintrag), 2201)
        # Zusammen mit org-linux, nicht in vor_zustimmung.
        self.assertEqual([p["id"] for p in daten["pruefungen"] if p["id"] == "org-linux"], ["org-linux"])
        for zeile in daten["produkt_pruefungen"]:
            self.assertNotIn("org-linux", zeile.get("vor_zustimmung", []))
        # Gegenprobe: Mit dem Modell im Speicher geht der Aufruf an die Adresse und den Port aus dem Modell, aber nur mit dem Schalter des Gründers
        # (Nachbesserung Runde 3). Das echte Modell allein trägt ihn nicht: ausgeliefert aus, keine Sitzung.
        gesehen = []

        def runner(argv, **kw):
            gesehen.append(list(argv))
            return subprocess.CompletedProcess(argv, 255, "", "Host key verification failed.\n")

        self.assertNotIn(fern_lauf.LINUX_SCHALTER, daten)
        self.assertEqual(fern_lauf.linux_nachweis(daten, "rechner-beispiel-1", runner=runner)["grund"], fern_lauf.LINUX_SCHALTER_AUS)
        self.assertEqual(gesehen, [], "ausgeliefert keine Sitzung")
        with tempfile.TemporaryDirectory() as ordner:
            (Path(ordner) / plattformschalter.NAME).write_text(json.dumps({plattformschalter.LINUX_PRUEFORT: {"ein": True}}), encoding="utf-8")
            gemischt = plattformschalter.mischen(daten, ordner)
        self.assertEqual(fern_lauf.linux_nachweis(gemischt, "rechner-beispiel-1", runner=runner)["grund"], "host_schluessel_abweichend")
        [argv] = gesehen
        self.assertEqual(argv[argv.index("-p") + 1], "2201")
        self.assertIn("konto-beispiel-1@192.0.2.1", argv)
        self.assertIn("HostKeyAlias=coase-rechner-beispiel-1", argv)

    # Festlegung 5
    def test_s5_kennung_kollidiert_nicht(self):
        """Am alten Stand rot: `linux_pruefort` fehlte (kein Eintrag, nichts zu vergleichen). Die Kennung des Linux-Prüforts ist weder eine Kennung (der
        Hostname) eines Messrechners noch die eines anderen Eintrags, ohne Beachtung der Groß- und Kleinschreibung; die Messrechner sind unverändert."""
        daten = self.daten()
        linux_kennungen = [e["kennung"] for e in daten["linux_pruefort"]]
        mess_kennungen = [e["kennung"] for e in daten["messrechner"]]
        self.assertTrue(linux_kennungen)
        self.assertEqual(mess_kennungen, ["rechner-beispiel-2", "rechner-beispiel-3"], "Messrechner-Kennungen unverändert")
        alle = [k.casefold() for k in (*linux_kennungen, *mess_kennungen)]
        self.assertEqual(len(alle), len(set(alle)), "keine Kennung doppelt")
        for kennung in linux_kennungen:
            with self.subTest(kennung=kennung):
                self.assertNotIn(kennung.casefold(), {k.casefold() for k in mess_kennungen})
                # Der Messweg findet die Instanz nicht, der Linux-Weg keinen Messrechner.
                with self.assertRaises(fern_lauf.pruefskript().Abgewiesen):
                    fern_lauf.pruefskript().eintrag({"messrechner": daten["messrechner"]}, kennung)
        for kennung in mess_kennungen:
            with self.assertRaises(fern_lauf.pruefskript().Abgewiesen):
                fern_lauf.pruefskript().eintrag({"messrechner": daten["linux_pruefort"]}, kennung)
        # Gegenprobe: eine Kennung, die nur in der Schreibweise von einem Messrechner abweicht, fiele auf.
        doppelt = [k.casefold() for k in ("rechner-beispiel-2", *mess_kennungen)]
        self.assertNotEqual(len(doppelt), len(set(doppelt)))


if __name__ == "__main__":
    unittest.main()
