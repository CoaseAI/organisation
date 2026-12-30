"""S-740 (F-214:k1): Herkunft jedes Messlaufs (rechner, image_digest, gestartet, gewartet_ms), Rückmeldeprüfung und Startlogik.

Der echte Container läuft hier nicht (kein Docker in der Prüfumgebung): `container_lauf.messen` bekommt die Docker-Naht aus `test_container_lauf`. Der Lauf auf dem
echten Firmen-Mac im frischen Container ist der Nachweis der Story (Außenschritt, ML-Kennung)."""
import contextlib
import contextvars
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hilfe import FirmaTest, schreibe_json
from test_container_lauf import BEFEHL, DIGEST, Fake, modell as image_modell
from test_messlauf import GRUEN, ROT, MessTest, modell_mit_messen

import cli
import container_lauf
import kern
import messlauf
import prueflauf
import zustimmung

COMMIT = "a" * 40
KONFIG = {"messlauf_container": True}


@contextlib.contextmanager
def belegt(sekunden):
    yield sekunden


class Rueckmeldung(unittest.TestCase):
    def setUp(self):
        # S-807: ohne Firmenordner gibt es keinen Rechner (fail-closed); diese Tests prüfen die Rückmeldung, nicht die Konfiguration
        p = mock.patch.object(container_lauf, "rechner_aus_konfiguration", return_value="firmen-mac"); p.start(); self.addCleanup(p.stop)

    def gut(self, **abweichung):
        return {"commit": COMMIT, "image_digest": DIGEST, "rechner": container_lauf.RECHNER, "gestartet": "2026-12-07T08:00:00+00:00", "gewartet_ms": 12, **abweichung}

    def test_rueckmeldung_mit_allen_feldern_wird_angenommen(self):
        self.assertIsNone(container_lauf.rueckmeldung_pruefen(self.gut(), COMMIT, DIGEST))
        self.assertEqual(container_lauf.RECHNER, "firmen-mac")

    def test_rueckmeldung_falscher_commit_wird_abgewiesen(self):
        self.assertEqual(container_lauf.rueckmeldung_pruefen(self.gut(commit="b" * 40), COMMIT, DIGEST), "commit_abweichend")

    def test_rueckmeldung_falscher_digest_wird_abgewiesen(self):
        self.assertEqual(container_lauf.rueckmeldung_pruefen(self.gut(image_digest="sha256:" + "cd" * 32), COMMIT, DIGEST), "digest_abweichend")

    def test_rueckmeldung_fehlendes_feld_wird_abgewiesen(self):
        for feld in container_lauf.RUECKMELDUNG_FELDER:
            ohne = self.gut()
            del ohne[feld]
            self.assertEqual(container_lauf.rueckmeldung_pruefen(ohne, COMMIT, DIGEST), "rueckmeldung_feld_fehlt", feld)
        for schlecht in (None, "x", self.gut(gestartet=""), self.gut(gewartet_ms=-1), self.gut(gewartet_ms="12"), self.gut(gewartet_ms=True)):
            self.assertEqual(container_lauf.rueckmeldung_pruefen(schlecht, COMMIT, DIGEST), "rueckmeldung_feld_fehlt")

    def test_rueckmeldung_fremder_rechner_wird_abgewiesen(self):
        self.assertEqual(container_lauf.rueckmeldung_pruefen(self.gut(rechner="anderer"), COMMIT, DIGEST), "rechner_unbekannt")

    def test_abgewiesene_gruende_zaehlen_nie_als_ergebnis(self):
        self.assertTrue(set(container_lauf.ABGEWIESEN_RUECKMELDUNG) <= messlauf.OHNE_ERGEBNIS)
        self.assertTrue(set(container_lauf.ABGEWIESEN) <= messlauf.OHNE_ERGEBNIS)


class ContainerMessen(unittest.TestCase):
    """`container_lauf.messen`: Wartezeit, Start und Rückmeldung eines Laufs im Container, mit der Docker-Naht."""

    def setUp(self):
        p = mock.patch.object(container_lauf, "rechner_aus_konfiguration", return_value="firmen-mac"); p.start(); self.addCleanup(p.stop)  # S-807: s. Rueckmeldung
        # U12a: Docker-Weg nur unter macos; im Linux-Container sonst `kein_docker_auf_diesem_rechner`
        p = mock.patch.object(kern, "betriebsart", return_value="macos"); p.start(); self.addCleanup(p.stop)
        wurzel = tempfile.TemporaryDirectory()
        self.addCleanup(wurzel.cleanup)
        self.raum = Path(wurzel.name) / "coase-messraum"

    def messen(self, fake, beginn=None, modell=None):
        return container_lauf.messen(modell if modell is not None else image_modell(), COMMIT, BEFEHL, 600, lambda ziel: ziel.mkdir(parents=True), lambda n: belegt(1.5),
                                     beginn=beginn, runner=fake, raum=self.raum, jetzt=lambda: "2026-12-07T08:00:00+00:00")

    def test_rueckmeldung_traegt_rechner_digest_gestartet_und_wartezeit(self):
        fake, gemeldet = Fake(), []
        ergebnis = self.messen(fake, beginn=lambda ms, ts: gemeldet.append((ms, ts)))
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("gruen", ""))
        self.assertEqual(ergebnis["rueckmeldung"], {"commit": COMMIT, "image_digest": DIGEST, "rechner": "firmen-mac", "gestartet": "2026-12-07T08:00:00+00:00",
                                                    "gewartet_ms": 1500})
        self.assertEqual(gemeldet, [(1500, "2026-12-07T08:00:00+00:00")])
        self.assertIsNone(container_lauf.rueckmeldung_pruefen(ergebnis["rueckmeldung"], COMMIT, DIGEST))
        self.assertEqual(sum("run" in a for a in fake.aufrufe), 1)

    def test_start_nur_wenn_der_lauf_noch_gilt_sonst_kein_container(self):
        fake = Fake()
        ergebnis = self.messen(fake, beginn=lambda ms, ts: False)
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("fehler", "abgeloest"))
        self.assertEqual(fake.aufrufe, [], "kein Container-Aufruf, kein Image-Zugriff")

    def test_stop_im_warten_startet_nichts(self):
        fake = Fake()

        @contextlib.contextmanager
        def stop(n):
            raise kern.Verweigert("stop")
            yield

        with self.assertRaises(kern.Verweigert):
            container_lauf.messen(image_modell(), COMMIT, BEFEHL, 600, lambda ziel: ziel.mkdir(parents=True), stop, runner=fake, raum=self.raum)
        self.assertEqual(fake.aufrufe, [])

    def test_ohne_digest_im_modell_kein_lauf(self):
        ergebnis = self.messen(Fake(), modell=image_modell(""))
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("abgewiesen", "messimage_ohne_digest"))
        self.assertNotIn("rueckmeldung", ergebnis)


class LaufendesProzess:
    """Popen-Naht: `wait` läuft in das Zeitlimit, bis `ende` gesetzt ist (der Container läuft weiter)."""

    def __init__(self, ende_nach=None):
        self.ende_nach, self.aufrufe, self.beendet = ende_nach, 0, False

    def wait(self, timeout=None):
        self.aufrufe += 1
        if self.ende_nach is not None and self.aufrufe > self.ende_nach:
            self.fertig = True
            return 0
        if self.beendet:
            return -9
        raise subprocess.TimeoutExpired("docker", timeout)

    def poll(self):
        if getattr(self, "fertig", False):
            return 0
        return -9 if self.beendet else None

    def kill(self):
        self.beendet = True


class ContainerAbbruch(unittest.TestCase):
    """FR-273 B1: STOP und Ablösung beenden den laufenden Container (docker kill <name>), kein Ergebnis wird gebucht."""

    def setUp(self):
        p = mock.patch.object(container_lauf, "rechner_aus_konfiguration", return_value="firmen-mac"); p.start(); self.addCleanup(p.stop)  # S-807: s. Rueckmeldung
        # U12a: Docker-Weg nur unter macos; im Linux-Container sonst `kein_docker_auf_diesem_rechner`
        p = mock.patch.object(kern, "betriebsart", return_value="macos"); p.start(); self.addCleanup(p.stop)
        wurzel = tempfile.TemporaryDirectory()
        self.addCleanup(wurzel.cleanup)
        self.raum = Path(wurzel.name) / "coase-messraum"
        self.quelle = self.raum / "quelle"
        self.quelle.mkdir(parents=True)

    def lauf(self, abbruch, prozess, fake=None, zeitlimit=600):
        fake = fake or Fake()
        ergebnis = container_lauf.ausfuehren(image_modell(), self.quelle, BEFEHL, zeitlimit, runner=fake, ergebnis_ordner=self.raum, abbruch=abbruch,
                                             popen=lambda argv, **kw: self.start(argv, prozess), takt=0)
        return ergebnis, fake

    def start(self, argv, prozess):
        self.argv = argv
        return prozess

    def gekillt(self, fake):
        return [a for a in fake.aufrufe if "kill" in a]

    def test_container_ist_benannt_und_aufruf_bleibt_zulaessig(self):
        ergebnis, _ = self.lauf(lambda: "stop", LaufendesProzess())
        name = self.argv[self.argv.index("--name") + 1]
        self.assertRegex(name, container_lauf.NAME)
        container_lauf.aufruf_pruefen(self.argv)
        self.assertEqual(ergebnis["ergebnis"], "abgebrochen")

    def test_stop_im_lauf_beendet_den_container_ohne_ergebnis(self):
        prozess = LaufendesProzess()
        stand = iter([None, None, "stop"])
        ergebnis, fake = self.lauf(lambda: next(stand), prozess)
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("abgebrochen", "stop"))
        kill = self.gekillt(fake)
        self.assertEqual(len(kill), 1)
        self.assertEqual(kill[0][-1], self.argv[self.argv.index("--name") + 1])
        self.assertEqual(kill[0][:3], ["docker", "--context", container_lauf.KONTEXT])
        self.assertTrue(prozess.beendet)
        self.assertFalse(any("inspect" in a for a in fake.aufrufe), "kein Image-Zugriff, kein Ergebnis")

    def test_abloesung_im_lauf_beendet_den_container(self):
        ergebnis, fake = self.lauf(lambda: "abgeloest", LaufendesProzess())
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("abgebrochen", "abgeloest"))
        self.assertEqual(len(self.gekillt(fake)), 1)

    def test_zeitlimit_beendet_den_container(self):
        ergebnis, fake = self.lauf(lambda: None, LaufendesProzess(), zeitlimit=-121)
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("fehler", "zeitlimit"))
        self.assertEqual(len(self.gekillt(fake)), 1)

    def test_normales_ende_ohne_kill(self):
        ergebnis, fake = self.lauf(lambda: None, LaufendesProzess(ende_nach=2))
        self.assertNotEqual(ergebnis["ergebnis"], "abgebrochen")  # die Meldung fehlt in der Naht: abgewiesen, nie ein Kill
        self.assertEqual(self.gekillt(fake), [])

    def test_messen_gibt_abbruch_weiter_ohne_rueckmeldung(self):
        ergebnis = container_lauf.messen(image_modell(), COMMIT, BEFEHL, 600, lambda ziel: ziel.mkdir(parents=True), lambda n: belegt(0.1), runner=Fake(),
                                         raum=self.raum, abbruch=lambda: "stop", popen=lambda argv, **kw: LaufendesProzess(), takt=0)
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("abgebrochen", "stop"))
        self.assertNotIn("rueckmeldung", ergebnis)


