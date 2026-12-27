"""S-743 (F-215): Pacht mit Frist und Herzschlag, messrechner_weg, Neuvergabe auf dem Mac, Abweisung abgelöster Pächter.

Der Rechner ist nachgestellt (`test_fern_lauf.Fern`), die SSH-Sitzung für den Herzschlag ist ein echter Kindprozess. Die Proben an echter Hardware
(Rechner aus, SSH blockiert, Container hängt) ersetzt dieser Test nicht."""
import contextlib
import contextvars
import io
import os
import subprocess
import sys
import time
import unittest
from unittest import mock

from hilfe import FirmaTest, schreibe_json  # setzt sys.path auf plattformen/; muss vor fern_lauf stehen

import cli
import fern_lauf
import freigabe
import kern
import messlauf
import prueflauf
import test_fern_lauf as fern_test
import zustimmung
from test_handlung_weg import architekt
from test_messlauf import modell_mit_messen

skript = fern_lauf.pruefskript().messrechner
EINTRAG = {**fern_test.MODELL["messrechner"][0], "adresse": "mess@rechner1", "schluesseldatei": "/nirgends/id", "stichprobe_n": 3}
MODELL = {"platforms": {**fern_test.MODELL, "messrechner": [EINTRAG], "messpacht": {"herzschlag_s": 120}}}
MARKE = skript.HERZSCHLAG
AUSGABE = "...\n----\nRan 3 tests in 0.1s\n\nOK\n"
ECHT_FERN_MESSEN = messlauf.fern_messen  # `FernAufbau` ersetzt es


def kind(code):
    """Eine „SSH-Sitzung“ als echter Prozess."""
    return [sys.executable, "-c", "import sys, time\n" + code]


class Herzschlag(unittest.TestCase):
    def test_rechner_aus_ohne_lebenszeichen_ist_messrechner_weg(self):
        beginn = time.monotonic()
        with self.assertRaisesRegex(fern_lauf.Abgebrochen, "messrechner_weg"):
            fern_lauf.mit_herzschlag(kind("time.sleep(60)"), herzschlag_s=1)
        self.assertLess(time.monotonic() - beginn, 20)

    def test_lebenszeichen_halten_die_sitzung_und_stehen_nicht_in_der_fehlerausgabe(self):
        code = f"for i in range(6):\n    print('{MARKE}', file=sys.stderr, flush=True); time.sleep(0.4)\nprint('fertig')\nprint('anderes', file=sys.stderr)"
        lauf = fern_lauf.mit_herzschlag(kind(code), herzschlag_s=2)
        self.assertEqual((lauf.returncode, lauf.stdout, lauf.stderr), (0, "fertig\n", "anderes\n"))

    def test_lebenszeichen_bleiben_aus_nach_dem_ersten(self):
        with self.assertRaisesRegex(fern_lauf.Abgebrochen, "messrechner_weg"):
            fern_lauf.mit_herzschlag(kind(f"print('{MARKE}', file=sys.stderr, flush=True); time.sleep(60)"), herzschlag_s=1)

    def test_anderes_auf_der_fehlerausgabe_ist_kein_lebenszeichen(self):
        with self.assertRaisesRegex(fern_lauf.Abgebrochen, "messrechner_weg"):
            fern_lauf.mit_herzschlag(kind("while True:\n    print('debug1', file=sys.stderr, flush=True); time.sleep(0.2)"), herzschlag_s=1)

    def test_ssh_blockiert_endet_mit_255_ist_messrechner_weg(self):
        with self.assertRaisesRegex(fern_lauf.Abgebrochen, "messrechner_weg"):
            fern_lauf.mit_herzschlag(kind("sys.exit(255)"), herzschlag_s=30)

    def test_stop_und_frist_beenden_die_sitzung(self):
        with self.assertRaisesRegex(fern_lauf.Abgebrochen, "stop"):
            fern_lauf.mit_herzschlag(kind("time.sleep(60)"), herzschlag_s=30, abbruch=lambda: "stop")
        with self.assertRaises(subprocess.TimeoutExpired):
            fern_lauf.mit_herzschlag(kind("time.sleep(60)"), herzschlag_s=30, timeout=0.5)


class PulsAmRechner(unittest.TestCase):
    def rechner(self, status):
        befehle = []

        def lauf(argv):
            befehle.append(argv)
            return 0, status + "\n"
        return mock.Mock(lauf=lauf), befehle

    def test_laufender_container_sendet_angehaltener_haengt(self):
        for status, erwartet in (("running", MARKE + "\n"), ("paused", "")):
            r, _ = self.rechner(status)
            aus = io.BytesIO()
            puls = skript.Puls(r, aus)
            puls.container = "coase-mess-0123456789abcdef"
            self.assertTrue(puls.schlag())
            self.assertEqual(aus.getvalue().decode(), erwartet)

    def test_sitzung_weg_beendet_den_container(self):
        r, befehle = self.rechner("running")
        aus = io.BytesIO()
        aus.close()
        puls = skript.Puls(r, aus)
        puls.container = "coase-mess-0123456789abcdef"
        self.assertFalse(puls.schlag())
        self.assertEqual(befehle[-1], ["docker", "kill", puls.container])

    def test_takt_liegt_unter_der_kleinsten_grenze_des_modells(self):
        self.assertLessEqual(3 * skript.HERZSCHLAG_TAKT_S, messlauf.HERZSCHLAG_GRENZEN_S[0])
        self.assertLessEqual(messlauf.HERZSCHLAG_GRENZEN_S[1], 600)


class Rueckmeldung(fern_test.Fern):
    def test_fehlendes_feld_zaehlt_nicht(self):
        for feld in fern_lauf.ANTWORT_FELDER:
            with self.subTest(feld=feld):
                self.verfaelschen = lambda antwort: {k: v for k, v in antwort.items() if k != feld}
                ergebnis = self.messen()
                self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"], ergebnis["image_digest"]), ("fehler", "rueckmeldung_feld_fehlt", ""))


