"""U13bc (Umzug WSL, U13ba-F2 = (a), Gruender 13.12., Eintrag 116): Ort der Gegenmessung nach dem Umzug. S-748 bleibt unverändert streng: Ein gezogener
Fernlauf zählt erst nach gleicher Gegenmessung. Mit Docker am Firmenrechner (macos) misst wie bisher der Container des Macs gegen (Container gegen Container);
ohne Docker (linux, wsl) ein Messrechner ungleich dem Erstmessenden (Fernlauf gegen Fernlauf), nie lokal und nie im Container. Ohne einen solchen Rechner
und auf dem Rechner des Erstmessenden gibt es keinen Vergleich, und der gezogene Lauf zählt nie.

Aufbau wie `test_messpacht.FernAufbau`: Rechner, Nachweis, Fernlauf und Nachricht sind nachgestellt; an echter Hardware prüft dieser Test nichts.
Dazu k2: die Messanleitung U17-M5 in plattformen/OFFEN.md."""
import base64
import json
import unittest
from pathlib import Path
from unittest import mock

from hilfe import FirmaTest  # setzt sys.path auf plattformen/; muss vor fern_lauf stehen

import container_lauf
import kern
import messlauf
import test_fern_lauf as fern_test
import test_messpacht as pacht_test  # als Modul, damit unittest die Tests von dort hier nicht noch einmal sammelt

AUSGABE, EINTRAG, MODELL = pacht_test.AUSGABE, pacht_test.EINTRAG, pacht_test.MODELL
FernAufbau = pacht_test.FernAufbau  # ohne Tests
anforderung = pacht_test.Pacht.anforderung  # Funktion, keine Testklasse im Namensraum

REPO = Path(messlauf.__file__).resolve().parent.parent
ZWEITER = {**EINTRAG, "kennung": "WEGWERF-2", "adresse": "mess@rechner2",
           "host_schluessel": "ssh-ed25519 " + base64.b64encode(b"zweiter-host-schluessel").decode()}
ERSTER = EINTRAG["kennung"]
EINTRAG_116 = REPO / "decisions" / "2026-12-13-116-u13bc-gegenmessung-auf-dem-anderen-messrechner.md"


class GegenAufbau(FernAufbau):
    """Wie `FernAufbau`, dazu eine Betriebsart (`ART`) und die Liste der Messrechner `self.rechner` (erst der Erstmessende, dann der zweite). Keine Tests."""

    ART = "linux"

    def setUp(self):
        super().setUp()
        self.rechner = [EINTRAG, ZWEITER]
        self.container_gerufen, self.lokal_gerufen = [], []
        for ziel, name, ersatz in ((kern, "betriebsart", lambda: self.ART), (messlauf, "fern_rechner", lambda m: list(self.rechner)),
                                   (messlauf, "container_messen", self.container), (messlauf.prueflauf, "commit_pruefen", self.lokal)):
            p = mock.patch.object(ziel, name, ersatz)
            p.start()
            self.addCleanup(p.stop)

    def container(self, *argumente):
        self.container_gerufen.append(argumente[0])
        return {"ergebnis": "gruen", "grund": "", "ausgabe": self.ausgabe, "image_digest": self.digest, "dauer_ms": 9999, "befund": {}}

    def lokal(self, *argumente, **_):
        self.lokal_gerufen.append(argumente)
        return {"ergebnis": "gruen", "grund": "", "ausgabe": self.ausgabe, "dauer_ms": 1}

    def lauf(self, kennung):
        return next(z for z in self.zeilen() if z["id"] == kennung)

    def probe(self, kennung="ML-901"):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM messlauf_stichproben WHERE messlauf = ?", (kennung,)).fetchone())

    def gesperrt(self, rechner):
        with kern.lesen() as db:
            return messlauf.gesperrt(db, rechner)

    def gezogen(self):
        """Der erste Fernlauf ML-901 geht an den Erstmessenden und wird gezogen; liefert die Kennung der Gegenmessung."""
        messlauf.ausfuehren("ML-901")
        self.assertEqual(self.fernlaeufe, [("ML-901", ERSTER)])
        self.assertEqual((self.lauf("ML-901")["zustand"], self.lauf("ML-901")["grund"]), ("fehler", messlauf.GEGENMESSUNG_OFFEN))
        gegen = self.probe()["gegen"]
        self.assertEqual((self.lauf(gegen)["zustand"], self.lauf(gegen)["commit_hash"]), ("angefordert", "a" * 40))
        return gegen