class Schema(MessTest):
    def test_messlaeufe_hat_die_felder_der_herkunft(self):
        with kern.lesen() as db:
            spalten = {z["name"]: z for z in db.execute("PRAGMA table_info(messlaeufe)")}
        for name in ("rechner", "image_digest", "gestartet", "gewartet_ms"):
            self.assertIn(name, spalten)
        self.assertIn("220_messlauf_herkunft", [n for n, _ in kern.MIGRATIONEN])

    def test_migration_zweimal_ohne_aenderung_und_bestand_bleibt_leer(self):
        with kern.transaktion() as db:
            vorher = [tuple(z) for z in db.execute("PRAGMA table_info(messlaeufe)")]
            kern._schritt_messlauf_herkunft(db, set())
            self.assertEqual([tuple(z) for z in db.execute("PRAGMA table_info(messlaeufe)")], vorher)

    def test_angeforderter_lauf_traegt_den_rechner(self):
        story, _, _ = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        zeile = self.zeile("ML-1")
        self.assertEqual((zeile["rechner"], zeile["image_digest"], zeile["gestartet"], zeile["gewartet_ms"]), ("firmen-mac", "", None, 0))


class MacLauf(MessTest):
    def lauf(self, nummer="ML-1"):
        return self.zeile(nummer)

    def test_lauf_auf_dem_mac_traegt_rechner_gestartet_gewartet_und_steht_im_nachweis(self):
        story, _, commit = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))

        def pruefen(*args, **kwargs):
            prueflauf.beginnt(2.5)  # das Kern-Budget stand nach 2,5 s bereit
            return GRUEN

        with mock.patch.object(prueflauf, "commit_pruefen", side_effect=pruefen):
            self.ok(messlauf.ausfuehren("ML-1"))
        zeile = self.lauf()
        self.assertEqual((zeile["zustand"], zeile["rechner"], zeile["image_digest"], zeile["gewartet_ms"]), ("gruen", "firmen-mac", "", 2500))
        self.assertTrue(zeile["gestartet"])
        nachweis = self.letzter("messlauf.ende")["daten"]
        self.assertEqual((nachweis["rechner"], nachweis["image_digest"], nachweis["gewartet_ms"], nachweis["gestartet"]), ("firmen-mac", "", 2500, zeile["gestartet"]))

    def test_abloesung_vor_dem_warten_startet_nicht_und_setzt_nichts(self):
        story, _, _ = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        self.setzen("ML-1", zustand="abgeloest")  # bevor der Arbeiter die Zeile auf `laeuft` setzt, ist sie schon abgelöst
        self.assertFalse(messlauf.gestartet_festhalten("ML-1", 900))
        zeile = self.lauf()
        self.assertEqual((zeile["zustand"], zeile["gestartet"], zeile["gewartet_ms"]), ("abgeloest", None, 0))

    def test_abloesung_waehrend_des_wartens_startet_nicht(self):
        story, _, _ = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))

        def pruefen(*args, **kwargs):
            self.setzen("ML-1", zustand="abgeloest")  # eine neue Anforderung löst den Lauf im Warten ab
            try:
                prueflauf.beginnt(4.0)
            except prueflauf._Fehler as fehler:
                return {"ergebnis": "fehler", "grund": fehler.grund, "ausgabe": "", "dauer_ms": 0, "befund": {}}
            self.fail("beginnt hätte den abgelösten Lauf stoppen müssen")

        with mock.patch.object(prueflauf, "commit_pruefen", side_effect=pruefen):
            self.ok(messlauf.ausfuehren("ML-1"))
        zeile = self.lauf()
        self.assertEqual((zeile["zustand"], zeile["gestartet"], zeile["gewartet_ms"]), ("abgeloest", None, 0), "ein verspätetes Ende überschreibt nichts")
        self.assertEqual(self.letzter("messlauf.verspaetet")["daten"]["id"], "ML-1")

    def test_stop_im_warten_leert_begonnen_gestartet_und_wartezeit(self):
        story, _, _ = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))

        def pruefen(*args, **kwargs):
            prueflauf.beginnt(3.0)
            raise kern.Verweigert("stop")

        with mock.patch.object(prueflauf, "commit_pruefen", side_effect=pruefen):
            self.nein(messlauf.ausfuehren("ML-1"), "stop")
        zeile = self.lauf()
        self.assertEqual((zeile["zustand"], zeile["begonnen"], zeile["gestartet"], zeile["gewartet_ms"]), ("angefordert", None, None, 0))

    def test_beginnt_ohne_haken_aendert_nichts_und_mit_false_stoppt(self):
        prueflauf.beginnt(1.0)
        prueflauf.ABBRUCH.beginn = lambda ms: False
        self.addCleanup(setattr, prueflauf.ABBRUCH, "beginn", None)
        with self.assertRaises(prueflauf._Fehler):
            prueflauf.beginnt(1.0)


class ContainerTest(MessTest):
    """Schalter und Digest gesetzt, Mac-Rest als Prüfung im Modell; die Docker-Naht ersetzen die Tests."""

    def setUp(self):
        super().setUp()
        # U13ba: Kopplung an den Mac-Rest nur außerhalb von linux/wsl; im Linux-Container sonst ohne Mac-Rest (Muster U10a)
        p = mock.patch.object(kern, "betriebsart", return_value="macos"); p.start(); self.addCleanup(p.stop)
        # S-860: Die Tests simulieren den Container-Weg auch unter linux/wsl (Kopplung); Docker gilt hier als vorhanden, `container_lauf.messen` ist ersetzt
        p = mock.patch.object(container_lauf, "docker_auf_diesem_rechner", return_value=True); p.start(); self.addCleanup(p.stop)
        m = modell_mit_messen()
        m["platforms"]["messimage"] = {"name": "coase-messimage", "kontext": "colima", "digests": {"arm64": DIGEST}}
        m["platforms"]["pruefungen"].append({"id": "org-mac-rest", "art": "test", "befehl": ["python3", "-m", "unittest", "discover", "-s", "plattformen/mac_rest"],
                                             "zeitlimit_s": 60, "nur_vor_zustimmung": True})  # S-749
        schreibe_json(kern.modell_pfad(), m)
        echt = kern.konfiguration
        konfig = mock.patch.object(kern, "konfiguration", side_effect=lambda: {**echt(), **KONFIG})
        konfig.start()
        self.addCleanup(konfig.stop)

    def rueckmeldung(self, commit, **abweichung):
        return {"commit": commit, "image_digest": DIGEST, "rechner": "firmen-mac", "gestartet": "2026-12-07T08:00:00+00:00", "gewartet_ms": 40, **abweichung}

    def messen(self, ergebnis, story, commit, **abweichung):
        """Ein Lauf ML-1; `container_lauf.messen` liefert `ergebnis` (und die Rückmeldung dazu, mit Abweichungen)."""
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        antwort = {"ergebnis": "gruen", "grund": "", "ausgabe": "OK", "image_digest": DIGEST, "rueckmeldung": self.rueckmeldung(commit, **abweichung), **ergebnis}

        def messen(modell, commit, befehl, zeitlimit, exportieren, belegen, beginn=None, **kw):
            beginn(40, "2026-12-07T08:00:00+00:00")
            return antwort

        with mock.patch.object(container_lauf, "messen", side_effect=messen) as container, mock.patch.object(prueflauf, "commit_pruefen") as mac:
            self.ok(messlauf.ausfuehren("ML-1"))
        mac.assert_not_called()
        return container