class Pacht(FirmaTest):
    def setUp(self):
        super().setUp()
        kern.konfiguration_setzen(messlauf_fernvergabe=True)  # S-782: ausgeliefert aus

    def anforderung(self, kennung, commit="a" * 40, zustand="laeuft"):
        zeile = {"id": kennung, "produkt": "probe", "story": "S-1", "runde": 1, "team": "O1", "commit_hash": commit, "pruefung": "p",
                 "angefordert_von": "takt", "angefordert": "2026-01-01T00:00:00+00:00", "begonnen": kern.jetzt_iso(), "befund": "", "auswahl": "", "vergleich": ""}
        with kern.transaktion() as db:
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert, begonnen, rechner) "
                       "VALUES (?, 'probe', 'S-1', 1, 'O1', ?, 'p', ?, 'takt', ?, ?, 'firmen-mac')",
                       (kennung, commit, zustand, zeile["angefordert"], zeile["begonnen"]))
        return zeile

    def zeilen(self):
        with kern.transaktion() as db:
            return [dict(z) for z in db.execute("SELECT * FROM messlaeufe ORDER BY rowid")]

    def test_ein_rechner_hat_hoechstens_eine_pacht(self):
        eins, zwei = self.anforderung("ML-901"), self.anforderung("ML-902", "b" * 40)
        self.assertEqual(messlauf.pacht_vergeben(MODELL, "ML-901", eins, pruefen=lambda *_: None)["kennung"], fern_test.KENNUNG)
        self.assertIsNone(messlauf.pacht_vergeben(MODELL, "ML-902", zwei, pruefen=lambda *_: None))
        self.assertEqual([z["rechner"] for z in self.zeilen()], [fern_test.KENNUNG, "firmen-mac"])

    def test_ohne_gruenen_nachweis_keine_pacht(self):
        zeile = self.anforderung("ML-901")
        self.assertIsNone(messlauf.pacht_vergeben(MODELL, "ML-901", zeile, pruefen=lambda *_: "einrichtung_rot"))
        self.assertEqual(self.zeilen()[0]["rechner"], "firmen-mac")
        self.assertEqual(self.letzter(messlauf.PACHT_ABGEWIESEN)["daten"]["grund"], "einrichtung_rot")

    def test_s1_negativ_messrechner_mit_port_ohne_pacht_und_ohne_nachweis(self):
        """U3bb Festlegung 1 (Nachbesserung Runde 3, low): Am alten Stand rot: `fern_rechner` nahm einen Messrechner mit Feld `port`, und der Nachweis vor der
        Pacht (`ssh_pruefen.pruefen`, ohne Port) öffnete Sitzungen, bevor `fern_lauf.messen` abwies. Jetzt taugt der Eintrag nicht für eine Pacht: kein
        Nachweis, keine Sitzung, der Lauf bleibt auf dem Mac."""
        gefragt = []
        for nummer, port in enumerate((2201, 22, "22", None)):
            with self.subTest(port=port):
                mit = {"platforms": {**MODELL["platforms"], "messrechner": [{**EINTRAG, "port": port}]}}
                self.assertEqual(messlauf.fern_rechner(mit), [])
                kennung = f"ML-91{nummer}"
                zeile = self.anforderung(kennung, str(nummer) * 40)
                self.assertIsNone(messlauf.pacht_vergeben(mit, kennung, zeile, pruefen=lambda *a: gefragt.append(a)))
        self.assertEqual(gefragt, [], "kein Nachweis am Rechner")
        self.assertEqual({z["rechner"] for z in self.zeilen()}, {"firmen-mac"})
        # Gegenprobe: derselbe Eintrag ohne das Feld taugt, der Nachweis wird gefragt.
        self.assertEqual(messlauf.fern_rechner(MODELL), [EINTRAG])
        zeile = self.anforderung("ML-919", "9" * 40)
        self.assertEqual(messlauf.pacht_vergeben(MODELL, "ML-919", zeile, pruefen=lambda *a: gefragt.append(a))["kennung"], fern_test.KENNUNG)
        self.assertEqual(len(gefragt), 1)

    def test_leerer_schalter_localhost_und_falsches_intervall_ergeben_keine_pacht(self):
        for aenderung in ({"messrechner": ""}, {"messrechner": [{**EINTRAG, "adresse": "mess@localhost"}]},
                          {"messrechner": [{**EINTRAG, "adresse": "mess@127.0.0.1"}]}, {"messrechner": fern_test.MODELL["messrechner"]},
                          {"messpacht": {"herzschlag_s": 600}}, {"messpacht": None}, {"messimage": {"digests": {}}}):
            with self.subTest(aenderung=aenderung):
                self.assertEqual(messlauf.fern_rechner({"platforms": {**MODELL["platforms"], **aenderung}}), [])
        self.assertEqual(messlauf.fern_rechner(MODELL), [EINTRAG])

    def test_neuer_lauf_auf_dem_mac_nach_messrechner_weg(self):
        zeile = self.anforderung("ML-901")
        messlauf.pacht_vergeben(MODELL, "ML-901", zeile, pruefen=lambda *_: None)
        messlauf.abgebrochene_schliessen()
        alt, neu = self.zeilen()
        self.assertEqual((alt["zustand"], alt["grund"], alt["rechner"]), ("fehler", "messrechner_weg", fern_test.KENNUNG))
        self.assertEqual((neu["zustand"], neu["rechner"], neu["commit_hash"], neu["pruefung"], neu["angefordert"]),
                         ("angefordert", "firmen-mac", alt["commit_hash"], "p", alt["angefordert"]))
        self.assertIn("messrechner_weg", messlauf.OHNE_ERGEBNIS)
        with kern.transaktion() as db:
            db.execute("UPDATE messlaeufe SET zustand = 'laeuft' WHERE id = ?", (neu["id"],))
        self.assertIsNone(messlauf.pacht_vergeben(MODELL, neu["id"], {**zeile, "id": neu["id"]}, pruefen=lambda *_: None))

    def test_abgeloester_paechter_haelt_die_zeile_nicht(self):
        zeile = self.anforderung("ML-901")
        messlauf.pacht_vergeben(MODELL, "ML-901", zeile, pruefen=lambda *_: None)
        with kern.transaktion() as db:
            self.assertTrue(messlauf.pacht_gueltig(db, "ML-901", fern_test.KENNUNG, zeile["begonnen"]))
            self.assertFalse(messlauf.pacht_gueltig(db, "ML-901", "ANDERER", zeile["begonnen"]))
            self.assertFalse(messlauf.pacht_gueltig(db, "ML-901", fern_test.KENNUNG, "2000-01-01T00:00:00+00:00"))
            db.execute("UPDATE messlaeufe SET zustand = 'fehler' WHERE id = 'ML-901'")
            self.assertFalse(messlauf.pacht_gueltig(db, "ML-901", fern_test.KENNUNG, zeile["begonnen"]))

    def test_fernlauf_ohne_lebenszeichen_traegt_rechner_digest_und_start(self):
        fern = fern_test.Fern()
        fern.setUp()
        self.addCleanup(fern.doCleanups)
        (self.home / "produkte").mkdir()
        fern.repo.rename(self.home / "produkte" / "probe")
        zeile = self.anforderung("ML-901", fern.commit)
        messlauf.pacht_vergeben(MODELL, "ML-901", zeile, pruefen=lambda *_: None)
        definition = {"befehl": [*fern_test.BEFEHL, "discover", "-s", "plattformen/tests"], "zeitlimit_s": 60}

        def weg(argv, **_):
            raise fern_lauf.Abgebrochen(fern_lauf.WEG)
        lauf = messlauf.pacht_messen("ML-901", zeile, definition, MODELL, EINTRAG, runner=fern.runner, sitzung=weg)
        self.assertEqual((lauf["ergebnis"], lauf["grund"], lauf["image_digest"]), ("fehler", "messrechner_weg", ""))  # S-783: ohne Ergebnis kein Pin
        alt = self.zeilen()[0]
        self.assertEqual((alt["rechner"], alt["image_digest"]), (fern_test.KENNUNG, fern_test.DIGEST))
        self.assertTrue(alt["gestartet"])
        self.assertIsInstance(alt["gewartet_ms"], int)
        pacht = self.letzter(messlauf.PACHT)["daten"]
        self.assertEqual((pacht["rechner"], pacht["frist_s"], pacht["herzschlag_s"]), (fern_test.KENNUNG, 60, 120))