class AndererMessrechner(GegenAufbau):
    """k1, Festlegung 2: Unter linux misst die Gegenmessung auf einem Messrechner ungleich dem Erstmessenden; bei gleichem Ergebnis zählt der gezogene Lauf."""

    def test_s1_linux_gegenmessung_auf_dem_anderen_messrechner(self):
        gegen = self.gezogen()
        self.ok(messlauf.ausfuehren(gegen))
        self.assertEqual(self.fernlaeufe, [("ML-901", ERSTER), (gegen, ZWEITER["kennung"])], "Fernlauf gegen Fernlauf")
        self.assertEqual((self.container_gerufen, self.lokal_gerufen), ([], []), "nie im Container, nie lokal")
        zeile = self.lauf(gegen)
        # U13be (Festlegung 1): bis U13bc stand hier ("gruen", ...): Die Gegenmessung zählte als gewöhnlicher Fernlauf des nie gezogenen Rechners. Jetzt
        # zählt sie nur als Gegenmessung: `fehler`/`nur_gegenmessung`, Rechner und Digest bleiben als Herkunft, das Ergebnis steht im Befund.
        self.assertEqual((zeile["zustand"], zeile["grund"], zeile["rechner"], zeile["image_digest"]),
                         ("fehler", messlauf.NUR_GEGENMESSUNG, ZWEITER["kennung"], self.digest))
        self.assertEqual(self.probe()["stand"], "gleich")
        self.assertEqual((self.lauf("ML-901")["zustand"], self.lauf("ML-901")["grund"]), ("gruen", ""), "erst jetzt zählt der gezogene Lauf")
        self.assertFalse(self.gesperrt(ERSTER))
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM messlauf_stichproben WHERE messlauf = ?", (gegen,)).fetchone(), "die Gegenmessung wird nie gezogen")
        pacht = [e["daten"] for e in self.kette() if e["art"] == messlauf.PACHT]
        self.assertEqual([p["rechner"] for p in pacht], [ERSTER, ZWEITER["kennung"]])

    def test_s1_negativ_abweichung_auf_dem_anderen_messrechner_sperrt_den_erstmessenden(self):
        """S-748 unverändert streng: Weicht der zweite Rechner ab, zählt der gezogene Lauf nie, und der Erstmessende ist gesperrt."""
        gegen = self.gezogen()
        self.ausgabe = AUSGABE.replace("Ran 3", "Ran 4")
        messlauf.ausfuehren(gegen)
        self.assertEqual(self.fernlaeufe[-1], (gegen, ZWEITER["kennung"]))
        self.assertEqual(self.probe()["stand"], "abweichend")
        self.assertEqual((self.lauf("ML-901")["zustand"], self.lauf("ML-901")["grund"]), ("fehler", messlauf.STICHPROBE_ABWEICHEND))
        self.assertTrue(self.gesperrt(ERSTER))
        self.assertEqual(self.letzter(messlauf.SPERRE)["daten"]["abweichungen"], ["testzahl"])


class AndererMessrechnerWsl(AndererMessrechner):
    """Dasselbe unter wsl."""

    ART = "wsl"