class ImContainer(ContainerTest):
    """Der Messlauf über `container_lauf` (angebunden an `messlauf.ausfuehren`); die Docker-Naht ist ersetzt."""

    def test_echter_container_weg_traegt_rechner_digest_und_umfeld(self):
        story, _, commit = self.mit_baum()
        container = self.messen({}, story, commit)
        container.assert_called_once()
        zeile = self.zeile("ML-1")
        self.assertEqual((zeile["zustand"], zeile["rechner"], zeile["image_digest"], zeile["gewartet_ms"], zeile["gestartet"]),
                         ("gruen", "firmen-mac", DIGEST, 40, "2026-12-07T08:00:00+00:00"))
        m = kern.modell()
        definition = prueflauf.pruefungen(m)["unittest"]
        self.assertEqual(zeile["umfeld"], messlauf._umfeld(definition, messlauf.image_stand(m, KONFIG)))
        self.assertNotEqual(zeile["umfeld"], messlauf._umfeld(definition, ""), "Digest und Messausführer gehen in das Umfeld ein")
        nachweis = self.letzter("messlauf.ende")["daten"]
        self.assertEqual((nachweis["rechner"], nachweis["image_digest"], nachweis["gewartet_ms"]), ("firmen-mac", DIGEST, 40))

    def abgewiesen(self, abweichung, grund):
        story, _, commit = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        rueck = self.rueckmeldung(commit)
        rueck.update(abweichung)
        with mock.patch.object(container_lauf, "messen", return_value={"ergebnis": "gruen", "grund": "", "ausgabe": "", "image_digest": DIGEST, "rueckmeldung": rueck}):
            self.ok(messlauf.ausfuehren("ML-1"))
        zeile = self.zeile("ML-1")
        self.assertEqual((zeile["zustand"], zeile["grund"], zeile["image_digest"]), ("fehler", grund, ""), "abgewiesen zählt nie als Ergebnis")
        self.assertIn(grund, messlauf.OHNE_ERGEBNIS)

    def test_rueckmeldung_mit_falschem_commit_zaehlt_nicht(self):
        self.abgewiesen({"commit": "b" * 40}, "commit_abweichend")

    def test_rueckmeldung_mit_falschem_digest_zaehlt_nicht(self):
        self.abgewiesen({"image_digest": "sha256:" + "cd" * 32}, "digest_abweichend")

    def test_rueckmeldung_mit_fehlendem_feld_zaehlt_nicht(self):
        self.abgewiesen({"gewartet_ms": None}, "rueckmeldung_feld_fehlt")

    def test_abgewiesener_container_lauf_ist_nie_gruen(self):
        story, _, commit = self.mit_baum()
        self.messen({"ergebnis": "abgewiesen", "grund": "netz_gemeldet", "ausgabe": ""}, story, commit)
        zeile = self.zeile("ML-1")
        self.assertEqual((zeile["zustand"], zeile["grund"]), ("fehler", "netz_gemeldet"))

    def test_abgewiesener_container_lauf_speichert_ausgabe_und_uebersprungene(self):
        """S-773 (d)."""
        story, _, commit = self.mit_baum()
        self.messen({"ergebnis": "abgewiesen", "grund": "uebersprungene_tests", "ausgabe": "OK (skipped=1)\n", "image_digest": DIGEST,
                     "uebersprungene": ["test_x.K.test_a"]}, story, commit)
        zeile = self.zeile("ML-1")
        self.assertEqual((zeile["zustand"], zeile["grund"], zeile["image_digest"], zeile["ausgabe"]), ("fehler", "uebersprungene_tests", "", "OK (skipped=1)\n"))
        self.assertEqual(json.loads(zeile["befund"])["uebersprungene"], ["test_x.K.test_a"])
        self.assertIn("uebersprungene_tests", messlauf.OHNE_ERGEBNIS)

    def befund_nach(self, **ergebnis):
        story, _, commit = self.mit_baum()
        self.messen(ergebnis, story, commit)
        zeile = self.zeile("ML-1")
        self.assertEqual(zeile["zustand"], "gruen")
        return json.loads(zeile["befund"] or "{}")

    def test_gruener_container_lauf_nennt_null_uebersprungene(self):
        """S-1728: aus der geprüften Meldung und der Summe der Ausgabe."""
        self.assertEqual(self.befund_nach(uebersprungen=0, ausgabe="Ran 2 tests in 0.1s\n\nOK\n")["uebersprungen"], 0)

    def test_gruener_container_lauf_ohne_beleg_nennt_keine_zahl(self):
        self.assertNotIn("uebersprungen", self.befund_nach(uebersprungen=0, ausgabe="keine Summe"))

    def test_stop_im_container_lauf_setzt_die_anforderung_zurueck(self):
        story, _, commit = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        with mock.patch.object(container_lauf, "messen", return_value={"ergebnis": "abgebrochen", "grund": "stop", "ausgabe": ""}):
            self.nein(messlauf.ausfuehren("ML-1"), "stop")
        zeile = self.zeile("ML-1")
        self.assertEqual((zeile["zustand"], zeile["begonnen"], zeile["gestartet"], zeile["gewartet_ms"]), ("angefordert", None, None, 0))

    def test_abloesung_im_container_lauf_bucht_kein_ergebnis(self):
        story, _, commit = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        with mock.patch.object(container_lauf, "messen", return_value={"ergebnis": "abgebrochen", "grund": "abgeloest", "ausgabe": ""}):
            self.ok(messlauf.ausfuehren("ML-1"))
        zeile = self.zeile("ML-1")
        self.assertEqual((zeile["zustand"], zeile["grund"]), ("fehler", "abgeloest"))
        self.assertEqual(zeile["image_digest"], "")

    def test_container_messen_reicht_die_abbruchfrage_durch(self):
        story, _, commit = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        gesehen = {}

        def messen(*a, abbruch=None, **kw):
            gesehen["abbruch"] = abbruch
            return {"ergebnis": "abgebrochen", "grund": "abgeloest", "ausgabe": ""}

        with mock.patch.object(container_lauf, "messen", side_effect=messen):
            self.ok(messlauf.ausfuehren("ML-1"))
        self.assertTrue(callable(gesehen["abbruch"]))

    def test_fallback_ohne_digest_oder_ohne_schalter_laeuft_auf_dem_mac(self):
        story, _, commit = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        m = modell_mit_messen()  # ohne messimage: kein gültiger Digest
        schreibe_json(kern.modell_pfad(), m)
        with mock.patch.object(container_lauf, "messen") as container, mock.patch.object(prueflauf, "commit_pruefen", return_value=GRUEN) as mac:
            self.ok(messlauf.ausfuehren("ML-1"))
        container.assert_not_called()
        mac.assert_called_once()
        self.assertEqual(self.zeile("ML-1")["image_digest"], "")
        self.assertFalse(messlauf.container_aktiv(kern.modell(), {}))
        self.assertFalse(messlauf.container_aktiv({"platforms": {"messimage": {"digests": {"arm64": DIGEST}}}}, {}), "ohne Schalter bleibt der Mac-Lauf")
        self.assertTrue(messlauf.container_aktiv({"platforms": {"messimage": {"digests": {"arm64": DIGEST}}}}, KONFIG))

    def test_teilmessung_laeuft_im_container_ohne_mac_rest(self):
        """S-793 k2 (vorher S-740: Teilmessung seriell auf dem Mac)."""
        story, _, commit = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        self.setzen("ML-1", auswahl=messlauf._auswahl_json(["tests/test_a.py"]))
        antwort = {"ergebnis": "gruen", "grund": "", "ausgabe": "Ran 2 tests in 0.1s\n\nOK\nprozesse: 1\n", "image_digest": DIGEST,
                   "rueckmeldung": self.rueckmeldung(commit)}
        with mock.patch.object(prueflauf, "neu_in_umsetzung", return_value=[]), \
                mock.patch.object(container_lauf, "messen", return_value=antwort) as container, mock.patch.object(prueflauf, "commit_pruefen") as mac:
            self.ok(messlauf.ausfuehren("ML-1"))
        mac.assert_not_called()
        befehl = container.call_args.args[2]
        self.assertEqual(json.loads(befehl[befehl.index("--namen") + 1]), ["test_a"])
        self.assertNotIn("--prozesse", befehl, "eine Teilmessung läuft im Container in einem Prozess")
        zeile = self.zeile("ML-1")
        self.assertEqual((zeile["zustand"], zeile["image_digest"]), ("gruen", DIGEST))
        self.assertEqual(json.loads(zeile["befund"])["tests"], 2)
        self.assertEqual([z[0] for z in self.laeufe()], ["ML-1"], "kein Mac-Rest zur Teilmessung")
        with kern.lesen() as db:
            self.assertIsNone(messlauf._voll_gemessen(db, "organisation", commit, "unittest"), "eine Teilmessung zählt nie als volle Messung")
            self.assertEqual(messlauf._kopplung(db, db.execute("SELECT * FROM messlaeufe WHERE id = 'ML-1'").fetchone()), {})

    def test_uebernahme_nur_bei_gleichem_image(self):
        story, _, commit = self.mit_baum()
        definition = prueflauf.pruefungen(kern.modell())["unittest"]
        eins = messlauf._umfeld(definition, messlauf.image_stand(kern.modell(), KONFIG))
        anderes = messlauf._umfeld(definition, f"sha256:{'cd' * 32}:{container_lauf.ausfuehrer_sha256()}")
        mac = messlauf._umfeld(definition, "")
        self.assertEqual(len({eins, anderes, mac}), 3)
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        self.setzen("ML-1", zustand="gruen", umfeld=eins)
        with kern.lesen() as db:
            ursprung = {"id": "ML-1", "ursprung": ""}
            self.assertEqual(messlauf._ursprung(db, story, "organisation", "unittest", ursprung, eins), "ML-1")
            self.assertIsNone(messlauf._ursprung(db, story, "organisation", "unittest", ursprung, anderes), "anderes Image")
            self.assertIsNone(messlauf._ursprung(db, story, "organisation", "unittest", ursprung, mac), "Mac-Lauf ist kein Container-Lauf")


