"""U12b (Umzug Mac → Main): Fernlauf ohne Docker auf der Firmenseite. Unter linux, wsl und unbekannter Betriebsart läuft am Firmenrechner kein `docker`;
es geht nie ein Image hinüber, der Messrechner nimmt das Image, das er selbst hält, und prüft es gegen den Pin (`messrechner._image_am_rechner`, unverändert
seit U18). Fehlt der Pin in seiner Liste, endet der Lauf ohne Sitzung als `image_nicht_am_rechner`. Unter macos bleibt alles wie in U18.

Der Rechner ist der aus `test_fern_lauf.U18Rechner` (echtes `messrechner.main` hinter nachgestelltem ssh). Am Firmenrechner scheitert hier jeder Aufruf von
`docker` wie auf Main (FileNotFoundError). An echter Hardware prüft dieser Test nichts."""
import io
import tarfile
import unittest
from unittest import mock

from hilfe import FirmaTest  # setzt sys.path auf plattformen/

import container_lauf
import fern_lauf
import kern
import messlauf
from test_fern_lauf import ARM, BEFEHL, DIGEST, IMAGE_BYTES, KENNUNG, MODELL, U18Rechner

ANDERER = "sha256:" + "e" * 64


class OhneDocker(U18Rechner):
    """Wie `U18Rechner`, aber die Firmenseite läuft unter wsl und hat kein docker (jeder Aufruf scheitert und steht in `mac_docker`). Keine Tests."""

    def setUp(self):
        super().setUp()
        p = mock.patch.object(kern, "betriebsart", return_value="wsl"); p.start(); self.addCleanup(p.stop)

    def runner_u18(self, argv, **kw):
        if argv[0] == "docker":
            self.mac_docker.append(argv)
            self.folge.append("docker")
            raise FileNotFoundError(2, "No such file or directory", "docker")
        return super().runner_u18(argv, **kw)

    def ohne_docker_messen(self, vorhanden, **kw):
        return self.messen(runner=self.runner_u18, vorhanden=vorhanden, **kw)

    def leeren(self):
        for liste in (self.ssh, self.protokoll, self.docker, self.mac_docker, self.folge):
            liste.clear()


class BisZurUebertragung(OhneDocker):
    """k1: Unter linux/wsl ohne docker kommt ein Fernlauf bis zur Übertragung, ohne Image und ohne docker am Firmenrechner."""

    def pruefen_gesendet(self, ergebnis):
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"], ergebnis["image_digest"]), ("gruen", "", DIGEST))
        self.assertEqual(self.mac_docker, [])  # kein docker save, kein image inspect am Firmenrechner
        [(argv, sendung, _)] = self.ssh
        self.assertEqual(argv[-1], fern_lauf.BEFEHL)
        kopf = self.kopf_gesendet()
        self.assertEqual((kopf["image_bytes"], kopf["image_vorhanden"], kopf["image_digest"]), (0, True, DIGEST))
        rest = sendung.partition(b"\n")[2]
        self.assertEqual(len(rest), kopf["archiv_bytes"])
        self.assertNotIn(IMAGE_BYTES, sendung)
        with tarfile.open(fileobj=io.BytesIO(rest), mode="r:") as tar:
            self.assertEqual(tar.pax_headers["comment"], self.commit)
        [eintrag] = self.protokoll
        self.assertEqual([t["art"] for t in eintrag["teile"]], ["kopf", "archiv"])
        self.assertEqual(eintrag["bytes_gesamt"], len(sendung))
        self.assertNotIn("load", [a[1] for a in self.docker])  # der Rechner lädt nichts, er nimmt sein Image
        self.assertIn(DIGEST, next(a for a in self.docker if a[1] == "run"))

    def test_s1_linux_und_wsl_ohne_docker_bis_zur_uebertragung(self):
        for art in ("wsl", "linux"):
            for vorhanden in (None, [ARM, DIGEST]):  # Liste unbekannt oder mit dem Pin
                with self.subTest(art=art, vorhanden=vorhanden):
                    self.leeren()
                    with mock.patch.object(kern, "betriebsart", return_value=art):
                        self.pruefen_gesendet(self.ohne_docker_messen(vorhanden))

    def test_s1_betriebsart_unbekannt_wie_ohne_docker(self):
        with mock.patch.object(kern, "betriebsart", side_effect=kern.Verweigert("betriebsart_unbekannt")):
            self.pruefen_gesendet(self.ohne_docker_messen(None))