class FernAufbau(FirmaTest):
    """`messlauf.ausfuehren` mit dem Testmodell samt Mess-Image und Mac-Rest; Rechner, Nachweis, Fernlauf, das Modell des Commits und die Nachricht sind
    nachgestellt."""

    def setUp(self):
        super().setUp()
        m = modell_mit_messen()
        m["platforms"]["messimage"] = {"name": "coase-messimage", "kontext": "colima", **fern_test.MODELL["messimage"]}
        m["platforms"]["messpacht"] = {"herzschlag_s": 120}
        m["platforms"]["pruefungen"].append({"id": "org-mac-rest", "art": "test", "befehl": ["python3", "-m", "unittest", "discover", "-s", "plattformen/mac_rest"],
                                             "zeitlimit_s": 60, "nur_vor_zustimmung": True})
        schreibe_json(kern.modell_pfad(), m)
        kern.konfiguration_setzen(messlauf_fernvergabe=True)  # S-782: ausgeliefert aus
        self.digest = fern_test.DIGEST
        self.fernlaeufe = []
        self.antwort = {"ergebnis": "gruen", "grund": ""}
        self.ausgabe = AUSGABE
        self.waehrenddessen = lambda kennung: None
        for name, ersatz in (("modell_des_commits", lambda produkt, commit, m: m), ("fern_rechner", lambda m: [EINTRAG]),
                             ("nachweis_am_rechner", lambda m, e, **_: None), ("fern_messen", self.fern), ("_melden", lambda *a: None)):
            patch = mock.patch.object(messlauf, name, ersatz)
            patch.start()
            self.addCleanup(patch.stop)
        with kern.transaktion() as db:
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert, rechner) "
                       "VALUES ('ML-901', 'organisation', 'S-1', 1, 'O1', ?, 'org-bootstrap', 'angefordert', 'a1-ut', ?, 'firmen-mac')",
                       ("a" * 40, kern.jetzt_iso()))

    def fern(self, kennung, zeile, definition, modell, rechner, adresse, schluesseldatei, runner=None, sitzung=None, abbruch=None):
        self.fernlaeufe.append((kennung, rechner))
        messlauf.gestartet_festhalten(kennung, 5)
        self.waehrenddessen(kennung)
        return {**self.antwort, "ausgabe": self.ausgabe, "image_digest": self.digest, "dauer_ms": 1, "befund": {}}

    def zeilen(self):
        with kern.transaktion() as db:
            return [dict(z) for z in db.execute("SELECT * FROM messlaeufe ORDER BY rowid")]

    def verifiziert(self):
        """Eine frühere, übereinstimmende Ziehung: Der nächste Fernlauf wird nicht gezogen."""
        with kern.transaktion() as db:
            db.execute("INSERT INTO messlauf_stichproben (messlauf, rechner, epoche, gezogen, ergebnis, grund, gegen, stand) "
                       "VALUES ('ML-800', ?, ?, 1, 'gruen', '', 'ML-801', 'gleich')", (fern_test.KENNUNG, messlauf._epoche(db, EINTRAG)))