class OhneGegenmessung(GegenAufbau):
    """Festlegung 3 (a): Unter linux ohne Messrechner ungleich dem Erstmessenden gibt es keine Gegenmessung; der gezogene Lauf zählt nicht."""

    def pruefen_ohne(self, gegen):
        self.ok(messlauf.ausfuehren(gegen))
        self.assertEqual(self.fernlaeufe, [("ML-901", ERSTER)], "nie an den Erstmessenden")
        self.assertEqual((self.container_gerufen, self.lokal_gerufen), ([], []), "kein Container, kein lokaler Lauf als Gegenmessung")
        zeile = self.lauf(gegen)
        self.assertEqual((zeile["zustand"], zeile["grund"], zeile["image_digest"]), ("fehler", messlauf.GEGENMESSUNG_OHNE_RECHNER, ""))
        self.assertIn(messlauf.GEGENMESSUNG_OHNE_RECHNER, messlauf.OHNE_ERGEBNIS)
        self.assertEqual(self.probe()["stand"], "ohne_gegenmessung")
        self.assertEqual((self.lauf("ML-901")["zustand"], self.lauf("ML-901")["grund"]), ("fehler", messlauf.GEGENMESSUNG_OFFEN), "zählt nie")
        with kern.lesen() as db:
            self.assertIsNone(messlauf._voll_gemessen(db, "organisation", "a" * 40, "org-bootstrap"))
            self.assertTrue(messlauf.stichprobe_ziehen(db, EINTRAG), "der nächste Fernlauf wird wieder gezogen")
        self.assertFalse(self.gesperrt(ERSTER))

    def test_s3_negativ_main_linux_nur_der_erstmessende_zaehlt_nicht(self):
        self.rechner = [EINTRAG]
        self.pruefen_ohne(self.gezogen())

    def test_s3_negativ_main_linux_zweiter_rechner_gesperrt_zaehlt_nicht(self):
        gegen = self.gezogen()
        with kern.transaktion() as db:
            db.execute("INSERT INTO messrechner_sperren (rechner, messlauf, gegen, gesperrt) VALUES (?, 'ML-1', 'ML-2', 'jetzt')", (ZWEITER["kennung"],))
        self.pruefen_ohne(gegen)


class GleicherRechner(GegenAufbau):
    """Festlegung 3 (b): Eine Gegenmessung auf demselben Rechner wie die Erstmessung zählt nicht, auch bei gleichem Ergebnis."""

    def ziehung(self, gegen_rechner):
        with kern.transaktion() as db:
            db.execute("DELETE FROM messlaeufe")
            db.execute("DELETE FROM messlauf_stichproben")
            for kennung, zustand, grund, rechner in (("ML-950", "fehler", messlauf.GEGENMESSUNG_OFFEN, ERSTER), ("ML-951", "gruen", "", gegen_rechner)):
                db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, grund, angefordert_von, angefordert, rechner, "
                           "image_digest, ausgabe) VALUES (?, 'organisation', 'S-1', 1, 'O1', ?, 'org-bootstrap', ?, ?, 'a1-ut', ?, ?, ?, ?)",
                           (kennung, "b" * 40, zustand, grund, kern.jetzt_iso(), rechner, self.digest, AUSGABE))
            db.execute("INSERT INTO messlauf_stichproben (messlauf, rechner, epoche, gezogen, ergebnis, grund, gegen, stand) "
                       "VALUES ('ML-950', ?, ?, 1, 'gruen', '', 'ML-951', 'offen')", (ERSTER, messlauf._epoche(db, EINTRAG)))
            messlauf.stichproben_abgleichen(db)
        return self.probe("ML-950")["stand"], self.lauf("ML-950")["zustand"]

    def test_s3_negativ_gegenmessung_auf_demselben_rechner_zaehlt_nicht(self):
        self.assertEqual(self.ziehung(ERSTER), ("ohne_gegenmessung", "fehler"))
        self.assertFalse(self.gesperrt(ERSTER))
        self.assertEqual(self.ziehung(ZWEITER["kennung"]), ("gleich", "gruen"), "Gegenprobe: auf dem anderen Rechner zählt sie")

    def test_s3_negativ_pacht_der_gegenmessung_nie_an_den_erstmessenden(self):
        modell = {"platforms": {**MODELL["platforms"], "messrechner": [EINTRAG, ZWEITER]}}
        self.rechner = [EINTRAG, ZWEITER]
        zeile = anforderung(self, "ML-960", "c" * 40)
        self.assertEqual(messlauf.pacht_vergeben(modell, "ML-960", zeile, pruefen=lambda *_: None, ausser=ERSTER)["kennung"], ZWEITER["kennung"])
        self.rechner = [EINTRAG]
        zeile = anforderung(self, "ML-961", "d" * 40)
        self.assertIsNone(messlauf.pacht_vergeben(modell, "ML-961", zeile, pruefen=lambda *_: None, ausser=ERSTER))
        self.assertIsNone(messlauf.pacht_mit_warten(modell, "ML-961", zeile, pruefen=lambda *_: None, ausser=ERSTER))
        self.assertEqual(self.lauf("ML-961")["rechner"], container_lauf.RECHNER)

    def test_s3_negativ_nur_der_gezogene_lauf_sperrt_die_pacht_nicht(self):
        """Ein Fernlauf ohne Ergebnis am Commit sperrt die Vergabe weiter (S-743); ausgenommen ist nur der gezogene Lauf der Ziehung selbst."""
        self.rechner = [EINTRAG, ZWEITER]
        with kern.transaktion() as db:
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, grund, angefordert_von, angefordert, rechner) "
                       "VALUES ('ML-970', 'probe', 'S-1', 1, 'O1', ?, 'p', 'fehler', ?, 'takt', ?, ?)",
                       ("e" * 40, messlauf.GEGENMESSUNG_OFFEN, kern.jetzt_iso(), ERSTER))
        zeile = anforderung(self, "ML-971", "e" * 40)
        self.assertIsNone(messlauf.pacht_vergeben(MODELL, "ML-971", zeile, pruefen=lambda *_: None, ausser=ERSTER), "ohne Angabe sperrt er")
        self.assertEqual(messlauf.pacht_vergeben(MODELL, "ML-971", zeile, pruefen=lambda *_: None, ausser=ERSTER, gezogen="ML-970")["kennung"],
                         ZWEITER["kennung"])
        zeile = anforderung(self, "ML-972", "e" * 40)
        with kern.transaktion() as db:
            db.execute("UPDATE messlaeufe SET zustand = 'fehler', grund = 'messrechner_weg', rechner = ? WHERE id = 'ML-971'", (ZWEITER["kennung"],))
        self.assertIsNone(messlauf.pacht_vergeben(MODELL, "ML-972", zeile, pruefen=lambda *_: None, ausser=ERSTER, gezogen="ML-970"),
                          "ein anderer Fernlauf ohne Ergebnis sperrt weiter")