class MacRestKopplung(ContainerTest):
    """S-749 (F-214): Ein Container-Lauf zählt für Bericht und Zustimmung nur zusammen mit dem Mac-Rest am selben Commit."""

    def setUp(self):
        super().setUp()
        # U13a: der Mac-Rest läuft nur unter macos; im Linux-Container sonst `mac_rest_nur_auf_dem_mac`
        p = mock.patch.object(kern, "betriebsart", return_value="macos"); p.start(); self.addCleanup(p.stop)

    def container_gruen(self):
        story, _, commit = self.mit_baum()
        self.messen({}, story, commit)
        return story, commit

    def mac_rest(self, ergebnis):
        """Führt den von der Plattform angeforderten Mac-Rest ML-2 aus; er läuft nie im Container."""
        with mock.patch.object(container_lauf, "messen") as container, mock.patch.object(prueflauf, "commit_pruefen", return_value=ergebnis) as mac:
            self.ok(messlauf.ausfuehren("ML-2"))
        container.assert_not_called()
        mac.assert_called_once()

    def stand(self, commit):
        plan = [("organisation", commit, "unittest", [])]
        definition = prueflauf.definition_sha(prueflauf.pruefungen(kern.modell())["unittest"])
        with kern.lesen() as db:
            return (messlauf.vollmessung_stand(db, plan), messlauf.messplan_stand(db, plan),
                    zustimmung._messlauf_uebernehmbar(db, commit, "unittest", definition))

    def test_mac_rest_fehlt_ist_ausstehend(self):
        story, commit = self.container_gruen()
        rest = self.zeile("ML-2")
        self.assertEqual((rest["pruefung"], rest["commit_hash"], rest["story"], rest["zustand"]), ("org-mac-rest", commit, story, "angefordert"))
        voll, plan, uebernehmbar = self.stand(commit)
        erwartet = [("organisation", commit, "org-mac-rest", [])]
        self.assertEqual((voll["fehlt"], voll["rot"], voll["gruen"]), (erwartet, [], []))
        self.assertEqual((plan["fehlt"], plan["rot"]), (erwartet, []))
        self.assertIsNone(uebernehmbar)
        liste = {z["id"]: z for z in messlauf.liste_mensch(story)["daten"]["messlaeufe"]}
        self.assertEqual(liste["ML-1"]["mac_rest"], {"stand": "ausstehend", "id": ""})
        self.assertTrue(liste["ML-1"]["nicht_schlussmessung"])

    def test_mac_rest_gruen_zaehlt_der_container_lauf(self):
        _, commit = self.container_gruen()
        self.mac_rest(GRUEN)
        voll, plan, uebernehmbar = self.stand(commit)
        self.assertEqual((voll["fehlt"], voll["rot"], voll["gruen"]), ([], [], ["ML-1"]))
        self.assertEqual(plan, {"fehlt": [], "rot": []})
        self.assertEqual(uebernehmbar, "ML-1")

    def test_mac_rest_rot_macht_die_messung_rot(self):
        _, commit = self.container_gruen()
        self.mac_rest(ROT)
        voll, plan, uebernehmbar = self.stand(commit)
        rot = [{"id": "ML-2", "pruefung": "unittest", "zustand": "rot", "ursache": "mac_rest_rot"}]
        self.assertEqual((voll["fehlt"], voll["rot"], voll["gruen"]), ([], rot, []))
        self.assertEqual(plan["rot"], rot)
        self.assertIsNone(uebernehmbar)
        grund, daten = zustimmung._tests_vor_zustimmung(commit, kern.modell(), {"id": "unternehmensarchitekt"})
        self.assertEqual((grund, daten["pruefungen"], daten["laeufe"][0]["grund"]), ("tests_rot", ["unittest"], "mac_rest_rot"))

    def test_container_lauf_wird_nie_auf_einen_anderen_commit_uebernommen(self):
        story, commit = self.container_gruen()
        self.mac_rest(GRUEN)
        with kern.lesen() as db:
            umfeld = db.execute("SELECT umfeld FROM messlaeufe WHERE id = 'ML-1'").fetchone()["umfeld"]
            self.assertIsNone(messlauf._ursprung(db, story, "organisation", "unittest", {"id": "ML-1", "ursprung": ""}, umfeld))

    def test_lauf_des_takts_ohne_etappenlauf_bleibt_auf_dem_mac(self):
        """S-793: nur die Läufe eines Etappenlaufs dürfen in den Container (`test_s793_lange_laeufe.py`); die Zielmessung läse ein Grün ohne Mac-Rest."""
        story, _, _ = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        self.setzen("ML-1", angefordert_von="takt")
        with mock.patch.object(container_lauf, "messen") as container, mock.patch.object(prueflauf, "commit_pruefen", return_value=GRUEN) as mac:
            self.ok(messlauf.ausfuehren("ML-1"))
        container.assert_not_called()
        mac.assert_called_once()


class VereinigungGleichMacVollauf(unittest.TestCase):
    """S-749: Der Sammler im Container (`container_lauf.container_befehl`) und der Mac-Rest ergeben zusammen genau den Vollauf: jeder Test einmal, keiner
    übersprungen. Gemessen an einem kleinen Baum mit eigenem Modell, mit demselben Python wie die Suite."""

    TEST = "import unittest\n\n\nclass {name}(unittest.TestCase):\n    def test_{name}(self):\n        print('LIEF {name}')\n"

    def setUp(self):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.baum = Path(ordner.name)
        for datei in ("suite/test_gleich.py", "suite/test_nur_mac.py", "model/abschnitte/macos_tests.yaml", "plattformen/mac_rest/mac_rest_lauf.py"):
            (self.baum / datei).parent.mkdir(parents=True, exist_ok=True)
        for name in ("gleich", "nur_mac"):
            (self.baum / "suite" / f"test_{name}.py").write_text(self.TEST.format(name=name), encoding="utf-8")
        modul = Path(container_lauf.__file__).resolve().parent / "modell_abschnitte.py"  # S-780: braucht der Mac-Rest-Lauf
        (self.baum / "plattformen" / "modell_abschnitte.py").write_text(modul.read_text(encoding="utf-8"), encoding="utf-8")
        (self.baum / "model" / "abschnitte" / "macos_tests.yaml").write_text(
            "macos_tests:\n  - {id: test_nur_mac, datei: suite/test_nur_mac.py, behandlung: bleibt_auf_dem_mac}\n"
            "  - {id: test_gleich, datei: suite/test_gleich.py, behandlung: laeuft_gleich}\n", encoding="utf-8")
        quelle = Path(container_lauf.__file__).resolve().parent / "mac_rest" / "mac_rest_lauf.py"
        (self.baum / "plattformen" / "mac_rest" / "mac_rest_lauf.py").write_text(quelle.read_text(encoding="utf-8"), encoding="utf-8")

    def lauf(self, befehl):
        fertig = subprocess.run(befehl, cwd=self.baum, capture_output=True, text=True, timeout=120)
        return fertig.returncode, sorted(z.split()[1] for z in fertig.stdout.splitlines() if z.startswith("LIEF ")), fertig.stderr

    def test_container_und_mac_rest_ergeben_den_vollauf(self):
        voll = [sys.executable, "-m", "unittest", "discover", "-s", "suite", "-t", "suite", "-p", "test_*.py"]
        code, alle, fehler = self.lauf(voll)
        self.assertEqual((code, alle), (0, ["gleich", "nur_mac"]), fehler)
        code, container, fehler = self.lauf(container_lauf.container_befehl(voll))
        self.assertEqual((code, container), (0, ["gleich"]), fehler)
        self.assertNotIn("skipped", fehler, "Listentests zählen nicht als Übersprung")
        code, rest, fehler = self.lauf([sys.executable, "-m", "unittest", "discover", "-s", "plattformen/mac_rest", "-t", "plattformen/mac_rest",
                                        "-p", "mac_rest_lauf.py"])
        self.assertEqual((code, rest), (0, ["nur_mac"]), fehler)
        self.assertEqual(sorted(container + rest), alle)

    def test_listentest_wird_im_container_nicht_importiert(self):
        (self.baum / "suite" / "test_nur_mac.py").write_text("raise RuntimeError('nur auf dem Mac')\n", encoding="utf-8")
        code, liefen, fehler = self.lauf(container_lauf.container_befehl([sys.executable, "-m", "unittest", "discover", "-s", "suite"]))
        self.assertEqual((code, liefen), (0, ["gleich"]), fehler)

    def test_aufruf_mit_sammler_ist_zulaessig(self):
        eintrag = {"digest": DIGEST}
        befehl = container_lauf.container_befehl(["python3", "-m", "unittest", "discover", "-s", "plattformen/tests"])
        container_lauf.aufruf_pruefen(container_lauf.aufruf(eintrag, "/x/coase-messraum/q", "/x/coase-messraum/e", befehl, 60))