class Vergabe(FernAufbau):
    def setUp(self):
        super().setUp()
        # U13ba: Kopplung an den Mac-Rest nur außerhalb von linux/wsl; im Linux-Container sonst ohne Mac-Rest (Muster U10a)
        p = mock.patch.object(kern, "betriebsart", return_value="macos"); p.start(); self.addCleanup(p.stop)

    def test_fernlauf_traegt_die_felder_auch_in_der_kette(self):
        self.verifiziert()
        self.assertEqual(messlauf.ausfuehren("ML-901")["status"], "DECIDED")
        self.assertEqual(self.fernlaeufe, [("ML-901", fern_test.KENNUNG)])
        lauf, rest = self.zeilen()
        self.assertEqual((lauf["zustand"], lauf["rechner"], lauf["image_digest"]), ("gruen", fern_test.KENNUNG, self.digest))
        ende = self.letzter("messlauf.ende")["daten"]
        self.assertEqual((ende["rechner"], ende["image_digest"], ende["gewartet_ms"]), (fern_test.KENNUNG, self.digest, 5))
        self.assertTrue(ende["gestartet"])
        self.assertEqual((rest["pruefung"], rest["zustand"]), (messlauf.MAC_REST, "angefordert"))  # zählt nur mit Mac-Rest

    def test_messrechner_weg_dann_neuer_lauf_ohne_pacht(self):
        self.antwort = {"ergebnis": "fehler", "grund": "messrechner_weg"}
        messlauf.ausfuehren("ML-901")
        alt, neu = self.zeilen()
        self.assertEqual((alt["zustand"], alt["grund"]), ("fehler", "messrechner_weg"))
        self.assertEqual((neu["zustand"], neu["rechner"], neu["pruefung"]), ("angefordert", "firmen-mac", "org-bootstrap"))
        with mock.patch.object(messlauf.prueflauf, "commit_pruefen", lambda *a, **k: {"ergebnis": "rot", "grund": "exit 1", "ausgabe": "", "dauer_ms": 1}):
            messlauf.ausfuehren(neu["id"])
        self.assertEqual(len(self.fernlaeufe), 1)
        self.assertEqual((self.zeilen()[1]["zustand"], self.zeilen()[1]["rechner"]), ("rot", "firmen-mac"))

    def test_rueckmeldung_des_abgeloesten_paechters_schreibt_nichts(self):
        def abloesen(kennung):
            with kern.transaktion() as db:
                db.execute("UPDATE messlaeufe SET zustand = 'fehler', grund = 'abgeloest' WHERE id = ?", (kennung,))
        self.waehrenddessen = abloesen
        messlauf.ausfuehren("ML-901")
        [lauf] = self.zeilen()
        self.assertEqual((lauf["zustand"], lauf["grund"]), ("fehler", "abgeloest"))
        self.assertEqual(self.letzter(messlauf.PACHT_ABGEWIESEN)["daten"]["grund"], "abgeloest")

    def test_stop_beendet_die_pacht(self):
        def stop(kennung):
            raise kern.Verweigert("stop")
        self.waehrenddessen = stop
        self.assertEqual(messlauf.ausfuehren("ML-901")["grund"], "stop")
        [lauf] = self.zeilen()
        self.assertEqual((lauf["zustand"], lauf["rechner"], lauf["image_digest"]), ("angefordert", "firmen-mac", ""))


class MacRestAmFernlauf(FernAufbau):
    """S-752 (F-215:k8): Ein entfernter Lauf zählt für Bericht und Zustimmung nur zusammen mit dem Mac-Rest am selben Commit."""

    PLAN = [("organisation", "a" * 40, "org-bootstrap", [])]
    FEHLT = [("organisation", "a" * 40, messlauf.MAC_REST, [])]

    def setUp(self):
        super().setUp()
        # U13a: der Mac-Rest läuft nur unter macos; im Linux-Container sonst `mac_rest_nur_auf_dem_mac`
        p = mock.patch.object(kern, "betriebsart", return_value="macos"); p.start(); self.addCleanup(p.stop)

    def stand(self):
        definition = prueflauf.definition_sha(prueflauf.pruefungen(kern.modell())["org-bootstrap"])
        with kern.lesen() as db:
            voll = messlauf.vollmessung_stand(db, self.PLAN)
            return voll["fehlt"], [z["ursache"] for z in voll["rot"]], voll["gruen"], zustimmung._messlauf_uebernehmbar(db, "a" * 40, "org-bootstrap", definition)

    def mac(self, kennung, ergebnis):
        antwort = {"ergebnis": ergebnis, "grund": "" if ergebnis == "gruen" else "exit 1", "ausgabe": "", "dauer_ms": 1}
        with mock.patch.object(messlauf.prueflauf, "commit_pruefen", lambda *a, **k: antwort):
            messlauf.ausfuehren(kennung)

    def fernlauf(self):
        self.verifiziert()
        messlauf.ausfuehren("ML-901")
        self.assertEqual(self.fernlaeufe, [("ML-901", fern_test.KENNUNG)])
        return self.zeilen()[1]["id"]

    def test_ohne_mac_rest_zaehlt_der_fernlauf_nicht_mit_gruenem_zaehlt_er(self):
        rest = self.fernlauf()
        self.assertEqual(self.stand(), (self.FEHLT, [], [], None))
        self.mac(rest, "gruen")
        self.assertEqual(self.stand(), ([], [], ["ML-901"], "ML-901"))

    def test_roter_mac_rest_macht_den_fernlauf_rot(self):
        self.mac(self.fernlauf(), "rot")
        self.assertEqual(self.stand(), ([], ["mac_rest_rot"], [], None))

    def test_gezogener_fernlauf_zaehlt_auch_nach_der_gegenmessung_nur_mit_mac_rest(self):
        messlauf.ausfuehren("ML-901")
        gegen = self.zeilen()[1]["id"]
        container = {"ergebnis": "gruen", "grund": "", "ausgabe": AUSGABE, "image_digest": self.digest, "dauer_ms": 1, "befund": {}}
        with mock.patch.object(messlauf, "container_messen", lambda *a: container):
            messlauf.ausfuehren(gegen)
        self.assertEqual(self.zeilen()[0]["zustand"], "gruen")
        self.assertEqual(self.stand(), (self.FEHLT, [], [], None))


class ZeitlimitDerLeitung(FernAufbau):
    """S-783: Läuft die Uhr in Übertragung, Laden oder Sitzung ab, ist das kein Ergebnis über den Commit. `ausfuehren` mit dem echten `fern_messen`."""

    def test_verzoegerte_uebertragung_ergibt_eine_zeile_die_schon_ueberspringt(self):
        fern = fern_test.Fern()
        fern.setUp()
        self.addCleanup(fern.doCleanups)
        (self.home / "produkte").mkdir()
        fern.repo.rename(self.home / "produkte" / "organisation")
        with kern.transaktion() as db:
            db.execute("UPDATE messlaeufe SET commit_hash = ? WHERE id = 'ML-901'", (fern.commit,))

        def langsam(argv, **kw):
            if argv[0] != "docker":
                time.sleep(1.5)
            return fern.runner(argv, **kw)

        def fern_messen(kennung, zeile, definition, modell, rechner, adresse, schluesseldatei, runner=None, sitzung=None, abbruch=None):
            return ECHT_FERN_MESSEN(kennung, zeile, {**definition, "befehl": [*fern_test.BEFEHL, "discover", "-s", "plattformen/tests"], "zeitlimit_s": 1},
                                    MODELL, rechner, adresse, fern.wurzel / "id_ed25519", runner=langsam)
        with mock.patch.object(messlauf, "fern_messen", fern_messen):
            messlauf.ausfuehren("ML-901")
        alt, neu = self.zeilen()
        self.assertEqual((alt["zustand"], alt["grund"], alt["rechner"], alt["image_digest"]), ("fehler", "fern_zeitlimit", fern_test.KENNUNG, ""))
        self.assertEqual((neu["zustand"], neu["rechner"], neu["commit_hash"]), ("angefordert", "firmen-mac", fern.commit))
        with kern.lesen() as db:
            self.assertIsNone(messlauf._schon(db, "organisation", fern.commit, "org-bootstrap"))
        self.assertEqual(self.letzter(messlauf.UEBERTRAGUNG)["daten"]["image_digest"], fern_test.DIGEST)  # das Gesendete bleibt belegt