class DarwinGegenprobe(GegenAufbau):
    """Festlegung 3 (c): Unter macos misst wie bisher der Container des Firmen-Macs gegen, auch wenn ein zweiter Messrechner frei ist."""

    ART = "macos"

    def test_s3_darwin_gegenmessung_im_container_des_macs_unveraendert(self):
        self.assertEqual(messlauf.gegenmessung_ort(), messlauf.GEGEN_CONTAINER)
        gegen = self.gezogen()
        self.ok(messlauf.ausfuehren(gegen))
        self.assertEqual(self.fernlaeufe, [("ML-901", ERSTER)], "keine Pacht für die Gegenmessung")
        self.assertEqual((self.container_gerufen, self.lokal_gerufen), ([gegen], []))
        self.assertEqual(self.lauf(gegen)["rechner"], container_lauf.RECHNER)
        self.assertEqual(self.probe()["stand"], "gleich")
        self.assertEqual(self.lauf("ML-901")["zustand"], "gruen")

    def test_s3_weiche_je_betriebsart(self):
        for art, ort in (("macos", messlauf.GEGEN_CONTAINER), ("linux", messlauf.GEGEN_ANDERER_RECHNER), ("wsl", messlauf.GEGEN_ANDERER_RECHNER)):
            with self.subTest(art=art), mock.patch.object(kern, "betriebsart", return_value=art):
                self.assertEqual(messlauf.gegenmessung_ort(), ort)
        with mock.patch.object(kern, "betriebsart", side_effect=kern.Verweigert("betriebsart_unbekannt")):
            self.assertEqual(messlauf.gegenmessung_ort(), messlauf.GEGEN_ANDERER_RECHNER, "ohne Docker nie der Container")
        with mock.patch.object(container_lauf, "docker_auf_diesem_rechner", return_value=True):
            self.assertEqual(messlauf.gegenmessung_ort(), messlauf.GEGEN_CONTAINER, "die eine Weiche ist Docker am Firmenrechner")


class ImModell(unittest.TestCase):
    """k1: F2 steht im Modell, wo Stichprobe/Gegenmessung (S-748) und der Colima-Container des Macs stehen, mit Entscheidungseintrag 116."""

    def test_s1_f2_im_modell_und_im_eintrag(self):
        rechner = (REPO / "model" / "abschnitte" / "messrechner.yaml").read_text(encoding="utf-8")
        image = (REPO / "model" / "abschnitte" / "messimage.yaml").read_text(encoding="utf-8")
        for name, text in (("messrechner.yaml", rechner), ("messimage.yaml", image)):
            for teil in ("U13bc", "Eintrag 116", "anderen Messrechner"):
                self.assertTrue(teil in text, f"{teil} fehlt in {name}")
        self.assertTrue(messlauf.GEGENMESSUNG_OHNE_RECHNER in rechner, "Grund fehlt in messrechner.yaml")