class FalscherPin(OhneDocker):
    """k2 mit Festlegung 2: Passt der Pin nicht, wird abgewiesen, mit eigenem Grund und auf der Seite, die das Image hat. Keine Lockerung."""

    def abgewiesen(self, grund, vorhanden, **kw):
        ergebnis = self.ohne_docker_messen(vorhanden, **kw)
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"], ergebnis["image_digest"]), ("fehler", grund, ""))
        self.assertIn(grund, messlauf.OHNE_ERGEBNIS)  # nie ein Urteil über den Commit
        self.assertEqual(self.mac_docker, [])
        self.assertNotIn("run", [a[1] for a in self.docker])  # kein Container ohne passendes Image

    def test_s2_negativ_pin_fehlt_am_rechner_eigener_grund(self):
        for vorhanden in ([], [ARM], (ANDERER,), frozenset({ARM})):
            with self.subTest(vorhanden=vorhanden):
                self.leeren()
                self.abgewiesen(fern_lauf.OHNE_IMAGE, vorhanden)
                self.assertEqual((self.ssh, self.protokoll), ([], []))  # keine Sitzung, nichts geht hinüber
        self.assertEqual(fern_lauf.OHNE_IMAGE, "image_nicht_am_rechner")
        self.assertIn(fern_lauf.OHNE_IMAGE, fern_lauf.OHNE_ERGEBNIS)
        self.assertNotEqual(fern_lauf.OHNE_IMAGE, "rechner_nicht_erreichbar")

    def test_s2_negativ_falsches_image_am_rechner_abgewiesen(self):
        for vorhanden in (None, [DIGEST]):
            for lokal in (ANDERER, ""):  # anderes Image unter dem Digest, oder keins
                with self.subTest(vorhanden=vorhanden, lokal=lokal):
                    self.leeren()
                    self.geladen_als = lokal
                    self.abgewiesen("image_nicht_bereit", vorhanden)
                    self.assertEqual(len(self.ssh), 1)
                    self.assertEqual(self.kopf_gesendet()["image_vorhanden"], True)
            self.geladen_als = DIGEST
            with self.subTest(vorhanden=vorhanden, architektur="arm64"):
                self.leeren()
                self.image_am_rechner = "arm64"
                self.abgewiesen("architektur_abweichend", vorhanden)
                self.image_am_rechner = "amd64"

    def test_s2_negativ_falscher_pin_im_modell(self):
        modell = {**MODELL, "messimage": {"digests": {"arm64": ARM, "amd64": ANDERER}}}
        self.abgewiesen(fern_lauf.OHNE_IMAGE, [DIGEST], modell=modell)  # der Rechner hat das Image, aber nicht den Pin
        self.assertEqual(self.ssh, [])
        self.leeren()
        self.abgewiesen("image_nicht_bereit", None, modell=modell)  # unbekannt: der Rechner misst Id gegen den Pin
        self.assertEqual(self.kopf_gesendet()["image_digest"], ANDERER)


class MacUnveraendert(U18Rechner):
    """k3: Unter macos wie U18; die Weiche ohne Docker wird nur gefragt, wenn das Image mitgehen müsste."""

    def test_s3_macos_fragt_die_weiche_nur_ohne_pin_und_sendet_wie_bisher(self):
        weiche = mock.patch.object(container_lauf, "docker_auf_diesem_rechner", wraps=container_lauf.docker_auf_diesem_rechner)
        with weiche as gefragt:
            ergebnis = self.messen(runner=self.runner_u18, vorhanden=None)
        self.assertEqual((ergebnis["ergebnis"], ergebnis["image_digest"]), ("gruen", DIGEST))
        self.assertEqual(gefragt.call_count, 1)
        kopf = self.kopf_gesendet()
        self.assertEqual((kopf["image_bytes"], kopf["image_vorhanden"]), (len(IMAGE_BYTES), False))
        self.assertIn("save", [t for a in self.mac_docker for t in a])
        self.ssh.clear()
        with weiche as gefragt:
            ergebnis = self.messen(runner=self.runner_u18, vorhanden=[DIGEST])
        self.assertEqual((ergebnis["ergebnis"], gefragt.call_count), ("gruen", 0))
        self.assertEqual(self.kopf_gesendet()["image_vorhanden"], True)


class FernMessenOhneDocker(FirmaTest):
    """k1 und k2 im Messlauf (`messlauf.fern_messen`): erst die Abfrage, dann ohne Image senden oder mit eigenem Grund abbrechen."""

    def lauf(self, images=None, abfrage_scheitert=False):
        fern = OhneDocker()
        fern.setUp()
        self.addCleanup(fern.doCleanups)
        if images is not None:
            fern.images_rechner = images
        if abfrage_scheitert:
            def wirft(argv):
                raise OSError("ssh scheitert")
            fern.abfrage_antwort = wirft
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

    def test_s1_fern_messen_unter_wsl_ohne_docker(self):
        fern, ergebnis = self.lauf(abfrage_scheitert=True)  # die Abfrage gibt keine Auskunft
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"], ergebnis["image_digest"]), ("gruen", "", DIGEST))
        self.assertEqual(fern.folge, ["abfrage", "messen"])  # kein docker am Firmenrechner
        daten = self.letzter(messlauf.UEBERTRAGUNG)["daten"]
        self.assertEqual([t["art"] for t in daten["teile"]], ["kopf", "archiv"])
        self.assertEqual((daten["kopf"]["image_bytes"], daten["kopf"]["image_vorhanden"]), (0, True))

    def test_s2_negativ_fern_messen_ohne_pin_am_rechner(self):
        fern, ergebnis = self.lauf(images=[ARM])
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"], ergebnis["image_digest"]), ("fehler", fern_lauf.OHNE_IMAGE, ""))
        self.assertEqual(fern.folge, ["abfrage"])  # keine Sitzung `messen`, kein docker
        self.assertIsNone(self.letzter(messlauf.UEBERTRAGUNG))


if __name__ == "__main__":
    unittest.main()