class Stichprobe(FernAufbau):
    """S-748: Ziehung, Zählen erst nach Gegenmessung, Sperre, Abweisung, Entsperrung."""

    def setUp(self):
        super().setUp()
        # U13bc: Die Gegenmessung im Container des Macs gibt es nur unter macos (`messlauf.gegenmessung_ort`); im Linux-Container sonst auf einem anderen
        # Messrechner (Muster U10a, U12a). Die Fälle unter linux und wsl stehen in tests/test_u13bc_gegenmessung.py.
        p = mock.patch.object(kern, "betriebsart", return_value="macos"); p.start(); self.addCleanup(p.stop)

    def gegenmessen(self, kennung, ergebnis="gruen", ausgabe=AUSGABE, digest=None):
        def container(*_a):
            return {"ergebnis": ergebnis, "grund": "" if ergebnis == "gruen" else "exit 1", "ausgabe": ausgabe,
                    "image_digest": self.digest if digest is None else digest, "dauer_ms": 9999, "befund": {}}
        with mock.patch.object(messlauf, "container_messen", container):
            return messlauf.ausfuehren(kennung)

    def anfordern(self, kennung, commit):
        with kern.transaktion() as db:
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert, rechner) "
                       "VALUES (?, 'organisation', 'S-1', 1, 'O1', ?, 'org-bootstrap', 'angefordert', 'a1-ut', ?, 'firmen-mac')",
                       (kennung, commit, kern.jetzt_iso()))

    def lauf(self, kennung):
        return next(z for z in self.zeilen() if z["id"] == kennung)

    def gegen(self, kennung="ML-901"):
        with kern.transaktion() as db:
            return db.execute("SELECT gegen FROM messlauf_stichproben WHERE messlauf = ?", (kennung,)).fetchone()["gegen"]

    def gesperrt(self):
        with kern.transaktion() as db:
            return messlauf.gesperrt(db, fern_test.KENNUNG)

    def sperren(self):
        with kern.transaktion() as db:
            db.execute("INSERT INTO messrechner_sperren (rechner, messlauf, gegen, gesperrt) VALUES (?, 'ML-1', 'ML-2', 'jetzt')", (fern_test.KENNUNG,))

    def test_ziehung_erster_lauf_und_danach_jeder_nte(self):
        gezogen = []
        for nummer in range(7):
            kennung = f"ML-{910 + nummer}"
            self.anfordern(kennung, str(nummer) * 40)
            messlauf.ausfuehren(kennung)
            if self.lauf(kennung)["grund"] == messlauf.GEGENMESSUNG_OFFEN:
                gezogen.append(nummer)
                self.gegenmessen(self.gegen(kennung))
        self.assertEqual(gezogen, [0, 3, 6])

    def test_zaehlen_erst_nach_der_gegenmessung_auf_dem_mac(self):
        messlauf.ausfuehren("ML-901")
        gegen = self.gegen()
        self.assertEqual((self.lauf("ML-901")["zustand"], self.lauf("ML-901")["grund"]), ("fehler", "gegenmessung_offen"))
        self.assertEqual((self.lauf(gegen)["zustand"], self.lauf(gegen)["commit_hash"]), ("angefordert", "a" * 40))
        with kern.transaktion() as db:
            self.assertIsNone(messlauf._voll_gemessen(db, "organisation", "a" * 40, "org-bootstrap"))
        self.gegenmessen(gegen)  # dauert 9999 ms statt 1 ms: die Dauer zählt nicht
        self.assertEqual(len(self.fernlaeufe), 1)  # die Gegenmessung bekommt keine Pacht
        self.assertEqual((self.lauf("ML-901")["zustand"], self.lauf(gegen)["rechner"]), ("gruen", "firmen-mac"))
        self.assertFalse(self.gesperrt())

    def test_sperre_bei_anderem_zustand_anderer_testzahl_oder_anderen_roten_tests(self):
        rot = "FAIL: test_a (m.K.test_a)\nRan 3 tests in 1.0s\n\nFAILED (failures=1)\n"
        for nummer, (fern, mac, abweichung) in enumerate((
                (("gruen", AUSGABE), ("rot", rot), ["zustand", "rote_tests"]),
                (("gruen", AUSGABE), ("gruen", AUSGABE.replace("Ran 3", "Ran 4")), ["testzahl"]),
                (("rot", rot), ("rot", rot.replace("test_a", "test_b")), ["rote_tests"]))):
            with self.subTest(abweichung=abweichung):
                with kern.transaktion() as db:
                    db.execute("UPDATE messrechner_sperren SET entsperrt = 'x' WHERE entsperrt = ''")
                kennung = f"ML-{920 + nummer}"
                self.anfordern(kennung, str(nummer) * 40)
                self.antwort, self.ausgabe = {"ergebnis": fern[0], "grund": ""}, fern[1]
                messlauf.ausfuehren(kennung)
                self.gegenmessen(self.gegen(kennung), *mac)
                self.assertEqual((self.lauf(kennung)["zustand"], self.lauf(kennung)["grund"]), ("fehler", "stichprobe_abweichend"))
                self.assertTrue(self.gesperrt())
                self.assertEqual(self.letzter(messlauf.SPERRE)["daten"]["abweichungen"], abweichung)

    def test_ohne_gegenmessung_zaehlt_der_lauf_nie_und_der_naechste_wird_gezogen(self):
        messlauf.ausfuehren("ML-901")
        self.gegenmessen(self.gegen(), "fehler", digest="")
        self.assertEqual(self.lauf("ML-901")["zustand"], "fehler")
        self.assertFalse(self.gesperrt())
        with kern.transaktion() as db:
            self.assertTrue(messlauf.stichprobe_ziehen(db, EINTRAG))

    def test_gesperrter_rechner_bekommt_keine_pacht(self):
        self.sperren()
        zeile = {**self.lauf("ML-901"), "begonnen": kern.jetzt_iso()}
        with kern.transaktion() as db:
            db.execute("UPDATE messlaeufe SET zustand = 'laeuft' WHERE id = 'ML-901'")
        self.assertIsNone(messlauf.pacht_vergeben(MODELL, "ML-901", zeile, pruefen=lambda *_: None))
        self.assertEqual(self.lauf("ML-901")["rechner"], "firmen-mac")

    def test_abweisung_der_rueckmeldung_eines_gesperrten_rechners(self):
        self.waehrenddessen = lambda kennung: self.sperren()
        messlauf.ausfuehren("ML-901")
        alt, neu = self.zeilen()
        self.assertEqual((alt["zustand"], alt["grund"], alt["ausgabe"]), ("fehler", "rechner_gesperrt", ""))
        self.assertEqual((neu["zustand"], neu["rechner"]), ("angefordert", "firmen-mac"))
        self.assertEqual(self.letzter(messlauf.PACHT_ABGEWIESEN)["daten"]["grund"], "rechner_gesperrt")

    def test_entsperren_nur_ueber_die_freigabe_danach_wird_wieder_gezogen(self):
        self.verifiziert()
        self.sperren()
        anfrage = {"art": "aktion", "was": "Messrechner entsperren", "warum": "Ursache behoben", "risiko": "erneute Abweichung", "rollback": "ablehnen",
                   "nachweis": "ML-1, ML-2", "gegenstand": {"wirkung": "messrechner_entsperren", "rechner": fern_test.KENNUNG}}
        with self.als("a1-autor-1"):
            kennung = self.ok(freigabe.freigabe_anfragen(**anfrage))["id"]
        self.assertTrue(self.gesperrt())  # die Anfrage allein entsperrt nicht
        with self.als(None):  # erteilen geht nur im eigenen Terminal
            self.ok(freigabe.erteilen(kennung, "sparring"))
        self.assertFalse(self.gesperrt())
        with kern.transaktion() as db:
            self.assertTrue(messlauf.stichprobe_ziehen(db, EINTRAG))  # neue Epoche: der erste Lauf wird gezogen
        with self.als("a1-autor-1"):
            self.nein(freigabe.freigabe_anfragen(**anfrage), "rechner_nicht_gesperrt")
        with self.als(None):
            self.ok(freigabe.ablehnen(kennung, "gruender", "Widerruf"))
        self.assertTrue(self.gesperrt())

    def test_ohne_gueltiges_n_keine_pacht(self):
        for n in (None, 0, 11, True, "3"):
            with self.subTest(n=n):
                self.assertIsNone(messlauf.stichprobe_n({**EINTRAG, "stichprobe_n": n}))
        self.assertEqual([messlauf.stichprobe_n({**EINTRAG, "stichprobe_n": n}) for n in (1, 10)], [1, 10])