class Messanleitung:  # S-1486: liest private Doku, läuft in internes Dokument
    """k2: Die Messanleitung U17-M5 „ein gezählter Messlauf auf Main“ steht in plattformen/OFFEN.md, mit Befehlen, Erwartung, Grün und Wer handelt."""

    def abschnitt(self):
        text = (REPO / "plattformen" / "OFFEN.md").read_text(encoding="utf-8")
        kopf = "## U13bc "
        self.assertTrue(kopf in text, "Abschnitt U13bc fehlt in OFFEN.md")
        teil = text.split(kopf, 1)[1]
        return teil.split("\n## ", 1)[0]

    def test_s4_messanleitung_u17_m5_konkret(self):
        teil = self.abschnitt()
        self.assertTrue("U17-M5" in teil, "U17-M5 fehlt im Abschnitt")
        for befehl in ("./firma umgebung pruefen", "./firma pruefen", "./firma messlauf-fernvergabe ausschalten --mensch gruender",
                       "./firma messlauf-container ausschalten --mensch gruender", "./firma messlaeufe --story", "./firma messlaeufe --id",
                       "./firma messlauf-fernvergabe einschalten --mensch gruender"):
            self.assertTrue(befehl in teil, f"Befehl fehlt: {befehl}")
        for erwartung in ("Erwartung", "Grün gilt", "image_digest", "gegenmessung_offen", "gleich", messlauf.GEGENMESSUNG_OHNE_RECHNER,
                          "Wer handelt: Architekt (Main misst)"):
            self.assertTrue(erwartung in teil, f"fehlt: {erwartung}")


# --- U13be: Nachbesserung U13bc nach blinder Prüfung -------------------------------------------------------------------------------------------------------

ROT_AUSGABE = "FAIL: test_a (m.K.test_a)\nRan 3 tests in 1.0s\n\nFAILED (failures=1)\n"