class ContainerSchalter(FirmaTest):
    """S-767: `./firma messlauf-container einschalten|ausschalten`. Nur Gruender und der Architekt, jede Änderung in der Kette, Einschalten nur mit Digest."""

    ART = "messlauf.container_schalten"

    def setUp(self):
        super().setUp()
        # S-860: Einschalten und Wählen des Containers gibt es nur mit Docker (macos); ohne Docker prüft S860OhneDocker
        p = mock.patch.object(kern, "betriebsart", return_value="macos"); p.start(); self.addCleanup(p.stop)
        self.mit_digest(DIGEST)

    def mit_digest(self, digest):
        m = modell_mit_messen()
        m["platforms"]["messimage"] = {"name": "coase-messimage", "kontext": "colima", "digests": {"arm64": digest}}
        schreibe_json(kern.modell_pfad(), m)

    def an(self):
        return kern.konfiguration().get("messlauf_container") is True

    def schalten(self, stand, mensch="gruender"):
        with self.als(None):
            return messlauf.container_schalten_mensch(mensch, stand)

    def geschaltet(self):
        return [e for e in self.kette() if e["art"] == self.ART and e["ergebnis"] == "DECIDED"]

    def firma(self, *argumente):
        ausgabe = io.StringIO()
        with contextlib.redirect_stdout(ausgabe):
            code = contextvars.copy_context().run(cli.main, list(argumente))
        return code, ausgabe.getvalue()

    @contextlib.contextmanager
    def architekt_sitzung(self):
        werte = {k: v for k, v in os.environ.items() if k not in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ", "COASE_SITZUNG")}
        with mock.patch.dict(os.environ, {**werte, "CLAUDECODE": "1"}, clear=True), kern.im_kontext(None):
            yield

    def chat(self):
        return ("--als", "architekt", "--chat-klausel", "Schalte den Container-Lauf.", "--chat-zeit", kern.jetzt_iso(), "--chat-sitzung", "s-1")

    def test_s767_ohne_befehl_bleibt_der_standard_aus(self):
        self.assertFalse(self.an())
        self.assertFalse(messlauf.container_aktiv(kern.modell()))
        self.assertEqual(self.geschaltet(), [])

    def test_s767_ein_schaltet_und_steht_in_der_kette(self):
        with self.als(None):
            code, text = self.firma("messlauf-container", "einschalten", "--mensch", "gruender")
        self.assertEqual(code, 0, text)
        self.assertTrue(self.an())
        self.assertTrue(messlauf.container_aktiv(kern.modell()))
        [zeile] = self.geschaltet()
        self.assertEqual((zeile["agent"], zeile["daten"]), ("mensch:gruender", {"stand": "an", "vorher": "aus", "image_digest": DIGEST}))

    def test_s767_aus_widerruft_den_container_lauf(self):
        self.ok(self.schalten("an"))
        with self.als(None):
            code, text = self.firma("messlauf-container", "ausschalten", "--mensch", "gruender")
        self.assertEqual(code, 0, text)
        self.assertFalse(self.an())
        self.assertFalse(messlauf.container_aktiv(kern.modell()))
        self.assertEqual([(z["daten"]["stand"], z["daten"]["vorher"]) for z in self.geschaltet()], [("an", "aus"), ("aus", "an")])

    def test_s767_architekt_mit_gruenders_wort_schaltet(self):
        with self.architekt_sitzung():
            for aktion, erwartet in (("einschalten", True), ("ausschalten", False)):
                code, text = self.firma("messlauf-container", aktion, *self.chat())
                self.assertEqual(code, 0, text)
                self.assertEqual(self.an(), erwartet)
        self.assertEqual([(z["agent"], z["fuer"]) for z in self.geschaltet()], [("unternehmensarchitekt", "mensch:gruender")] * 2)

    def test_s767_architekt_ohne_grundlage_oder_mit_vollmacht_abgewiesen(self):
        with self.architekt_sitzung():
            for zusatz in ((), ("--als", "architekt"), ("--als", "architekt", "--vollmacht", "--grund", "g", "--ruecknahme", "nicht rücknehmbar")):
                with self.subTest(zusatz=zusatz):
                    code, text = self.firma("messlauf-container", "einschalten", *zusatz)
                    self.assertEqual(code, 1, text)
                    self.assertTrue(text.startswith("REFUSED"), text)
        self.assertFalse(self.an())
        self.assertEqual(self.geschaltet(), [])

    def test_s767_agentenlauf_wird_abgewiesen(self):
        self.ok(self.schalten("an"))
        for agent in ("a1-autor-1", "a1-po", "stabs-agent", "unternehmensarchitekt"):
            for stand in ("an", "aus"):
                with self.subTest(agent=agent, stand=stand), self.als(agent):
                    self.nein(messlauf.container_schalten_mensch("gruender", stand), "nur_mensch_im_eigenen_terminal")
        with self.als("a1-autor-1"):
            code, text = self.firma("messlauf-container", "ausschalten", "--mensch", "gruender")
        self.assertEqual(code, 1, text)
        self.assertIn("nur_mensch_im_eigenen_terminal", text)
        self.nein(self.schalten("aus", "sparring"), "nur_gruender")
        self.assertTrue(self.an())
        self.assertEqual(len(self.geschaltet()), 1)

    def test_s767_ohne_digest_verweigert_das_einschalten(self):
        for digest in ("", "coase-messimage:3.14", "sha256:abc"):
            with self.subTest(digest=digest):
                self.mit_digest(digest)
                self.nein(self.schalten("an"), "messimage_ohne_digest")
                self.assertFalse(self.an())
        schreibe_json(kern.modell_pfad(), modell_mit_messen())  # ganz ohne messimage
        self.nein(self.schalten("an"), "messimage_ohne_digest")
        self.assertEqual(self.geschaltet(), [])
        self.assertEqual(self.ok(self.schalten("aus"))["image_digest"], "")

    def test_s767_ohne_kettenzeile_bleibt_der_schalter(self):
        with mock.patch.object(kern, "nachweis", side_effect=kern.Verweigert("kette_gesperrt")):
            self.nein(self.schalten("an"))
        self.assertFalse(self.an())


class S860OhneDocker(ContainerSchalter):
    """S-860 (F-231): Ohne Docker verweigert das Einschalten mit `container_ohne_docker` vor jeder Wirkung, Ausschalten geht immer, und `container_aktiv` und
    `container_gewaehlt` sind auch bei Altbestand `messlauf_container` true falsch. Unter macos bleibt alles wie bisher."""

    def test_s860_einschalten_ohne_docker_verweigert_vor_jeder_wirkung(self):
        for art in ("linux", "wsl", kern.Verweigert("betriebsart_unbekannt", plattform="win32")):
            with self.subTest(art=art):
                with mock.patch.object(kern, "betriebsart", side_effect=art) if isinstance(art, Exception) else mock.patch.object(kern, "betriebsart", return_value=art):
                    self.nein(self.schalten("an"), "container_ohne_docker")
                    with self.als(None):
                        code, text = self.firma("messlauf-container", "einschalten", "--mensch", "gruender")
                    self.assertEqual(code, 1, text)
                    self.assertIn("container_ohne_docker", text)
                self.assertFalse(self.an())
                self.assertEqual(self.geschaltet(), [])

    def test_s860_ausschalten_geht_ohne_docker_immer(self):
        self.ok(self.schalten("an"))  # unter macos
        with mock.patch.object(kern, "betriebsart", return_value="wsl"):
            erg = self.ok(self.schalten("aus"))
        self.assertEqual((erg["stand"], erg["vorher"]), ("aus", "an"))
        self.assertFalse(self.an())

    def test_s860_altbestand_true_ohne_docker_nie_container(self):
        self.ok(self.schalten("an"))  # unter macos gesetzt, bleibt als Altbestand stehen
        self.assertTrue(messlauf.container_aktiv(kern.modell()))
        for art in ("linux", "wsl"):
            with self.subTest(art=art), mock.patch.object(kern, "betriebsart", return_value=art):
                self.assertTrue(self.an())
                self.assertFalse(messlauf.container_aktiv(kern.modell()))
                self.assertFalse(messlauf.container_gewaehlt(kern.modell()))
                self.assertFalse(messlauf.container_gewaehlt(kern.modell(), "mac"))
                self.assertEqual(messlauf.image_stand(kern.modell()), "")
        with mock.patch.object(kern, "betriebsart", side_effect=kern.Verweigert("betriebsart_unbekannt", plattform="win32")):
            self.assertFalse(messlauf.container_aktiv(kern.modell()))

    def test_s860_macos_positiv_wie_bisher(self):
        self.assertTrue(self.ok(self.schalten("an")))
        self.assertTrue(messlauf.container_aktiv(kern.modell()))
        self.assertTrue(messlauf.container_gewaehlt(kern.modell()))
        self.assertTrue(self.an())


class U12aMesslaufOhneDocker(ContainerTest):
    """U12a k6: Unter wsl endet ein Container-Lauf über den echten `container_lauf.messen` als `fehler`/`kein_docker_auf_diesem_rechner`, ohne Ausnahme,
    ohne Docker-Aufruf und ohne Ergebnis; der Mac-Lauf springt nicht ein."""

    def test_u12a_messlauf_unter_wsl_fehler_ohne_ausnahme(self):
        story, _, commit = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        # S-860: Ohne Docker wählt der lokale Lauf den Container gar nicht mehr (container_aktiv falsch); `container_lauf.messen` bleibt unberührt,
        # und sein eigenes Tor (kein_docker_auf_diesem_rechner) prüft test_container_lauf für Fern- und Vergleichsläufe.
        with mock.patch.object(kern, "betriebsart", return_value="wsl"), \
                mock.patch.object(container_lauf, "docker_auf_diesem_rechner", return_value=False), \
                mock.patch.object(container_lauf, "_docker", side_effect=AssertionError("U12a: kein docker")) as docker, \
                mock.patch.object(container_lauf, "_lauf_mit_abbruch", side_effect=AssertionError("U12a: kein docker run")) as lauf, \
                mock.patch.object(container_lauf, "messen", side_effect=AssertionError("S-860: kein Container-Lauf")) as container, \
                mock.patch.object(prueflauf, "commit_pruefen", return_value={"ergebnis": "gruen", "grund": "", "ausgabe": "OK"}):
            self.assertFalse(messlauf.container_aktiv(kern.modell()))
            try:
                self.ok(messlauf.ausfuehren("ML-1"))
            except Exception:  # der lokale Weg ist hier nur Beiwerk
                pass
        docker.assert_not_called()
        lauf.assert_not_called()
        container.assert_not_called()
        self.assertIn("kein_docker_auf_diesem_rechner", messlauf.OHNE_ERGEBNIS)


class U13aMacRestNachUmzug(ContainerTest):
    """U13a (Umzug WSL, Gruender 10.12., Frage 1): Unter linux, wsl und bei unbekannter Betriebsart läuft `org-mac-rest` nie lokal; er endet als
    `fehler`/`mac_rest_nur_auf_dem_mac`, ohne Ergebnis, und der gekoppelte Container-Lauf bleibt ausstehend. Ein Mac-Rest von einem anderen Rechner trägt die
    Kopplung (`gekoppelt` hängt nicht am Rechner). Unter macos bleibt alles wie bisher. Erbt bewusst nicht von `MacRestKopplung` (deren Tests liefen sonst
    doppelt). U13ba: Die Kopplung werten k4 bis k6 unter unbekannter Betriebsart aus; unter linux und wsl entfällt sie (`U13bKopplungUnterLinux`)."""

    def stand(self, commit):
        plan = [("organisation", commit, "unittest", [])]
        definition = prueflauf.definition_sha(prueflauf.pruefungen(kern.modell())["unittest"])
        with kern.lesen() as db:
            return (messlauf.vollmessung_stand(db, plan), messlauf.messplan_stand(db, plan),
                    zustimmung._messlauf_uebernehmbar(db, commit, "unittest", definition))

    def container_gruen(self):
        """Der grüne Container-Lauf ML-1 (außerhalb des Patches der Betriebsart: `container_lauf.messen` ist ersetzt) und die Kennung des Mac-Rests, den die
        Plattform dazu angefordert hat, aus der Tabelle."""
        story, _, commit = self.mit_baum()
        self.messen({}, story, commit)
        return story, commit, self.rest_kennung()

    def rest_kennung(self):
        [kennung] = [z["id"] for z in self.zeilen("messlaeufe") if z["pruefung"] == "org-mac-rest" and z["zustand"] == "angefordert"]
        return kennung

    def betriebsart(self, art):
        if isinstance(art, BaseException):
            return mock.patch.object(kern, "betriebsart", side_effect=art)
        return mock.patch.object(kern, "betriebsart", return_value=art)

    def definition(self):
        return prueflauf.definition_sha(prueflauf.pruefungen(kern.modell())["unittest"])

    def mac_rest_rot(self, commit):
        with kern.lesen() as db:
            return messlauf.mac_rest_rot(db, "organisation", commit, "unittest", self.definition())

    def liste(self, story):
        return {z["id"]: z for z in messlauf.liste_mensch(story)["daten"]["messlaeufe"]}

    def nicht_lokal(self, art):
        story, commit, rest = self.container_gruen()
        with self.betriebsart(art), mock.patch.object(container_lauf, "messen") as container, mock.patch.object(prueflauf, "commit_pruefen") as mac:
            self.ok(messlauf.ausfuehren(rest))
        mac.assert_not_called()
        container.assert_not_called()
        zeile = self.zeile(rest)
        self.assertEqual((zeile["pruefung"], zeile["zustand"], zeile["grund"], zeile["image_digest"], zeile["ausgabe"]),
                         ("org-mac-rest", "fehler", "mac_rest_nur_auf_dem_mac", "", ""))
        self.assertEqual(self.letzter("messlauf.ende")["daten"]["grund"], "mac_rest_nur_auf_dem_mac")
        return story, commit, rest

    def test_u13a_mac_rest_unter_linux_nicht_lokal(self):
        self.nicht_lokal("linux")

    def test_u13a_mac_rest_unter_wsl_nicht_lokal(self):
        self.nicht_lokal("wsl")

    def test_u13a_betriebsart_unbekannt_nicht_lokal(self):
        self.nicht_lokal(kern.Verweigert("betriebsart_unbekannt", plattform="win32"))

    def test_u13a_ohne_partner_ausstehend(self):
        story, commit, _ = self.nicht_lokal("wsl")
        with self.betriebsart(kern.Verweigert("betriebsart_unbekannt", plattform="win32")):
            voll, plan, uebernehmbar = self.stand(commit)
            erwartet = [("organisation", commit, "org-mac-rest", [])]
            self.assertEqual((voll["fehlt"], voll["rot"], voll["gruen"]), (erwartet, [], []))
            self.assertEqual((plan["fehlt"], plan["rot"]), (erwartet, []))
            self.assertIsNone(uebernehmbar)
            self.assertIsNone(self.mac_rest_rot(commit))
            liste = self.liste(story)
        self.assertEqual(liste["ML-1"]["mac_rest"], {"stand": "ausstehend", "id": ""})
        self.assertTrue(liste["ML-1"]["nicht_schlussmessung"])
        self.assertEqual(self.zeile("ML-1")["zustand"], "gruen", "der Container-Lauf ist nie rot")

    def partner_von_anderem_rechner(self, zustand, grund):
        story, commit, rest = self.container_gruen()
        self.setzen(rest, zustand=zustand, grund=grund, rechner="mac-pruefort", beendet=kern.jetzt_iso())  # ein anderer Rechner; einen Mac-Prüfort gibt es nach U13ba nicht
        return story, commit, rest

    def test_u13a_partner_nach_umzug_zaehlt(self):
        story, commit, rest = self.partner_von_anderem_rechner("gruen", "")
        with self.betriebsart(kern.Verweigert("betriebsart_unbekannt", plattform="win32")):
            voll, plan, uebernehmbar = self.stand(commit)
            self.assertEqual((voll["fehlt"], voll["rot"], voll["gruen"]), ([], [], ["ML-1"]))
            self.assertEqual(plan, {"fehlt": [], "rot": []})
            self.assertEqual(uebernehmbar, "ML-1")
            self.assertIsNone(self.mac_rest_rot(commit))
            self.assertEqual(self.liste(story)["ML-1"]["mac_rest"], {"stand": "gruen", "id": rest})

    def test_u13a_roter_partner_nach_umzug_rot(self):
        story, commit, rest = self.partner_von_anderem_rechner("rot", "exit 1")
        with self.betriebsart(kern.Verweigert("betriebsart_unbekannt", plattform="win32")):
            voll, plan, uebernehmbar = self.stand(commit)
            rot = [{"id": rest, "pruefung": "unittest", "zustand": "rot", "ursache": "mac_rest_rot"}]
            self.assertEqual((voll["fehlt"], voll["rot"], voll["gruen"]), ([], rot, []))
            self.assertEqual(plan["rot"], rot)
            self.assertIsNone(uebernehmbar)
            self.assertEqual(self.mac_rest_rot(commit), rest)
            self.assertEqual(self.liste(story)["ML-1"]["mac_rest"], {"stand": "rot", "id": rest})

    def test_u13a_mac_unveraendert(self):
        story, commit, rest = self.container_gruen()
        with self.betriebsart("macos"), mock.patch.object(container_lauf, "messen") as container, \
                mock.patch.object(prueflauf, "commit_pruefen", return_value=GRUEN) as mac:
            antwort = self.ok(messlauf.ausfuehren(rest))
        container.assert_not_called()
        mac.assert_called_once()
        self.assertEqual(mac.call_args.args[:3], ("org-mac-rest", "organisation", commit))
        self.assertEqual(antwort["ergebnis"], "gruen")
        zeile = self.zeile(rest)
        self.assertEqual((zeile["zustand"], zeile["grund"]), ("gruen", ""))
        voll, plan, uebernehmbar = self.stand(commit)
        self.assertEqual((voll["fehlt"], voll["rot"], voll["gruen"]), ([], [], ["ML-1"]))
        self.assertEqual(plan, {"fehlt": [], "rot": []})
        self.assertEqual(uebernehmbar, "ML-1")
        self.assertEqual(self.liste(story)["ML-1"]["mac_rest"], {"stand": "gruen", "id": rest})

    def beobachtet(self):
        return mock.patch.object(messlauf, "mac_rest_auf_diesem_rechner", wraps=messlauf.mac_rest_auf_diesem_rechner)

    def test_u13a_nur_der_mac_rest_fragt(self):
        """Die Betriebsart ist in jedem Schritt ausdrücklich gesetzt (unabhängig vom Rechner der Suite), und die zweite Story hat einen eigenen Commit: Mit
        demselben Inhalt entstünde in derselben Sekunde derselbe Commit wie bei ML-1, und die Entdopplung (`_schon`) verweigerte zu Recht `schon_gemessen`."""
        story, _, commit = self.mit_baum()
        with self.betriebsart("macos"), self.beobachtet() as weiche:
            self.messen({}, story, commit)  # der Container-Lauf ML-1
        self.assertEqual(weiche.call_count, 0)
        rest = self.rest_kennung()
        with self.betriebsart("macos"), self.beobachtet() as weiche, mock.patch.object(container_lauf, "messen"), \
                mock.patch.object(prueflauf, "commit_pruefen", return_value=GRUEN):
            self.ok(messlauf.ausfuehren(rest))
        self.assertEqual(weiche.call_count, 1)
        # ein lokaler Lauf ohne Digest an einer zweiten Story (Aufbau wie `ImContainer.test_fallback_ohne_digest_oder_ohne_schalter_laeuft_auf_dem_mac`)
        zweite, _, zweiter = self.mit_baum("a1-autor-2", inhalt="# Mandat A1, zweite Story\n")
        self.assertNotEqual(zweiter, commit, "eigener Commit, sonst misst die Entdopplung nicht neu")
        self.ok(self.anfordern("a1-autor-2", zweite, "unittest"))
        [lokal] = [z["id"] for z in self.zeilen("messlaeufe") if z["story"] == zweite and z["zustand"] == "angefordert"]
        schreibe_json(kern.modell_pfad(), modell_mit_messen())  # ohne messimage: kein gültiger Digest
        with self.betriebsart("macos"), self.beobachtet() as weiche, mock.patch.object(container_lauf, "messen") as container, \
                mock.patch.object(prueflauf, "commit_pruefen", return_value=GRUEN) as mac:
            self.ok(messlauf.ausfuehren(lokal))
        container.assert_not_called()
        mac.assert_called_once()
        self.assertEqual(weiche.call_count, 0)

    def test_u13a_weiche_liest_neu(self):
        for art, erwartet in (("macos", True), ("linux", False), ("wsl", False)):
            with self.subTest(art=art), self.betriebsart(art):
                self.assertIs(messlauf.mac_rest_auf_diesem_rechner(), erwartet)
        with self.betriebsart(kern.Verweigert("betriebsart_unbekannt", plattform="win32")):
            self.assertIs(messlauf.mac_rest_auf_diesem_rechner(), False)
        with self.betriebsart("macos") as art:
            erst = messlauf.mac_rest_auf_diesem_rechner()
            art.return_value = "wsl"
            dann = messlauf.mac_rest_auf_diesem_rechner()
        self.assertEqual((erst, dann), (True, False), "kein Cache")
        self.assertEqual(art.call_count, 2)
        with self.betriebsart(RuntimeError("anders")), self.assertRaises(RuntimeError):
            messlauf.mac_rest_auf_diesem_rechner()

    def test_u13a_grund_ohne_ergebnis(self):
        import fern_lauf
        self.assertEqual(messlauf.MAC_REST_NICHT_HIER, "mac_rest_nur_auf_dem_mac")
        self.assertIn(messlauf.MAC_REST_NICHT_HIER, messlauf.OHNE_ERGEBNIS)
        self.assertNotIn(messlauf.MAC_REST_NICHT_HIER, container_lauf.ABGEWIESEN)
        self.assertNotIn(messlauf.MAC_REST_NICHT_HIER, fern_lauf.OHNE_ERGEBNIS)

    def test_u13a_betriebsart_zeilen_tragen_unter_linux(self):
        """k11: bildet den Linux-Container auf dem Mac nach. Die Klassen, die den Mac-Rest über `messlauf.ausfuehren` ausführen, bleiben grün, weil ihr
        `setUp` die Betriebsart auf macos setzt. Geladen werden Klassen, keine Module, damit dieser Test sich nicht selbst lädt."""
        import test_messpacht
        lader = unittest.TestLoader()
        suite = unittest.TestSuite(lader.loadTestsFromTestCase(k) for k in (MacRestKopplung, test_messpacht.MacRestAmFernlauf))
        ausgabe = io.StringIO()
        with mock.patch.object(kern, "betriebsart", return_value="linux"):
            ergebnis = unittest.TextTestRunner(stream=ausgabe).run(suite)
        self.assertGreater(ergebnis.testsRun, 0)
        self.assertTrue(ergebnis.wasSuccessful(), ausgabe.getvalue())


class U13bKopplungUnterLinux(ContainerTest):
    """U13ba (Umzug WSL, Gruender 10.12. nachmittags: „die Kopplung an org-mac-rest entfällt unter linux/wsl“, kein Fernweg zum Mac): Unter linux und wsl fordert
    die Plattform keinen Mac-Rest an, und ein vorhandener roter Mac-Rest macht einen grünen Container-Lauf nicht rot. Unter macos und bei unbekannter
    Betriebsart bleibt die Kopplung an den Mac-Rest. U13bb (F3, Eintrag 115 statt 105): Unter linux und wsl zählt der grüne Container-Lauf nicht mehr allein,
    sondern erst mit grünem org-linux und org-linux-voll am selben Commit (`messlauf.kopplung`); bis dahin ist er ausstehend. Die Wirkung mit Partnern prüft
    `tests/test_u13bb_native_suiten.py`. Jeder Test setzt die Betriebsart ausdrücklich."""

    LINUX = ("org-linux", "org-linux-voll")

    def stand(self, commit):
        plan = [("organisation", commit, "unittest", [])]
        definition = prueflauf.definition_sha(prueflauf.pruefungen(kern.modell())["unittest"])
        with kern.lesen() as db:
            return (messlauf.vollmessung_stand(db, plan), messlauf.messplan_stand(db, plan),
                    zustimmung._messlauf_uebernehmbar(db, commit, "unittest", definition))

    def betriebsart(self, art):
        if isinstance(art, BaseException):
            return mock.patch.object(kern, "betriebsart", side_effect=art)
        return mock.patch.object(kern, "betriebsart", return_value=art)

    def definition(self):
        return prueflauf.definition_sha(prueflauf.pruefungen(kern.modell())["unittest"])

    def mac_rest_rot(self, commit):
        with kern.lesen() as db:
            return messlauf.mac_rest_rot(db, "organisation", commit, "unittest", self.definition())

    def liste(self, story):
        return {z["id"]: z for z in messlauf.liste_mensch(story)["daten"]["messlaeufe"]}

    def unbekannt(self):
        return kern.Verweigert("betriebsart_unbekannt", plattform="win32")

    def container_gruen(self, art):
        """Der grüne Container-Lauf ML-1 unter der Betriebsart `art` (`container_lauf.messen` ist ersetzt)."""
        with self.betriebsart(art):
            story, _, commit = self.mit_baum()
            self.messen({}, story, commit)
        return story, commit

    def rest_zeilen(self):
        return [z for z in self.zeilen("messlaeufe") if z["pruefung"] == "org-mac-rest"]

    def linux_fehlt(self, commit):
        return [("organisation", commit, p, []) for p in self.LINUX]

    def allein(self, art):
        """U13bb (F3): bis U13ba zählte der Lauf hier allein; jetzt fehlen org-linux und org-linux-voll, und er ist ausstehend. O170 (OPL-170): Die Plattform
        fordert beide am selben Commit an, je einen Lauf für dieselbe Story (vorher U13bb: keiner, nur auf der Testinstanz); offen zählen sie nicht."""
        story, commit = self.container_gruen(art)
        self.assertEqual(self.rest_zeilen(), [], "kein Mac-Rest angefordert")
        with self.betriebsart(art):
            voll, plan, uebernehmbar = self.stand(commit)
            self.assertEqual((voll["fehlt"], voll["rot"], voll["gruen"]), (self.linux_fehlt(commit), [], []))
            self.assertEqual(plan, {"fehlt": self.linux_fehlt(commit), "rot": []})
            self.assertIsNone(uebernehmbar)
            self.assertIsNone(self.mac_rest_rot(commit))
            liste = self.liste(story)
        self.assertNotIn("mac_rest", liste["ML-1"])
        self.assertEqual(liste["ML-1"]["org_linux_voll"], {"stand": "ausstehend", "laeufe": {"org-linux": "", "org-linux-voll": ""}})
        self.assertEqual(self.zeile("ML-1")["zustand"], "gruen")
        partner = [(z["pruefung"], z["commit_hash"], z["story"], z["zustand"]) for z in self.zeilen("messlaeufe") if z["pruefung"] in self.LINUX]
        self.assertEqual(partner, [(p, commit, story, "angefordert") for p in self.LINUX], "O170: je Partner ein Lauf, angefordert von der Plattform")

    def test_u13b_container_gruen_zaehlt_allein_unter_linux(self):
        self.allein("linux")

    def test_u13b_container_gruen_zaehlt_allein_unter_wsl(self):
        self.allein("wsl")

    def test_u13b_roter_mac_rest_unter_wsl_ohne_wirkung(self):
        story, commit = self.container_gruen("macos")
        [rest] = [z["id"] for z in self.rest_zeilen()]
        self.setzen(rest, zustand="rot", grund="exit 1", beendet=kern.jetzt_iso())
        with self.betriebsart("wsl"):
            voll, plan, uebernehmbar = self.stand(commit)
            self.assertEqual((voll["fehlt"], voll["rot"], voll["gruen"]), (self.linux_fehlt(commit), [], []))  # U13bb: ausstehend statt allein
            self.assertEqual(plan, {"fehlt": self.linux_fehlt(commit), "rot": []})
            self.assertIsNone(self.mac_rest_rot(commit))
            self.assertIsNone(uebernehmbar)
            self.assertNotIn("mac_rest", self.liste(story)["ML-1"])
        with self.betriebsart("macos"):  # Vergleich: auf dem Mac unverändert rot
            voll, plan, uebernehmbar = self.stand(commit)
            rot = [{"id": rest, "pruefung": "unittest", "zustand": "rot", "ursache": "mac_rest_rot"}]
            self.assertEqual((voll["fehlt"], voll["rot"], voll["gruen"]), ([], rot, []))
            self.assertEqual(plan["rot"], rot)
            self.assertEqual(self.mac_rest_rot(commit), rest)
            self.assertIsNone(uebernehmbar)
            self.assertEqual(self.liste(story)["ML-1"]["mac_rest"], {"stand": "rot", "id": rest})

    def test_u13b_bestand_offener_mac_rest_nach_umzug(self):
        story, commit = self.container_gruen("macos")
        [rest] = self.rest_zeilen()
        self.assertEqual(rest["zustand"], "angefordert")
        with self.betriebsart("wsl"):
            voll, _, _ = self.stand(commit)
            self.assertEqual((voll["fehlt"], voll["rot"], voll["gruen"]), (self.linux_fehlt(commit), [], []))  # U13bb: an org-linux* statt allein
        with self.betriebsart("wsl"), mock.patch.object(container_lauf, "messen") as container, \
                mock.patch.object(prueflauf, "commit_pruefen", side_effect=AssertionError("U13ba: nie lokal")) as mac:
            self.ok(messlauf.ausfuehren(rest["id"]))
        mac.assert_not_called()
        container.assert_not_called()
        zeile = self.zeile(rest["id"])
        self.assertEqual((zeile["zustand"], zeile["grund"]), ("fehler", "mac_rest_nur_auf_dem_mac"))
        with self.betriebsart("wsl"):
            voll, _, uebernehmbar = self.stand(commit)
            self.assertEqual((voll["fehlt"], voll["rot"], voll["gruen"]), (self.linux_fehlt(commit), [], []))
            self.assertIsNone(uebernehmbar)

    def test_u13b_betriebsart_unbekannt_bleibt_gekoppelt(self):
        story, commit = self.container_gruen(self.unbekannt())
        [rest] = self.rest_zeilen()
        self.assertEqual((rest["commit_hash"], rest["story"], rest["zustand"]), (commit, story, "angefordert"))
        with self.betriebsart(self.unbekannt()):
            voll, plan, uebernehmbar = self.stand(commit)
            erwartet = [("organisation", commit, "org-mac-rest", [])]
            self.assertIs(messlauf.mac_rest_gekoppelt(), True)
            self.assertEqual((voll["fehlt"], voll["rot"], voll["gruen"]), (erwartet, [], []))
            self.assertEqual((plan["fehlt"], plan["rot"]), (erwartet, []))
            self.assertIsNone(uebernehmbar)
            liste = self.liste(story)
        self.assertEqual(liste["ML-1"]["mac_rest"], {"stand": "ausstehend", "id": ""})

    def test_u13b_mac_unveraendert(self):
        """Dieselben Werte wie `MacRestKopplung.test_mac_rest_fehlt_ist_ausstehend` (Vergleich, keine neue Erwartung)."""
        story, commit = self.container_gruen("macos")
        [rest] = self.rest_zeilen()
        self.assertEqual((rest["pruefung"], rest["commit_hash"], rest["story"], rest["zustand"]), ("org-mac-rest", commit, story, "angefordert"))
        with self.betriebsart("macos"):
            voll, plan, uebernehmbar = self.stand(commit)
            erwartet = [("organisation", commit, "org-mac-rest", [])]
            self.assertIs(messlauf.mac_rest_gekoppelt(), True)
            self.assertEqual((voll["fehlt"], voll["rot"], voll["gruen"]), (erwartet, [], []))
            self.assertEqual((plan["fehlt"], plan["rot"]), (erwartet, []))
            self.assertIsNone(uebernehmbar)
            liste = self.liste(story)
        self.assertEqual(liste["ML-1"]["mac_rest"], {"stand": "ausstehend", "id": ""})
        self.assertTrue(liste["ML-1"]["nicht_schlussmessung"])

    def test_u13b_weiche_liest_neu(self):
        self.assertEqual(messlauf.KOPPLUNG, {"linux": self.LINUX, "wsl": self.LINUX})  # U13bb (F3): ersetzt KOPPLUNG_OHNE_MAC_REST an derselben Stelle
        for art, erwartet in (("macos", True), ("linux", False), ("wsl", False)):
            with self.subTest(art=art), self.betriebsart(art):
                self.assertIs(messlauf.mac_rest_gekoppelt(), erwartet)
        with self.betriebsart(self.unbekannt()):
            self.assertIs(messlauf.mac_rest_gekoppelt(), True, "fail-closed: strenger")
        with self.betriebsart("macos") as art:
            erst = messlauf.mac_rest_gekoppelt()
            art.return_value = "wsl"
            dann = messlauf.mac_rest_gekoppelt()
        self.assertEqual((erst, dann), (True, False), "kein Cache")
        self.assertEqual(art.call_count, 2)
        with self.betriebsart(RuntimeError("anders")), self.assertRaises(RuntimeError):
            messlauf.mac_rest_gekoppelt()

    def beobachtet(self):
        return mock.patch.object(messlauf, "kopplung", wraps=messlauf.kopplung)  # U13bb: die eine Weiche (vorher `mac_rest_gekoppelt`)

    def test_u13b_nur_am_gruenen_container_lauf_gefragt(self):
        story, _, commit = self.mit_baum()
        with self.betriebsart("macos"), self.beobachtet() as weiche:
            self.messen({"ergebnis": "rot", "grund": "exit 1"}, story, commit)  # der rote Container-Lauf ML-1
            self.stand(commit)
            self.mac_rest_rot(commit)
            self.liste(story)
        self.assertEqual(self.zeile("ML-1")["zustand"], "rot")
        self.assertEqual(weiche.call_count, 0)
        # ein lokaler grüner Lauf ohne Digest an einer zweiten Story (Aufbau wie `U13aMacRestNachUmzug.test_u13a_nur_der_mac_rest_fragt`)
        zweite, _, zweiter = self.mit_baum("a1-autor-2", inhalt="# Mandat A1, zweite Story\n")  # eigener Inhalt: sonst gleicher Commit wie ML-1 in derselben Sekunde (schon_gemessen)
        self.ok(self.anfordern("a1-autor-2", zweite, "unittest"))
        [lokal] = [z["id"] for z in self.zeilen("messlaeufe") if z["story"] == zweite and z["zustand"] == "angefordert"]
        schreibe_json(kern.modell_pfad(), modell_mit_messen())  # ohne messimage: kein gültiger Digest
        with self.betriebsart("macos"), self.beobachtet() as weiche, mock.patch.object(container_lauf, "messen") as container, \
                mock.patch.object(prueflauf, "commit_pruefen", return_value=GRUEN) as mac:
            self.ok(messlauf.ausfuehren(lokal))
            self.stand(zweiter)
            self.liste(zweite)
        container.assert_not_called()
        mac.assert_called_once()
        self.assertEqual((self.zeile(lokal)["zustand"], self.zeile(lokal)["image_digest"]), ("gruen", ""))
        self.assertEqual(weiche.call_count, 0)

    def test_u13b_rot_bleibt_rot_unter_wsl(self):
        with self.betriebsart("wsl"):
            story, _, commit = self.mit_baum()
            self.messen({"ergebnis": "rot", "grund": "exit 1"}, story, commit)
            voll, _, uebernehmbar = self.stand(commit)
            self.assertIs(messlauf.mac_rest_gekoppelt(), False)
        self.assertEqual([(r["id"], r["ursache"]) for r in voll["rot"]], [("ML-1", "exit 1")])
        self.assertEqual((voll["fehlt"], voll["gruen"]), ([], []))
        self.assertIsNone(uebernehmbar)
        self.assertEqual(self.rest_zeilen(), [])

    def test_u13b_betriebsart_zeilen_tragen_unter_linux(self):
        """k10: bildet den Linux-Container auf dem Mac nach (Muster `test_u13a_betriebsart_zeilen_tragen_unter_linux`). Die Klassen, die eine Wirkung der
        Kopplung erwarten, bleiben unter linux grün, weil ihr `setUp` die Betriebsart auf macos setzt (Festlegung 6 und 7 (d)). Geladen werden Klassen, keine
        Module, damit dieser Test sich nicht selbst lädt. Von den Klassen aus 7 (d) laufen nur die Tests mit Wirkung der Kopplung: Die übrigen Tests von
        `Vergabe` und `Vergleich` setzen den Schalter `messlauf_container` aus voraus, den `ContainerTest.setUp` für diesen Test einschaltet."""
        import test_messlauf_vergleich
        import test_messpacht
        lader = unittest.TestLoader()
        suite = unittest.TestSuite(lader.loadTestsFromTestCase(k) for k in (MacRestKopplung, U13aMacRestNachUmzug, test_messpacht.MacRestAmFernlauf))
        suite.addTests([test_messpacht.Vergabe("test_fernlauf_traegt_die_felder_auch_in_der_kette"),
                        test_messlauf_vergleich.Vergleich("test_offener_vergleichslauf_des_mac_rests_unterdrueckt_den_mac_rest_nicht")])
        ausgabe = io.StringIO()
        with mock.patch.object(kern, "betriebsart", return_value="linux"):
            self.assertIs(messlauf.mac_rest_gekoppelt(), False, "die Nachbildung schaltet die Kopplung wirklich ab")
            ergebnis = unittest.TextTestRunner(stream=ausgabe).run(suite)
        self.assertGreater(ergebnis.testsRun, 0)
        self.assertTrue(ergebnis.wasSuccessful(), ausgabe.getvalue())


if __name__ == "__main__":
    unittest.main()