class FernvergabeAus(FernAufbau):
    """S-782: Der Eintrag ist vollständig, der Schalter steht auf aus: keine Pacht, kein Fernlauf, keine Stichprobe, keine Gegenmessung."""

    def setUp(self):
        super().setUp()
        kern.konfiguration_setzen(messlauf_fernvergabe=False)

    def aus(self):
        kern.konfiguration_setzen(messlauf_fernvergabe=False)

    def an(self):
        kern.konfiguration_setzen(messlauf_fernvergabe=True)

    def mac(self, kennung):
        antwort = {"ergebnis": "gruen", "grund": "", "ausgabe": AUSGABE, "dauer_ms": 1}
        with mock.patch.object(messlauf.prueflauf, "commit_pruefen", lambda *a, **k: antwort):
            return messlauf.ausfuehren(kennung)

    def stichproben(self):
        with kern.transaktion() as db:
            return [dict(z) for z in db.execute("SELECT * FROM messlauf_stichproben ORDER BY rowid")]

    def test_s782_eintrag_vollstaendig_schalter_aus_kein_fernlauf(self):
        self.assertEqual(messlauf.fern_rechner(MODELL), [EINTRAG])
        with mock.patch.object(messlauf, "nachweis_am_rechner", lambda *a: self.fail("keine Verbindung zum Rechner")):
            self.mac("ML-901")
        self.assertEqual(self.fernlaeufe, [])
        [lauf] = self.zeilen()
        self.assertEqual((lauf["zustand"], lauf["rechner"]), ("gruen", "firmen-mac"))
        self.assertEqual(self.stichproben(), [])
        self.assertEqual([e for e in self.kette() if e["art"] in (messlauf.PACHT, messlauf.PACHT_ABGEWIESEN, messlauf.STICHPROBE)], [])

    def test_s782_nur_der_wert_true_schaltet_ein(self):
        for wert in (None, False, "true", 1, "an"):
            with self.subTest(wert=wert):
                self.assertFalse(messlauf.fernvergabe_aktiv({"messlauf_fernvergabe": wert}))
        self.assertFalse(messlauf.fernvergabe_aktiv({}))

    def test_s782_rueckmeldung_nach_dem_ausschalten_zaehlt_nicht(self):
        self.an()
        self.verifiziert()
        self.waehrenddessen = lambda kennung: self.aus()
        messlauf.ausfuehren("ML-901")
        alt, neu = self.zeilen()
        self.assertEqual((alt["zustand"], alt["grund"], alt["ausgabe"]), ("fehler", "fernvergabe_aus", ""))
        self.assertEqual((neu["zustand"], neu["rechner"]), ("angefordert", "firmen-mac"))
        self.assertEqual(self.letzter(messlauf.PACHT_ABGEWIESEN)["daten"]["grund"], "fernvergabe_aus")
        self.assertIn("fernvergabe_aus", messlauf.OHNE_ERGEBNIS)
        self.assertEqual([z["messlauf"] for z in self.stichproben()], ["ML-800"])  # nur die Vorgeschichte

    def test_s782_offene_gegenmessung_wird_nicht_verglichen(self):
        self.an()
        messlauf.ausfuehren("ML-901")  # gezogen
        gegen = self.zeilen()[1]["id"]
        self.aus()
        with mock.patch.object(messlauf, "container_messen", lambda *a: self.fail("keine Gegenmessung")):
            self.mac(gegen)
        [probe] = self.stichproben()
        self.assertEqual(probe["stand"], "ohne_gegenmessung")
        self.assertEqual(self.zeilen()[0]["zustand"], "fehler")  # der gezogene Fernlauf zählt nie
        with kern.transaktion() as db:
            self.assertFalse(messlauf.gesperrt(db, fern_test.KENNUNG))