class U13beNurGegenmessung(GegenAufbau):
    """U13be k1 (Festlegung 1): Eine Gegenmessung auf dem zweiten Messrechner zählt nur als Gegenmessung zur gezogenen Erstmessung, nie selbst als Ergebnis
    des Rechners, den niemand gezogen hat. S-748 bleibt so streng wie vor U13bc."""

    def gemessen(self):
        with kern.lesen() as db:
            voll = messlauf._voll_gemessen(db, "organisation", "a" * 40, "org-bootstrap")
            schon = messlauf._schon(db, "organisation", "a" * 40, "org-bootstrap")
            ziehen = messlauf.stichprobe_ziehen(db, ZWEITER)
            proben = db.execute("SELECT COUNT(*) FROM messlauf_stichproben WHERE rechner = ?", (ZWEITER["kennung"],)).fetchone()[0]
        return (voll or {}).get("id"), (schon or {}).get("id"), ziehen, proben

    def test_s1_negativ_abweichung_auf_mr2_liegt_nie_als_fernlauf_von_mr2_vor(self):
        """Szenario der Prüfung: ML-901 auf MR1 grün mit „Ran 3“ wird gezogen, MR2 liefert grün mit „Ran 4“. Am alten Stand stand die Gegenmessung als
        gruen mit Digest am Commit, ein nie gezogenes Ergebnis von MR2 (`_voll_gemessen`, `_schon`)."""
        gegen = self.gezogen()
        self.ausgabe = AUSGABE.replace("Ran 3", "Ran 4")
        self.ok(messlauf.ausfuehren(gegen))
        self.assertEqual(self.fernlaeufe[-1], (gegen, ZWEITER["kennung"]))
        zeile = self.lauf(gegen)
        self.assertEqual((zeile["zustand"], zeile["grund"], zeile["rechner"]), ("fehler", messlauf.NUR_GEGENMESSUNG, ZWEITER["kennung"]))
        self.assertEqual(json.loads(zeile["befund"])[messlauf.GEGEN_BEFUND], {"ergebnis": "gruen", "grund": ""}, "das Ergebnis nur für den Vergleich")
        self.assertIn(messlauf.NUR_GEGENMESSUNG, messlauf.OHNE_ERGEBNIS)
        self.assertEqual(self.gemessen(), (None, None, True, 0), "kein Ergebnis am Commit, MR2 bleibt zu ziehen")
        self.assertEqual(self.probe()["stand"], "abweichend")
        self.assertEqual((self.lauf("ML-901")["zustand"], self.lauf("ML-901")["grund"]), ("fehler", messlauf.STICHPROBE_ABWEICHEND))
        self.assertTrue(self.gesperrt(ERSTER))
        auswertung = self.letzter(messlauf.STICHPROBE)["daten"]
        self.assertEqual((auswertung["stand"], auswertung["gegen_rechner"], auswertung["gegen_ergebnis"]), ("abweichend", ZWEITER["kennung"], "gruen"))
        self.assertEqual(len(self.zeilen()), 2, "kein neuer Lauf: die Gegenmessung ist keine Anforderung ohne Ergebnis")

    def test_s1_gleich_zaehlt_nur_der_gezogene_lauf(self):
        """Am alten Stand war die jüngste volle Messung am Commit die Gegenmessung auf MR2 (gruen), nicht der gezogene Lauf."""
        gegen = self.gezogen()
        self.ok(messlauf.ausfuehren(gegen))
        self.assertEqual(self.probe()["stand"], "gleich")
        self.assertEqual((self.lauf("ML-901")["zustand"], self.lauf(gegen)["grund"]), ("gruen", messlauf.NUR_GEGENMESSUNG))
        self.assertEqual(self.gemessen(), ("ML-901", "ML-901", True, 0), "es zählt nur der gezogene Lauf; MR2 bleibt zu ziehen")
        self.assertFalse(self.gesperrt(ERSTER))
        self.assertFalse(self.gesperrt(ZWEITER["kennung"]))

    def test_s1_rot_gegen_rot_verglichen_aus_dem_befund(self):
        self.antwort, self.ausgabe = {"ergebnis": "rot", "grund": "exit 1"}, ROT_AUSGABE
        gegen = self.gezogen()
        self.ok(messlauf.ausfuehren(gegen))
        zeile = self.lauf(gegen)
        self.assertEqual((zeile["zustand"], zeile["grund"]), ("fehler", messlauf.NUR_GEGENMESSUNG))
        self.assertEqual(json.loads(zeile["befund"])[messlauf.GEGEN_BEFUND], {"ergebnis": "rot", "grund": "exit 1"})
        self.assertEqual(self.probe()["stand"], "gleich")
        self.assertEqual((self.lauf("ML-901")["zustand"], self.lauf("ML-901")["grund"]), ("rot", "exit 1"))

    def ziehung(self, **gegen):
        """Eine offene Ziehung ML-950 (MR1, grün) mit der beendeten Gegenmessung ML-951 nach `gegen`; liefert Stand und Abweichungen."""
        zeile = {"zustand": "fehler", "grund": messlauf.NUR_GEGENMESSUNG, "rechner": ZWEITER["kennung"],
                 "befund": json.dumps({messlauf.GEGEN_BEFUND: {"ergebnis": "gruen", "grund": ""}}), **gegen}
        with kern.transaktion() as db:
            db.execute("DELETE FROM messlaeufe")
            db.execute("DELETE FROM messlauf_stichproben")
            for kennung, zustand, grund, rechner, befund in (("ML-950", "fehler", messlauf.GEGENMESSUNG_OFFEN, ERSTER, ""),
                                                             ("ML-951", zeile["zustand"], zeile["grund"], zeile["rechner"], zeile["befund"])):
                db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, grund, angefordert_von, angefordert, rechner, "
                           "image_digest, ausgabe, befund) VALUES (?, 'organisation', 'S-1', 1, 'O1', ?, 'org-bootstrap', ?, ?, 'a1-ut', ?, ?, ?, ?, ?)",
                           (kennung, "b" * 40, zustand, grund, kern.jetzt_iso(), rechner, self.digest, AUSGABE, befund))
            db.execute("INSERT INTO messlauf_stichproben (messlauf, rechner, epoche, gezogen, ergebnis, grund, gegen, stand) "
                       "VALUES ('ML-950', ?, ?, 1, 'gruen', '', 'ML-951', 'offen')", (ERSTER, messlauf._epoche(db, EINTRAG)))
            messlauf.stichproben_abgleichen(db)
        return self.probe("ML-950")["stand"], self.letzter(messlauf.STICHPROBE)["daten"]["abweichungen"]

    def test_s1_gegenprobe_vergleich_ueber_den_befund_und_container_unveraendert(self):
        """Am alten Stand war jede Gegenmessung mit `fehler` ohne Vergleich (`ohne_gegenmessung`), auch die auf MR2 mit Ergebnis im Befund."""
        self.assertEqual(self.ziehung(), ("gleich", []))
        rot = json.dumps({messlauf.GEGEN_BEFUND: {"ergebnis": "rot", "grund": "exit 1"}})
        self.assertEqual(self.ziehung(befund=rot), ("abweichend", ["zustand"]), "verglichen wird das Ergebnis aus dem Befund")
        self.assertTrue(self.gesperrt(ERSTER), "die Abweichung sperrt wie bisher den Erstmessenden")
        # Gegenproben: ohne Ergebnis im Befund, im Container des Macs oder mit anderem Grund ist `fehler` nie ein Ergebnis
        for gegen in ({"befund": ""}, {"befund": json.dumps({messlauf.GEGEN_BEFUND: "gruen"})}, {"rechner": container_lauf.RECHNER},
                      {"grund": messlauf.GEGENMESSUNG_OHNE_RECHNER}, {"grund": "messrechner_weg"}):
            with self.subTest(gegen=gegen):
                self.assertEqual(self.ziehung(**gegen)[0], "ohne_gegenmessung")
        # Gegenprobe: der Container des Macs (macos) misst wie bisher mit Zustand gruen gegen
        self.assertEqual(self.ziehung(zustand="gruen", grund="", rechner=container_lauf.RECHNER, befund=""), ("gleich", []))

    def pruefe_s1_eintrag_116_nachtrag_und_modell(self):
        """k3: Eintrag 116 nennt die Schwäche („die Gegenmessung selbst zählt als gewöhnlicher Fernlauf ihres Rechners“) unter „Lockert: nein“; der Nachtrag
        U13be schließt sie. Am alten Stand fehlte der Nachtrag."""
        eintrag = EINTRAG_116.read_text(encoding="utf-8")
        self.assertTrue("Nachtrag U13be" in eintrag, "Nachtrag U13be fehlt in Eintrag 116")
        nachtrag = eintrag.split("Nachtrag U13be", 1)[1]
        for teil in ("Lockert: nein", messlauf.NUR_GEGENMESSUNG, messlauf.GEGENMESSUNG_WARTET, "S-748"):
            self.assertTrue(teil in nachtrag, f"{teil} fehlt im Nachtrag")
        rechner = (REPO / "model" / "abschnitte" / "messrechner.yaml").read_text(encoding="utf-8")
        for teil in ("U13be", messlauf.NUR_GEGENMESSUNG):
            self.assertTrue(teil in rechner, f"{teil} fehlt in messrechner.yaml")