class FernvergabeSchalter(FirmaTest):
    """S-782: `./firma messlauf-fernvergabe einschalten|ausschalten`, nur der Gründer im eigenen Terminal."""

    def an(self):
        return messlauf.fernvergabe_aktiv()

    def schalten(self, stand, mensch="gruender"):
        with self.als(None):
            return messlauf.fernvergabe_schalten_mensch(mensch, stand)

    def geschaltet(self):
        return [e for e in self.kette() if e["art"] == messlauf.FERNVERGABE_SCHALTEN and e["ergebnis"] == "DECIDED"]

    def firma(self, *argumente):
        ausgabe = io.StringIO()
        with contextlib.redirect_stdout(ausgabe):
            code = contextvars.copy_context().run(cli.main, list(argumente))
        return code, ausgabe.getvalue()

    def test_s782_ausgeliefert_aus(self):
        self.assertFalse(self.an())
        self.assertEqual(self.geschaltet(), [])

    def test_s782_ein_schaltet_und_steht_in_der_kette(self):
        with self.als(None):
            code, text = self.firma("messlauf-fernvergabe", "einschalten", "--mensch", "gruender")
        self.assertEqual(code, 0, text)
        self.assertTrue(self.an())
        [zeile] = self.geschaltet()
        self.assertEqual((zeile["agent"], zeile["daten"]), ("mensch:gruender", {"stand": "an", "vorher": "aus"}))

    def test_s782_aus_widerruft_die_fernvergabe(self):
        self.ok(self.schalten("an"))
        with self.als(None):
            code, text = self.firma("messlauf-fernvergabe", "ausschalten", "--mensch", "gruender")
        self.assertEqual(code, 0, text)
        self.assertFalse(self.an())
        zeile = {"produkt": "probe", "story": "S-1", "commit_hash": "a" * 40, "pruefung": "p"}
        self.assertIsNone(messlauf.pacht_vergeben(MODELL, "ML-901", zeile, pruefen=lambda *_: self.fail("keine Verbindung")))
        self.assertEqual([(z["daten"]["stand"], z["daten"]["vorher"]) for z in self.geschaltet()], [("an", "aus"), ("aus", "an")])

    def test_s782_jede_andere_identitaet_wird_abgewiesen(self):
        wege = set()
        for stand in ("an", "aus"):
            for agent in ("a1-autor-1", "a1-po", kern.STAB_AGENT, "unternehmensarchitekt"):
                with self.subTest(stand=stand, agent=agent), self.als(agent):
                    wege.add(self.nein(messlauf.fernvergabe_schalten_mensch("gruender", stand), "nur_gruender_terminal")["daten"]["weg"])
            for art in ("chat", "dauerauftrag", "vollmacht"):
                with self.subTest(stand=stand, art=art), kern.im_kontext(architekt(art)):
                    wege.add(self.nein(messlauf.fernvergabe_schalten_mensch("gruender", stand), "nur_gruender_terminal")["daten"]["weg"])
            with self.als(None), mock.patch.dict(os.environ, {"COASE_SITZUNG": "S-1"}):
                wege.add(self.nein(messlauf.fernvergabe_schalten_mensch("gruender", stand), "nur_gruender_terminal")["daten"]["weg"])
            wege.add(self.nein(self.schalten(stand, "sparring"), "nur_gruender_terminal")["daten"]["weg"])
        self.assertEqual(wege, {"agent", "architektenweg", "sitzung", "nur_gruender"})
        with self.als("a1-autor-1"):
            code, text = self.firma("messlauf-fernvergabe", "einschalten", "--mensch", "gruender")
        self.assertEqual(code, 1, text)
        self.assertIn("nur_gruender_terminal", text)
        self.assertFalse(self.an())
        self.assertEqual(self.geschaltet(), [])

    def test_s782_ohne_kettenzeile_bleibt_der_schalter(self):
        with mock.patch.object(kern, "nachweis", side_effect=kern.Verweigert("kette_gesperrt")):
            self.nein(self.schalten("an"))
        self.assertFalse(self.an())


class S796Verteilung(FirmaTest):
    """S-796: Plätze je Rechner (k1), Vorrang nach erwarteter Dauer (k2), Wartezeit vor dem Mac (k4). Rechner nachgestellt, Uhr und Schlaf ersetzt."""
    anforderung = Pacht.anforderung
    zeilen = Pacht.zeilen

    def setUp(self):
        super().setUp()
        kern.konfiguration_setzen(messlauf_fernvergabe=True)
        self.uhr = [0.0]
        self.geschlafen = []
        self.beim_schlafen = None

        def schlafen(s):
            self.geschlafen.append(s)
            self.uhr[0] += s
            if self.beim_schlafen:
                self.beim_schlafen()
        for name, wert in (("UHR", lambda: self.uhr[0]), ("SCHLAFEN", schlafen)):
            patcher = mock.patch.object(messlauf, name, wert)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(messlauf.WARTEND.clear)

    def modell(self, **felder):
        return {"platforms": {**MODELL["platforms"], "messrechner": [{**EINTRAG, **felder}]}}

    def gruen(self, kennung, pruefung, dauer_ms):
        with kern.transaktion() as db:
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert, rechner, dauer_ms) "
                       "VALUES (?, 'probe', 'S-1', 1, 'O1', ?, ?, 'gruen', 'takt', '2026-01-01T00:00:00+00:00', 'firmen-mac', ?)", (kennung, "c" * 40, pruefung, dauer_ms))

    def frei(self, kennung):
        with kern.transaktion() as db:
            db.execute("UPDATE messlaeufe SET zustand = 'gruen' WHERE id = ?", (kennung,))

    def test_k1_zwei_laeufe_auf_rechner_mit_laeufe_2_ohne_laeufe_nur_einer(self):
        eins, zwei = self.anforderung("ML-901"), self.anforderung("ML-902", "b" * 40)
        modell = self.modell(laeufe=2)
        self.assertEqual(messlauf.pacht_vergeben(modell, "ML-901", eins, pruefen=lambda *_: None)["kennung"], fern_test.KENNUNG)
        self.assertEqual(messlauf.pacht_vergeben(modell, "ML-902", zwei, pruefen=lambda *_: None)["kennung"], fern_test.KENNUNG)
        self.assertEqual([z["rechner"] for z in self.zeilen()], [fern_test.KENNUNG, fern_test.KENNUNG])
        drei = self.anforderung("ML-903", "d" * 40)
        self.assertIsNone(messlauf.pacht_vergeben(modell, "ML-903", drei, pruefen=lambda *_: None))
        self.assertEqual(self.zeilen()[2]["rechner"], "firmen-mac")

    def test_k1_ohne_laeufe_gilt_1(self):
        eins, zwei = self.anforderung("ML-901"), self.anforderung("ML-902", "b" * 40)
        self.assertEqual(messlauf.pacht_vergeben(MODELL, "ML-901", eins, pruefen=lambda *_: None)["kennung"], fern_test.KENNUNG)
        self.assertIsNone(messlauf.pacht_vergeben(MODELL, "ML-902", zwei, pruefen=lambda *_: None))
        self.assertEqual([z["rechner"] for z in self.zeilen()], [fern_test.KENNUNG, "firmen-mac"])
        for wert in (0, -1, True, "2", 65, None):
            self.assertEqual(messlauf.laeufe_je_rechner({**EINTRAG, "laeufe": wert}), 1)

    def test_k4_nach_freiwerden_entfernt(self):
        eins, zwei = self.anforderung("ML-901"), self.anforderung("ML-902", "b" * 40)
        self.assertEqual(messlauf.pacht_mit_warten(MODELL, "ML-901", eins, pruefen=lambda *_: None)["kennung"], fern_test.KENNUNG)
        self.beim_schlafen = lambda: self.frei("ML-901")
        self.assertEqual(messlauf.pacht_mit_warten(MODELL, "ML-902", zwei, pruefen=lambda *_: None)["kennung"], fern_test.KENNUNG)
        self.assertEqual(len(self.geschlafen), 1)
        self.assertEqual(self.zeilen()[1]["rechner"], fern_test.KENNUNG)

    def test_k4_ohne_freiwerden_nach_n_sekunden_auf_dem_mac(self):
        for modell, soll in ((MODELL, 60), (self.modell(warten_s=10), 10)):
            with self.subTest(soll=soll):
                self.uhr[0], self.geschlafen[:] = 0.0, []
                with kern.transaktion() as db:
                    db.execute("DELETE FROM messlaeufe")
                eins, zwei = self.anforderung("ML-901"), self.anforderung("ML-902", "b" * 40)
                self.assertTrue(messlauf.pacht_mit_warten(modell, "ML-901", eins, pruefen=lambda *_: None))
                self.assertIsNone(messlauf.pacht_mit_warten(modell, "ML-902", zwei, pruefen=lambda *_: None))
                self.assertAlmostEqual(sum(self.geschlafen), soll)
                self.assertEqual(self.zeilen()[1]["rechner"], "firmen-mac")
                self.assertEqual(messlauf.WARTEND, {})

    def test_k4_abweisung_wartet_nicht(self):
        zeile = self.anforderung("ML-901")
        self.assertIsNone(messlauf.pacht_mit_warten(MODELL, "ML-901", zeile, pruefen=lambda *_: "einrichtung_rot"))
        self.assertEqual(self.geschlafen, [])

    def test_k2_erwartete_dauer_aus_gruenen_laeufen(self):
        self.gruen("ML-801", "schwer", 9000)
        self.gruen("ML-802", "schwer", 11000)
        with kern.lesen() as db:
            self.assertEqual(messlauf.erwartete_dauer_ms(db, "schwer"), 10000)
            self.assertEqual(messlauf.erwartete_dauer_ms(db, "unbekannt"), 0)

    def test_k2_wartet_ein_schwerer_lauf_geht_der_leichte_sofort_auf_den_mac(self):
        self.gruen("ML-801", "p", 100)  # leicht, etwa org-modell
        eins, zwei = self.anforderung("ML-901"), self.anforderung("ML-902", "b" * 40)
        self.assertTrue(messlauf.pacht_mit_warten(MODELL, "ML-901", eins, pruefen=lambda *_: None))
        messlauf.WARTEND["ML-950"] = 600000  # ein schwerer Lauf wartet auf den Rechner
        self.assertIsNone(messlauf.pacht_mit_warten(MODELL, "ML-902", zwei, pruefen=lambda *_: self.fail("keine Pacht")))
        self.assertEqual(self.geschlafen, [])
        self.assertEqual(self.zeilen()[2]["rechner"], "firmen-mac")

    def test_k2_der_schwere_bekommt_den_frei_werdenden_platz(self):
        self.gruen("ML-801", "p", 600000)  # die Prüfung dieses Laufs ist schwer
        eins, zwei = self.anforderung("ML-901"), self.anforderung("ML-902", "b" * 40)
        self.assertTrue(messlauf.pacht_mit_warten(MODELL, "ML-901", eins, pruefen=lambda *_: None))
        messlauf.WARTEND["ML-950"] = 100  # ein leichter wartet, er hat keinen Vorrang
        self.beim_schlafen = lambda: self.frei("ML-901")
        self.assertEqual(messlauf.pacht_mit_warten(MODELL, "ML-902", zwei, pruefen=lambda *_: None)["kennung"], fern_test.KENNUNG)


class S796MacRest(FernAufbau):
    """S-796 k3: Der Mac-Rest misst immer auf dem Firmen-Mac, auch wenn ein Messrechner frei ist; die Vergabe wird für ihn nie gefragt."""
    fernlauf = MacRestAmFernlauf.fernlauf
    mac = MacRestAmFernlauf.mac

    def setUp(self):
        super().setUp()
        # U13a (Zusammenführung 0.19.10): der Mac-Rest läuft nur unter macos; im Linux-Container gäbe es sonst keinen gekoppelten Mac-Rest
        p = mock.patch.object(kern, "betriebsart", return_value="macos"); p.start(); self.addCleanup(p.stop)

    def test_k3_mac_rest_auf_dem_firmen_mac_auch_bei_freiem_rechner(self):
        rest = self.fernlauf()
        gefragt = []
        with mock.patch.object(messlauf, "pacht_mit_warten", lambda *a, **k: gefragt.append(a[1])):
            self.mac(rest, "gruen")
        zeile = next(z for z in self.zeilen() if z["id"] == rest)
        self.assertEqual((zeile["pruefung"], zeile["rechner"], zeile["zustand"], gefragt), (messlauf.MAC_REST, "firmen-mac", "gruen", []))


if __name__ == "__main__":
    unittest.main()