class U13beWarten(GegenAufbau):
    """U13be k2 (Festlegung 2): Wartet ein schwererer Lauf oder sind alle Plätze belegt, bleibt die Gegenmessung angefordert und wird später versucht;
    endgültig `gegenmessung_ohne_rechner` nur ohne zweiten (ungesperrten) Messrechner."""

    def pruefen_wartet(self, gegen):
        antwort = self.ok(messlauf.ausfuehren(gegen))
        self.assertEqual((antwort["grund"], antwort["zustand"]), (messlauf.GEGENMESSUNG_WARTET, "angefordert"))
        zeile = self.lauf(gegen)
        self.assertEqual((zeile["zustand"], zeile["grund"], zeile["rechner"], zeile["begonnen"], zeile["image_digest"]),
                         ("angefordert", "", container_lauf.RECHNER, None, ""), "bleibt angefordert, nicht endgültig")
        self.assertEqual(self.fernlaeufe, [("ML-901", ERSTER)])
        self.assertEqual((self.container_gerufen, self.lokal_gerufen), ([], []), "kein Container, kein lokaler Lauf")
        self.assertEqual(self.probe()["stand"], "offen")
        self.assertEqual((self.lauf("ML-901")["zustand"], self.lauf("ML-901")["grund"]), ("fehler", messlauf.GEGENMESSUNG_OFFEN))
        kette = self.letzter(messlauf.STICHPROBE)["daten"]
        self.assertEqual((kette["id"], kette["gegen"], kette["stand"], kette["gegenmessung"]), ("ML-901", gegen, "offen", messlauf.GEGENMESSUNG_WARTET))

    def pruefen_spaeter(self, gegen):
        self.ok(messlauf.ausfuehren(gegen))
        self.assertEqual(self.fernlaeufe[-1], (gegen, ZWEITER["kennung"]), "später auf dem zweiten Messrechner")
        self.assertEqual(self.probe()["stand"], "gleich")
        self.assertEqual(self.lauf("ML-901")["zustand"], "gruen")

    def test_s2_schwererer_lauf_wartet_gegenmessung_bleibt_angefordert(self):
        """Szenario der Prüfung: Eine schwere Messung wartet in WARTEND. Am alten Stand endete die Gegenmessung sofort als `gegenmessung_ohne_rechner`."""
        gegen = self.gezogen()
        with mock.patch.dict(messlauf.WARTEND, {"ML-999": 10 ** 9}):
            self.pruefen_wartet(gegen)
            self.pruefen_wartet(gegen)  # auch ein zweiter Versuch gibt nicht auf
        self.pruefen_spaeter(gegen)

    def test_s2_alle_plaetze_belegt_nach_der_frist_bleibt_angefordert(self):
        """MR2 misst eine lange Suite (sein einziger Platz ist belegt), `warten_s` ist abgelaufen. Am alten Stand endgültig `gegenmessung_ohne_rechner`."""
        self.rechner = [EINTRAG, {**ZWEITER, "laeufe": 1, "warten_s": 0}]
        gegen = self.gezogen()
        with kern.transaktion() as db:
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert, begonnen, rechner) "
                       "VALUES ('ML-980', 'probe', 'S-1', 1, 'O1', ?, 'p', 'laeuft', 'takt', ?, ?, ?)",
                       ("f" * 40, kern.jetzt_iso(), kern.jetzt_iso(), ZWEITER["kennung"]))
        self.pruefen_wartet(gegen)
        with kern.transaktion() as db:
            db.execute("UPDATE messlaeufe SET zustand = 'gruen' WHERE id = 'ML-980'")
        self.pruefen_spaeter(gegen)

    def test_s2_negativ_ohne_zweiten_messrechner_endgueltig_auch_wenn_ein_schwererer_wartet(self):
        """Gegenprobe zu k2: Steht kein zweiter Messrechner im Modell (oder ist er gesperrt), wartet die Gegenmessung nicht, sie endet endgültig. Teil 1 ist
        am alten Stand rot (dort endet auch die Gegenmessung mit zweitem Rechner endgültig)."""
        gegen = self.gezogen()
        with mock.patch.dict(messlauf.WARTEND, {"ML-999": 10 ** 9}):
            self.pruefen_wartet(gegen)
            for rechner, sperre in (([EINTRAG], False), ([EINTRAG, ZWEITER], True)):
                with self.subTest(rechner=[e["kennung"] for e in rechner], sperre=sperre):
                    self.rechner = rechner
                    with kern.transaktion() as db:
                        db.execute("UPDATE messlaeufe SET zustand = 'angefordert', grund = '', rechner = ? WHERE id = ?", (container_lauf.RECHNER, gegen))
                        db.execute("UPDATE messlauf_stichproben SET stand = 'offen' WHERE messlauf = 'ML-901'")
                        db.execute("UPDATE messlaeufe SET zustand = 'fehler', grund = ? WHERE id = 'ML-901'", (messlauf.GEGENMESSUNG_OFFEN,))
                        if sperre:
                            db.execute("INSERT INTO messrechner_sperren (rechner, messlauf, gegen, gesperrt) VALUES (?, 'ML-1', 'ML-2', 'jetzt')",
                                       (ZWEITER["kennung"],))
                    self.ok(messlauf.ausfuehren(gegen))
                    zeile = self.lauf(gegen)
                    self.assertEqual((zeile["zustand"], zeile["grund"]), ("fehler", messlauf.GEGENMESSUNG_OHNE_RECHNER))
                    self.assertEqual(self.probe()["stand"], "ohne_gegenmessung")
                    self.assertEqual(self.lauf("ML-901")["grund"], messlauf.GEGENMESSUNG_OFFEN, "der gezogene Lauf zählt nie")
        self.assertEqual(self.fernlaeufe, [("ML-901", ERSTER)])


if __name__ == "__main__":
    unittest.main()
