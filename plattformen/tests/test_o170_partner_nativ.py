"""O170 (OPL-170, Auftrag des Architekten 16.12., Grundlage Gruenders Entscheidung vom 16.12.: MR1 und MR2 laufen wie Main unter WSL/Ubuntu, die Linux-Testinstanz
ist seit 13.12. abgebaut). Keine Lockerung, nur der Ort ändert sich: Unter linux und wsl bleibt ein grüner Container- oder Fernlauf an org-linux und
org-linux-voll am selben Commit gekoppelt (`messlauf.kopplung`); die Plattform fordert beide selbst an und misst sie nativ in der Firma (lokal über
`prueflauf.commit_pruefen`), nie im Container und nie über die Fernvergabe.

Aufbau wie `test_messpacht.FernAufbau`: `messlauf.ausfuehren` mit dem Testmodell samt Mess-Image und Mac-Rest; Rechner, Nachweis, Fernlauf (Pacht auf dem
Messrechner aus `test_fern_lauf`, mit image_digest) und die Nachricht sind nachgestellt. Die Betriebsart ist in jedem Test ausdrücklich gesetzt (Muster der
Tests in `test_u13bb_native_suiten.py`)."""
import ast
import io
import tempfile
import tokenize
import unittest
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER

import etappenlauf
import kern
import messlauf
import prueflauf
import test_fern_lauf as fern_test
import test_messpacht as messpacht

C = "a" * 40  # der Commit von ML-901 in `FernAufbau`
SUITE = "org-bootstrap"  # die Prüfung von ML-901
LINUX = ("org-linux", "org-linux-voll")
UNBEKANNT = kern.Verweigert("betriebsart_unbekannt", plattform="win32")
GRUEN = {"ergebnis": "gruen", "grund": "", "ausgabe": "Ran 1 test in 0.001s\n\nOK\n", "dauer_ms": 1}
ROT = {"ergebnis": "rot", "grund": "exit 1", "ausgabe": "", "dauer_ms": 1}
ECHT_MELDEN = messlauf._melden  # `FernAufbau` ersetzt es


def betriebsart(art):
    if isinstance(art, BaseException):
        return mock.patch.object(kern, "betriebsart", side_effect=art)
    return mock.patch.object(kern, "betriebsart", return_value=art)


def texte(pfad):
    """Die Zeichenketten einer Quelldatei ohne Docstrings: der ausgelieferte Text (Hilfen, Meldungen, Gründe)."""
    baum = ast.parse(pfad.read_text(encoding="utf-8"))
    docstrings = set()
    for knoten in ast.walk(baum):
        if isinstance(knoten, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and knoten.body:
            erster = knoten.body[0]
            if isinstance(erster, ast.Expr) and isinstance(erster.value, ast.Constant) and isinstance(erster.value.value, str):
                docstrings.add(id(erster.value))
    return [k.value for k in ast.walk(baum) if isinstance(k, ast.Constant) and isinstance(k.value, str) and id(k) not in docstrings]


# O170r (k5, low 3): Kommentare und Docstrings, die eine dieser Marken tragen, beschreiben den alten oder stillgelegten Weg und sind ausgenommen; ebenso
# alles unter plattformen/linux_pruefort/ (stillgelegt, `glob("*.py")` liest nur die Module direkt unter plattformen/). Sonst keine Ausnahme.
TESTINSTANZ_AUSNAHMEN = ("bis O170", "stillgelegt")


def testinstanz_stellen(pfad):
    """O170r (k5): [(Zeile, Text)] jeder Stelle in `pfad`, die „Testinstanz“ nennt: jede Zeichenkette (Hilfe, Meldung, Grund), jeder Kommentar und jeder
    Docstring, außer Kommentaren und Docstrings mit einer Marke aus TESTINSTANZ_AUSNAHMEN."""
    quelle = pfad.read_text(encoding="utf-8")
    baum = ast.parse(quelle)
    docstrings = set()
    for knoten in ast.walk(baum):
        if isinstance(knoten, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and knoten.body:
            erster = knoten.body[0]
            if isinstance(erster, ast.Expr) and isinstance(erster.value, ast.Constant) and isinstance(erster.value.value, str):
                docstrings.add(id(erster.value))
    stellen = []
    bloecke = []
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.Constant) and isinstance(knoten.value, str) and "Testinstanz" in knoten.value:
            if id(knoten) in docstrings and any(marke in knoten.value for marke in TESTINSTANZ_AUSNAHMEN):
                continue
            stellen.append((knoten.lineno, knoten.value[:120]))
    for token in tokenize.generate_tokens(io.StringIO(quelle).readline):
        if token.type == tokenize.COMMENT:
            zeile = token.start[0]
            if bloecke and bloecke[-1][-1][0] == zeile - 1:
                bloecke[-1].append((zeile, token.string))
            else:
                bloecke.append([(zeile, token.string)])
    for block in bloecke:  # ein Kommentar: aufeinanderfolgende Kommentarzeilen
        text = " ".join(t for _, t in block)
        if "Testinstanz" in text and not any(marke in text for marke in TESTINSTANZ_AUSNAHMEN):
            stellen += [(zeile, t[:120]) for zeile, t in block if "Testinstanz" in t]
    return sorted(stellen)


testinstanz_stellen.__test__ = False  # Helfer: pytest sammelt sonst jede Funktion, deren Name mit „test“ beginnt


class O170Test(messpacht.FernAufbau):
    """ML-901 (org-bootstrap, Commit C, Story S-1, angefordert von a1-ut) läuft unter der Pacht auf dem Messrechner; die Betriebsart setzt `ART`."""

    ART = "wsl"

    def setUp(self):
        super().setUp()
        p = betriebsart(self.ART)
        p.start()
        self.addCleanup(p.stop)
        self.verifiziert()  # frühere Ziehung: der Fernlauf wird nicht gezogen und zählt sofort

    def partner(self):
        return [z for z in self.zeilen() if z["pruefung"] in LINUX]

    def fernlauf(self, kennung="ML-901"):
        daten = self.ok(messlauf.ausfuehren(kennung))
        lauf = next(z for z in self.zeilen() if z["id"] == kennung)
        self.assertEqual((lauf["zustand"], lauf["rechner"], lauf["image_digest"]), ("gruen", fern_test.KENNUNG, self.digest), "grüner Fernlauf mit Digest")
        return daten

    def lokal(self, kennung, antwort):
        """Führt `kennung` aus; `commit_pruefen` liefert `antwort`, Container und Fernlauf dürfen nicht laufen."""
        vorher = len(self.fernlaeufe)
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=antwort) as mac, \
                mock.patch.object(messlauf, "container_messen", side_effect=AssertionError("O170: nie im Container")) as container, \
                mock.patch.object(messlauf, "pacht_mit_warten", wraps=messlauf.pacht_mit_warten) as pacht:
            daten = self.ok(messlauf.ausfuehren(kennung))
        container.assert_not_called()
        pacht.assert_not_called()
        self.assertEqual(len(self.fernlaeufe), vorher, "O170: nie über die Fernvergabe")
        return mac, daten

    def stand(self):
        """(vollmessung_stand des Plans, `gekoppelt` für das volle Ergebnis von ML-901)."""
        with kern.lesen() as db:
            voll = messlauf.vollmessung_stand(db, [("organisation", C, SUITE, [])])
            return voll, messlauf.gekoppelt(db, "organisation", C, messlauf._voll_gemessen(db, "organisation", C, SUITE))

    def fehlt(self, *pruefungen):
        return [("organisation", C, p, []) for p in pruefungen]

    def volles_ergebnis(self, pruefung, zustand, story="S-2"):
        """Ein volles Ergebnis von `pruefung` am Commit C, gemessen für eine andere Story."""
        with kern.transaktion() as db:
            kennung = kern.neue_id(db, "ML")
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, grund, angefordert_von, angefordert, beendet, "
                       "auswahl, rechner) VALUES (?, 'organisation', ?, 1, 'O1', ?, ?, ?, ?, 'a1-ut', ?, ?, '', 'firmen-mac')",
                       (kennung, story, C, pruefung, zustand, "" if zustand == "gruen" else "exit 1", kern.jetzt_iso(), kern.jetzt_iso()))
        return kennung


class WslPartnerAnfordern(O170Test):
    """k1, k3, k6 a) und d)."""

    def test_s170_k3_a_gruener_fernlauf_ausstehend_und_je_partner_ein_lauf(self):
        """Am alten Stand rot: Unter wsl forderte die Plattform die Partner nicht an (`_mac_rest_sichern` nur bei der Kopplung an den Mac-Rest)."""
        self.assertEqual(messlauf.kopplung(), LINUX, "k1: unter wsl bleibt die Kopplung an beide Partner")
        daten = self.fernlauf()
        voll, gekoppelt = self.stand()
        self.assertEqual((voll["fehlt"], voll["gruen"], gekoppelt), (self.fehlt(*LINUX), [], None), "ausstehend")
        partner = self.partner()
        self.assertEqual([(z["pruefung"], z["commit_hash"], z["story"], z["angefordert_von"], z["zustand"], z["auswahl"], z["vergleich"]) for z in partner],
                         [(p, C, "S-1", "a1-ut", "angefordert", "", "") for p in LINUX], "je Partner genau ein Lauf, dieselbe Story, derselbe Anfordernde")
        self.assertEqual(daten["partner"], {z["pruefung"]: z["id"] for z in partner})
        self.assertNotIn("mac_rest", daten)
        self.assertEqual([z for z in self.zeilen() if z["pruefung"] == messlauf.MAC_REST], [], "kein Mac-Rest")

    def test_s170_k3_a_zweiter_gruener_lauf_legt_keine_weiteren_an(self):
        """Am alten Stand rot: Es gab keinen ersten Partner-Lauf, also auch nicht genau einen je Partner."""
        self.fernlauf()
        with kern.transaktion() as db:
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert, rechner) "
                       "VALUES ('ML-902', 'organisation', 'S-1', 1, 'O1', ?, ?, 'angefordert', 'a1-ut', ?, 'firmen-mac')", (C, SUITE, kern.jetzt_iso()))
        daten = self.fernlauf("ML-902")
        self.assertNotIn("partner", daten)
        self.assertEqual(sorted(z["pruefung"] for z in self.partner()), sorted(LINUX), "weiter je Partner genau ein Lauf")
        zeile = next(z for z in self.zeilen() if z["id"] == "ML-901")
        with kern.transaktion() as db:
            self.assertEqual(messlauf._partner_sichern(db, zeile), {})

    def test_s170_k3_d_ein_partner_schon_gruen_nur_der_andere(self):
        """Am alten Stand rot: Der fehlende org-linux-voll wurde nicht angefordert."""
        self.volles_ergebnis("org-linux", "gruen")
        daten = self.fernlauf()
        neu = [z for z in self.partner() if z["story"] == "S-1"]
        self.assertEqual([z["pruefung"] for z in neu], ["org-linux-voll"])
        self.assertEqual(list(daten["partner"]), ["org-linux-voll"])
        voll, _ = self.stand()
        self.assertEqual(voll["fehlt"], self.fehlt("org-linux-voll"))

    def test_s170_k3_d_negativ_schon_rot_gemessener_partner_wird_nicht_neu_angefordert(self):
        """Am alten Stand rot: Der andere Partner wurde nicht angefordert. Ein am Commit rot gemessener Partner macht die Messung rot und wird nicht noch einmal
        angefordert."""
        rot = self.volles_ergebnis("org-linux-voll", "rot")
        self.fernlauf()
        self.assertEqual([z["pruefung"] for z in self.partner() if z["story"] == "S-1"], ["org-linux"])
        voll, gekoppelt = self.stand()
        self.assertEqual((gekoppelt["id"], gekoppelt["zustand"], gekoppelt["grund"]), (rot, "rot", "org_linux_voll_rot"))

    def test_s170_k3_negativ_infrastruktur_ist_kein_ergebnis_und_wird_neu_angefordert(self):
        """Am alten Stand rot (keine Anforderung). Ein Partner, der nur ohne Ergebnis endete (Bestand `nur_auf_der_testinstanz`), ist nicht voll gemessen."""
        with kern.transaktion() as db:
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, grund, angefordert_von, angefordert, beendet, "
                       "auswahl, rechner) VALUES ('ML-950', 'organisation', 'S-1', 1, 'O1', ?, 'org-linux', 'fehler', ?, 'a1-ut', ?, ?, '', 'firmen-mac')",
                       (C, messlauf.LINUX_NICHT_HIER, kern.jetzt_iso(), kern.jetzt_iso()))
        daten = self.fernlauf()
        self.assertEqual(list(daten["partner"]), list(LINUX))

    def test_s170_k3_begrenzung_der_lokalen_laeufe_bleibt(self):
        """Am alten Stand rot (keine Partner). Die Partner laufen über dieselben Slots wie jeder Messlauf (`messlauf_slots`), ohne Ausnahme."""
        self.fernlauf()
        kern.konfiguration_setzen(messlauf_slots=1)
        eins, zwei = self.partner()
        with kern.transaktion() as db:
            db.execute("UPDATE messlaeufe SET zustand = 'laeuft' WHERE id = ?", (eins["id"],))
        with kern.lesen() as db:
            frei = messlauf.freie_slots(db)
            self.assertEqual((frei, messlauf.naechste(db, frei)), (0, []), "ein Slot belegt: der zweite Partner wartet")
        with kern.transaktion() as db:
            db.execute("UPDATE messlaeufe SET zustand = 'gruen' WHERE id = ?", (eins["id"],))
        with kern.lesen() as db:
            self.assertEqual([z["id"] for z in messlauf.naechste(db, messlauf.freie_slots(db))], [zwei["id"]])


class WslPartnerMessen(O170Test):
    """k2, k6 b), c) und e)."""

    def beide(self, org_linux, org_linux_voll):
        self.fernlauf()
        je = {z["pruefung"]: z["id"] for z in self.partner()}
        for pruefung, antwort in (("org-linux", org_linux), ("org-linux-voll", org_linux_voll)):
            mac, _ = self.lokal(je[pruefung], antwort)
            self.assertEqual(mac.call_args.args[:3], (pruefung, "organisation", C))
        return je

    def test_s170_k6_b_beide_partner_gruen_der_fernlauf_zaehlt(self):
        """Am alten Stand rot: Es gab keine Läufe der Partner, die die Plattform hätte messen können."""
        self.beide(GRUEN, GRUEN)
        voll, gekoppelt = self.stand()
        self.assertEqual((voll["fehlt"], voll["rot"], voll["gruen"]), ([], [], ["ML-901"]))
        self.assertEqual((gekoppelt["id"], gekoppelt["zustand"]), ("ML-901", "gruen"), "gekoppelt liefert den Fernlauf")

    def test_s170_k6_c_negativ_org_linux_rot(self):
        je = self.beide(ROT, GRUEN)
        _, gekoppelt = self.stand()
        self.assertEqual((gekoppelt["id"], gekoppelt["zustand"], gekoppelt["grund"]), (je["org-linux"], "rot", "org_linux_rot"))

    def test_s170_k6_c_negativ_org_linux_voll_rot(self):
        je = self.beide(GRUEN, ROT)
        voll, gekoppelt = self.stand()
        self.assertEqual((gekoppelt["id"], gekoppelt["zustand"], gekoppelt["grund"]), (je["org-linux-voll"], "rot", "org_linux_voll_rot"))
        self.assertEqual([r["ursache"] for r in voll["rot"]], ["org_linux_voll_rot"])

    def test_s170_k2_e_partner_lokal_nie_container_nie_fernvergabe(self):
        """Am alten Stand rot: Der Lauf endete ohne `commit_pruefen` als `fehler`/`nur_auf_der_testinstanz`. Container-Schalter und Fernvergabe sind an."""
        kern.konfiguration_setzen(messlauf_container=True)
        self.assertTrue(messlauf.fernvergabe_aktiv())
        for pruefung in LINUX:
            with self.subTest(pruefung=pruefung):
                with kern.transaktion() as db:
                    kennung = messlauf._anlegen(db, {"id": "S-1", "runde": 1, "team": "O1"}, "a1-ut", "organisation", C, pruefung, [], messplan=True)["id"]
                mac, daten = self.lokal(kennung, GRUEN)
                mac.assert_called_once()
                self.assertEqual(mac.call_args.args[:3], (pruefung, "organisation", C))
                zeile = next(z for z in self.zeilen() if z["id"] == kennung)
                self.assertEqual((zeile["zustand"], zeile["grund"], zeile["rechner"], zeile["image_digest"]), ("gruen", "", "firmen-mac", ""))
                self.assertNotEqual(daten["grund"], messlauf.LINUX_NICHT_HIER)

    def test_s170_k2_partner_ohne_ort_falsch_und_ohne_aufrufer(self):
        """Am alten Stand rot: `partner_ohne_ort` war unter linux und wsl wahr, `ausfuehren`, `_nachmessen` und der Etappenlauf riefen sie auf."""
        for art in ("linux", "wsl"):
            with self.subTest(art=art), betriebsart(art):
                self.assertEqual([messlauf.partner_ohne_ort(p) for p in LINUX], [False, False])
        for datei in sorted(PLATTFORMEN_ORDNER.glob("*.py")):
            with self.subTest(datei=datei.name):
                aufrufe = [k for k in ast.walk(ast.parse(datei.read_text(encoding="utf-8"))) if isinstance(k, ast.Call)
                           and getattr(k.func, "attr", getattr(k.func, "id", "")) in ("partner_ohne_ort", "_wartet_auf_partner")]
                self.assertEqual(aufrufe, [], "kein Aufrufer mehr")
        self.assertFalse(hasattr(etappenlauf, "_wartet_auf_partner"))

    def test_s170_k2_nachmessen_fordert_die_partner_an(self):
        """Am alten Stand rot: `_nachmessen` ließ die Partner unter wsl aus."""
        fehlt = [("organisation", C, SUITE), *(("organisation", C, p) for p in LINUX)]
        with kern.transaktion() as db:
            neu = messlauf._nachmessen(db, kern.modell(), {"id": "S-1", "runde": 1, "team": "O1"}, fehlt)
        self.assertEqual([z["pruefung"] for z in neu], [SUITE, *LINUX])


class MacosUnveraendert(O170Test):
    """k1, k6 f): unter macos an den Mac-Rest gekoppelt, keine Partner unter Linux angefordert."""

    ART = "macos"

    def test_s170_k6_f_macos_mac_rest_und_keine_org_linux(self):
        """Gegenprobe. Am alten Stand rot nur über `_partner_sichern` (neu in O170), das Verhalten ist unverändert."""
        self.assertEqual(messlauf.kopplung(), (messlauf.MAC_REST,))
        daten = self.fernlauf()
        [rest] = [z for z in self.zeilen() if z["pruefung"] == messlauf.MAC_REST]
        self.assertEqual((rest["commit_hash"], rest["story"], rest["zustand"]), (C, "S-1", "angefordert"))
        self.assertEqual(daten["mac_rest"], rest["id"])
        self.assertNotIn("partner", daten)
        self.assertEqual(self.partner(), [], "keine Partner unter Linux")
        voll, _ = self.stand()
        self.assertEqual(voll["fehlt"], self.fehlt(messlauf.MAC_REST))
        zeile = next(z for z in self.zeilen() if z["id"] == "ML-901")
        with kern.transaktion() as db:
            self.assertEqual(messlauf._partner_sichern(db, zeile), {}, "schon offen")


class UnbekanntFailClosed(O170Test):
    """k1, k6 g): Unbekannte Betriebsart koppelt an den Mac-Rest (fail-closed)."""

    ART = UNBEKANNT

    def test_s170_k6_g_unbekannte_betriebsart_mac_rest(self):
        """Gegenprobe. Am alten Stand rot nur über `_partner_sichern` (neu in O170)."""
        self.assertEqual(messlauf.kopplung(), (messlauf.MAC_REST,))
        with betriebsart(RuntimeError("anders")), self.assertRaises(RuntimeError):
            messlauf.kopplung()
        zeile = next(z for z in self.zeilen() if z["id"] == "ML-901")
        with kern.transaktion() as db:
            neu = messlauf._partner_sichern(db, {**zeile, "zustand": "gruen"})
        self.assertEqual(list(neu), [messlauf.MAC_REST])
        self.assertEqual(self.partner(), [])


class Texte(O170Test):
    """k5, k6 h): Hilfe und Meldung nennen statt der Testinstanz „die Plattform misst beide nativ in der Firma“."""

    NEU = "die Plattform misst beide nativ in der Firma"
    maxDiff = None

    def test_s170_k5_h_hilfe_zum_messlauf(self):
        """Am alten Stand rot: „beide laufen nur auf der Testinstanz“. O170r (k5, low 3): Nirgends im ausgelieferten Text eines Moduls unter plattformen/*.py
        steht die Testinstanz als Ort der Partner (`testinstanz_stellen`, Ausnahmen in TESTINSTANZ_AUSNAHMEN)."""
        text = "".join(texte(PLATTFORMEN_ORDNER / "messlauf.py"))
        self.assertIn("Unter linux und wsl (U13bb) zählt er stattdessen erst mit grünem org-linux und org-linux-voll am selben Commit; " + self.NEU + ".", text)
        for datei in ("messlauf.py", "etappenlauf.py"):
            with self.subTest(datei=datei):
                self.assertEqual([t for t in texte(PLATTFORMEN_ORDNER / datei) if "Testinstanz" in t], [])
        dateien = sorted(PLATTFORMEN_ORDNER.glob("*.py"))
        self.assertIn(PLATTFORMEN_ORDNER / "messlauf.py", dateien)
        self.assertFalse(any(d.parent.name == "linux_pruefort" for d in dateien), "plattformen/linux_pruefort/ ist ausgenommen (stillgelegt)")
        for datei in dateien:
            with self.subTest(datei=datei.name):
                self.assertEqual(testinstanz_stellen(datei), [])

    def test_s170r_k5_negativ_testinstanz_im_text_wird_gefunden(self):
        """Gegenprobe zu k5: Eine Meldung, ein Kommentar oder ein Docstring, der die Testinstanz als Ort nennt, wird gefunden; ein Kommentar oder Docstring
        mit „bis O170“ oder „stillgelegt“ nicht."""
        with tempfile.TemporaryDirectory() as ordner:
            pfad = Path(ordner) / "probe.py"
            pfad.write_text('"""Modul."""\n'
                            'MELDUNG = "org-linux läuft nur auf der Testinstanz"\n'
                            '# die Partner laufen auf der Testinstanz\n'
                            'X = 1\n'
                            '# bis O170: die Partner liefen auf der Testinstanz\n'
                            'def f():\n'
                            '    """Die Partner misst die Testinstanz."""\n'
                            'def g():\n'
                            '    """Der Weg zur Testinstanz ist stillgelegt."""\n'
                            '# Der alte Weg zur Testinstanz,\n'
                            '# seit O170 stillgelegt.\n'
                            'GRUND = "Testinstanz stillgelegt"\n', encoding="utf-8")
            self.assertEqual([zeile for zeile, _ in testinstanz_stellen(pfad)], [2, 3, 7, 12], "ausgelieferter Text hat keine Ausnahme, nur Kommentar und Docstring")

    def test_s170_k5_h_meldung_zum_ausstehenden_lauf(self):
        """Am alten Stand rot: „(„org-linux voll grün“, nur auf der Testinstanz)“."""
        self.fernlauf()
        gesendet = []
        with mock.patch.object(messlauf.bus, "meldung_code", return_value="info.meldung"), \
                mock.patch.object(messlauf.bus, "systemnachricht", side_effect=lambda db, von, an, code, story, text, decke: gesendet.append(text)), \
                kern.transaktion() as db:
            ECHT_MELDEN(db, dict(db.execute("SELECT * FROM messlaeufe WHERE id = 'ML-901'").fetchone()), "gruen", "", {})
        [text] = gesendet
        self.assertIn(f"(„org-linux voll grün“, {self.NEU}).", text)
        self.assertNotIn("Testinstanz", text)


class Stillgelegt(unittest.TestCase):
    """k4: `linux_pruefort` ist keine Pflicht mehr; Eintrag und Weg sind als stillgelegt gekennzeichnet, die Kommentare der Partner nennen den neuen Ort."""

    def test_s170_k4_linux_pruefort_und_weg_stillgelegt(self):
        """Am alten Stand rot: kein Vermerk O170 an `linux_pruefort` und am Weg `linux_pruefen`/`linux_nachweis`."""
        modell = (PLATTFORMEN_ORDNER.parent / "model" / "platforms.yaml").read_text(encoding="utf-8").splitlines()
        stelle = modell.index("linux_pruefort:")
        davor = "\n".join(modell[stelle - 4:stelle])
        self.assertIn("O170", davor)
        self.assertIn("stillgelegt", davor)
        for kennung in LINUX:
            with self.subTest(kennung=kennung):
                zeile = modell.index(f"  - id: {kennung}")
                kommentar = "\n".join(z for z in modell[zeile - 8:zeile] if z.lstrip().startswith("#"))
                self.assertIn("O170", kommentar)
                self.assertIn("nativ", kommentar)
        fern = (PLATTFORMEN_ORDNER / "fern_lauf.py").read_text(encoding="utf-8")
        self.assertIn("# O170 (OPL-170", fern)
        self.assertIn("stillgelegt", fern[fern.index("# O170 (OPL-170"):fern.index("LINUX_AUFRUFER = ")])
        # kein Lauf hängt an der Testinstanz: kein Modul außer `fern_lauf` ruft den Weg auf (die Partner laufen ohne ihn, siehe `WslPartnerMessen`)
        import fern_lauf
        self.assertEqual(fern_lauf.LINUX_AUFRUFER, ())
        for datei in sorted(PLATTFORMEN_ORDNER.glob("*.py")):
            if datei.name != "fern_lauf.py":
                with self.subTest(datei=datei.name):
                    aufrufe = [k for k in ast.walk(ast.parse(datei.read_text(encoding="utf-8"))) if isinstance(k, ast.Call)
                               and getattr(k.func, "attr", getattr(k.func, "id", "")) in ("linux_pruefen", "linux_nachweis")]
                    self.assertEqual(aufrufe, [])


class Doku(unittest.TestCase):
    """k8: CHANGELOG (Eintrag ganz oben), OFFEN.md (OPL-170 erledigt, Rest `linux_pruefort` stillgelegt), SCHNITTSTELLEN.md (kopplung, Partner-Anforderung,
    entfallener Grund). O170r: Der Eintrag O170 steht nicht mehr ganz oben, sondern direkt unter dem von O170r (Muster U17o)."""

    SATZ = "keine Lockerung, nur der Ort ändert sich"

    def lesen(self, name):
        return (PLATTFORMEN_ORDNER / name).read_text(encoding="utf-8")

    def abschnitt(self, text, kopf):
        anfang = text.index(kopf)
        ende = text.find("\n## ", anfang + 1)
        return text[anfang:ende if ende >= 0 else len(text)]

    def test_s170_k8_schnittstellen(self):
        """CHANGELOG und OFFEN prüft internes Dokument."""
        schnitt = self.abschnitt(self.lesen("SCHNITTSTELLEN.md"), "## O170 ")
        for teil in (self.SATZ, "kopplung()", "_partner_sichern", "nur_auf_der_testinstanz", "entfällt"):
            self.assertIn(teil, schnitt)


# --- O170r: Nachbesserung nach blinder Prüfung (BEFUNDE-O170.json) ---------------------------------------------------------------------------------------

EINTRAG = {"id": "S-1", "runde": 1, "team": "O1"}  # die Story von ML-901


class O170rBefunde(O170Test):
    """k1, k2, k4: `_partner_sichern` und `_nachmessen` (und damit `nach_einarbeiten`) teilen die Prüfstelle `messlauf._partner_da`. Für einen Partner aus
    `kopplung()` entsteht kein Lauf, wenn am Commit ein offener voller Lauf der Story oder ein volles Ergebnis (grün oder rot) besteht; eine offene
    Teilmessung und ein Lauf mit `fehler` ohne Ergebnis zählen nicht. Die Betriebsart ist wsl, in k4 c) ausdrücklich macos."""

    def modell(self):
        """Das Testmodell mit der Pflicht-Suite von ML-901 (Muster des Schutztests in `test_u13bb_native_suiten.py`)."""
        m = kern.modell()
        m["platforms"]["produkt_pruefungen"] = [{"produkt": "organisation", "pruefungen": [], "vor_zustimmung": [SUITE], "quelle": "Test"}]
        return m

    def einarbeiten(self):
        """Ein Durchgang `nach_einarbeiten` am Commit C; die Prüfungen der neu angeforderten Läufe."""
        with kern.transaktion() as db:
            return [z["pruefung"] for z in messlauf.nach_einarbeiten(db, self.modell(), EINTRAG, [{"produkt": "organisation", "nach": C}])]

    def volle(self, *pruefungen):
        """{Prüfung: Zahl der vollen Läufe (ohne Auswahl) am Commit C}."""
        return {p: sum(1 for z in self.zeilen() if z["pruefung"] == p and z["commit_hash"] == C and z["auswahl"] == "") for p in pruefungen}

    def test_s170r_k4_a_nach_partner_sichern_legt_nach_einarbeiten_keine_weiteren_an(self):
        """k1, k4 a). Am alten Stand rot: `nach_einarbeiten` legte je Aufruf neue Läufe org-linux und org-linux-voll am selben Commit an (ML-4, ML-5, …)."""
        daten = self.fernlauf()
        self.assertEqual(sorted(daten["partner"]), sorted(LINUX), "`_partner_sichern` hat die Partner zum grünen Fernlauf angelegt")
        for _ in range(prueflauf.ROT_MAX + 2):
            self.assertEqual(self.einarbeiten(), [], "keine weiteren Partnerläufe")
        self.assertEqual(self.volle(*LINUX), {p: 1 for p in LINUX}, "je Partner genau ein Lauf")
        voll, gekoppelt = self.stand()
        self.assertEqual((voll["fehlt"], voll["gruen"], gekoppelt), (self.fehlt(*LINUX), [], None), "ohne Ergebnis der Partner zählt nichts (nichts gelockert)")
        zeile = next(z for z in self.zeilen() if z["id"] == "ML-901")
        with kern.transaktion() as db:
            self.assertEqual(messlauf._partner_sichern(db, zeile), {})

    def test_s170r_k2_b_offene_teilmessung_unterdrueckt_den_vollen_partner_nicht(self):
        """k2, k4 b). Am alten Stand rot: Die Abfrage auf offene Läufe der Partner verlangte keine leere Auswahl, die offene Teilmessung von org-linux
        unterdrückte den vollen Lauf."""
        with kern.transaktion() as db:
            teil = messlauf._anlegen(db, EINTRAG, "a1-ut", "organisation", C, "org-linux", ["plattformen/tests/test_x.py"], messplan=True)["id"]
        with kern.lesen() as db:
            self.assertFalse(messlauf._partner_da(db, "S-1", "organisation", C, "org-linux"), "eine offene Teilmessung ist kein voller Lauf")
        daten = self.fernlauf()
        self.assertEqual(sorted(daten["partner"]), sorted(LINUX))
        voll = next(z for z in self.zeilen() if z["id"] == daten["partner"]["org-linux"])
        self.assertEqual((voll["pruefung"], voll["auswahl"], voll["zustand"], voll["story"]), ("org-linux", "", "angefordert", "S-1"), "der volle Lauf")
        self.assertEqual(next(z for z in self.zeilen() if z["id"] == teil)["zustand"], "angefordert", "die Teilmessung bleibt, wie sie ist")
        self.assertEqual(self.einarbeiten(), [], "danach auch über `nach_einarbeiten` nicht doppelt")

    def test_s170r_k4_c_macos_zweimal_nach_einarbeiten_genau_ein_mac_rest(self):
        """k1, k4 c): dieselbe Prüfstelle für den Mac-Rest. Am alten Stand rot: Unter macos legte `nach_einarbeiten` zum offenen Mac-Rest je Aufruf
        einen weiteren an (laut Prüfung schon vor O170)."""
        with betriebsart("macos"):
            self.assertEqual(messlauf.kopplung(), (messlauf.MAC_REST,))
            daten = self.fernlauf()
            self.assertIn("mac_rest", daten)
            for _ in range(2):
                self.assertEqual(self.einarbeiten(), [], "kein weiterer Mac-Rest")
        self.assertEqual(self.volle(messlauf.MAC_REST), {messlauf.MAC_REST: 1}, "genau ein Lauf Mac-Rest")
        self.assertEqual(self.partner(), [], "keine Partner unter Linux")

    def test_s170r_k1_d_negativ_rot_gemessener_partner_keine_schleife(self):
        """k1, k4 d). Am alten Stand rot: `_nachmessen` legte für den am Commit rot voll gemessenen org-linux-voll (und den offenen org-linux) je Aufruf
        neue Läufe an. Nach einem roten vollen Ergebnis entsteht kein neuer Lauf von selbst (ein Neulauf bleibt `fortsetzen` vorbehalten)."""
        rot = self.volles_ergebnis("org-linux-voll", "rot")
        daten = self.fernlauf()
        self.assertEqual(list(daten["partner"]), ["org-linux"])
        for _ in range(prueflauf.ROT_MAX + 2):
            self.assertEqual(self.einarbeiten(), [])
            with kern.transaktion() as db:
                neu = messlauf._nachmessen(db, self.modell(), EINTRAG, [("organisation", C, p) for p in LINUX])
            self.assertEqual([z["pruefung"] for z in neu], [], "kein neuer Lauf org-linux-voll, keiner neben dem offenen org-linux")
        self.assertEqual([z["id"] for z in self.zeilen() if z["pruefung"] == "org-linux-voll"], [rot])
        self.assertEqual(self.volle(*LINUX), {"org-linux": 1, "org-linux-voll": 1})
        _, gekoppelt = self.stand()
        self.assertEqual((gekoppelt["id"], gekoppelt["zustand"], gekoppelt["grund"]), (rot, "rot", "org_linux_voll_rot"), "die Messung bleibt rot")

    def test_s170r_k1_negativ_fehler_ohne_ergebnis_zaehlt_nicht(self):
        """k1: Ein Partnerlauf, der mit `fehler` ohne Ergebnis endete (Bestand `nur_auf_der_testinstanz`), zählt für die Prüfstelle nicht; der Partner wird
        genau einmal neu angefordert. Am alten Stand rot: `nach_einarbeiten` forderte auch den offenen org-linux noch einmal an."""
        daten = self.fernlauf()
        with kern.transaktion() as db:
            db.execute("UPDATE messlaeufe SET zustand = 'fehler', grund = ?, beendet = ? WHERE id = ?",
                       (messlauf.LINUX_NICHT_HIER, kern.jetzt_iso(), daten["partner"]["org-linux-voll"]))
        self.assertEqual(self.einarbeiten(), ["org-linux-voll"])
        self.assertEqual(self.einarbeiten(), [], "danach offen: kein weiterer")
        self.assertEqual(self.volle(*LINUX), {"org-linux": 1, "org-linux-voll": 2})


class O170rDoku(unittest.TestCase):
    """k6: CHANGELOG (Eintrag ganz oben), OFFEN.md (O170r), SCHNITTSTELLEN.md (gemeinsame Prüfstelle) mit dem Satz zur Verhaltensänderung unter macos."""

    MACOS = ("Verhaltensänderung unter macos: Auch der Mac-Rest wird am selben Commit nicht mehr doppelt angefordert (gemeinsame Prüfstelle mit den "
             "Linux-Partnern).")
    lesen = Doku.lesen
    abschnitt = Doku.abschnitt

    def test_s170r_k6_schnittstellen(self):
        """CHANGELOG und OFFEN prüft internes Dokument."""
        schnitt = self.abschnitt(self.lesen("SCHNITTSTELLEN.md"), "## O170r ")
        for teil in (self.MACOS, "_partner_da", "_partner_sichern", "_nachmessen", "auswahl"):
            self.assertIn(teil, schnitt)


# --- S-1333 (F-322): beide Partner sofort anfordern und am Messtor immer verlangen -----------------------------------------------------------------------

ZWEITER = {**messpacht.EINTRAG, "kennung": "WEGWERF-2", "adresse": "mess@rechner2", "host_schluessel": "ssh-ed25519 " + "eg" * 16}
D = "d" * 40  # ein Merge-Commit ohne Messung


class S1333Einarbeiten(O170Test):
    """(a), (c): Am Merge-Commit fordert die Plattform beide Partner sofort an, und das Messtor verlangt sie, auch wenn die Suite auf Main gemessen ist."""

    modell = O170rBefunde.modell

    def einarbeiten(self, commit=D, produkt="organisation"):
        with kern.transaktion() as db:
            return [z["pruefung"] for z in messlauf.nach_einarbeiten(db, self.modell(), EINTRAG, [{"produkt": produkt, "nach": commit}])]

    def eingearbeitet(self):
        """S-1: berichteter Stand C aus einer Einarbeitung, die Suite dort ohne Image (lokal auf Main) grün."""
        with kern.transaktion() as db:
            db.execute("DELETE FROM messlaeufe")
            db.execute("INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) VALUES ('S-1', 1, 'organisation', ?, 'R-1', ?)",
                       (C, kern.jetzt_iso()))
            db.execute("INSERT INTO einarbeitungen (id, story, runde, produkt, von_commit, nach_commit, main_sha, zeit) "
                       "VALUES ('EI-1', 'S-1', 1, 'organisation', ?, ?, ?, ?)", ("b" * 40, C, "c" * 40, kern.jetzt_iso()))
        self.volles_ergebnis(SUITE, "gruen", story="S-1")

    def tor(self):
        """Die Weigerung von `nachmessung_tor`, sonst ''."""
        with kern.lesen() as db:
            try:
                messlauf.nachmessung_tor(db, self.modell(), EINTRAG)
            except kern.Verweigert as fehler:
                return fehler.grund
        return ""

    def test_s1333_a_beim_einarbeiten_beide_partner_sofort(self):
        self.assertEqual(self.einarbeiten(), [SUITE, *LINUX])
        # ein zweiter Aufruf am selben Commit: die Partner nicht doppelt; die Suite legt `_nachmessen` wie bisher je Aufruf an (O170r, nur Partner geprüft)
        self.assertEqual(self.einarbeiten(), [SUITE], "Partner nicht doppelt")
        self.assertEqual([(z["pruefung"], z["commit_hash"]) for z in self.partner()], [(p, D) for p in LINUX], "je Partner genau ein Lauf")

    def test_s1333_a_negativ_anderes_produkt_und_macos_ohne_linux_partner(self):
        self.assertEqual(self.einarbeiten(produkt="anderes"), [])
        with betriebsart("macos"):
            self.assertEqual(self.einarbeiten(), [SUITE])
        self.assertEqual(self.partner(), [])

    def test_s1333_c_ein_fehlender_partner_haelt_das_tor(self):
        self.eingearbeitet()
        self.assertEqual(self.tor(), "nachmessung_fehlt", "beide fehlen")
        for pid in LINUX:
            with self.subTest(nur=pid):
                kennung = self.volles_ergebnis(pid, "gruen")
                self.assertEqual(self.tor(), "nachmessung_fehlt", "der andere Partner fehlt")
                with kern.transaktion() as db:
                    db.execute("DELETE FROM messlaeufe WHERE id = ?", (kennung,))

    def test_s1333_c_ein_roter_partner_haelt_das_tor(self):
        for rot, gruen in (LINUX, LINUX[::-1]):
            with self.subTest(rot=rot):
                self.eingearbeitet()
                self.volles_ergebnis(gruen, "gruen")
                self.volles_ergebnis(rot, "rot")
                self.assertEqual(self.tor(), "nachmessung_rot")
                with kern.transaktion() as db:
                    db.execute("DELETE FROM berichtsstaende")
                    db.execute("DELETE FROM einarbeitungen")

    def test_s1333_c_beide_partner_gruen_oeffnen_das_tor(self):
        self.eingearbeitet()
        for pid in LINUX:
            self.volles_ergebnis(pid, "gruen")
        self.assertEqual(self.tor(), "")

    def berichtet_ohne_einarbeiten(self):
        """BF-705: main war schon beim Bericht im Zweig (keine Zeile in `einarbeitungen`), die Suite am Stand C ohne Image grün."""
        with kern.transaktion() as db:
            db.execute("DELETE FROM messlaeufe")
            db.execute("DELETE FROM berichtsstaende")
            db.execute("DELETE FROM einarbeitungen")
            db.execute("INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) VALUES ('S-1', 1, 'organisation', ?, 'R-1', ?)",
                       (C, kern.jetzt_iso()))
        self.volles_ergebnis(SUITE, "gruen", story="S-1")

    def test_s1333_c_ohne_einarbeiten_haelt_ein_fehlender_partner_das_tor(self):
        self.berichtet_ohne_einarbeiten()
        self.assertEqual(self.tor(), "nachmessung_fehlt", "beide fehlen")
        for pid in LINUX:
            with self.subTest(nur=pid):
                kennung = self.volles_ergebnis(pid, "gruen")
                self.assertEqual(self.tor(), "nachmessung_fehlt", "der andere Partner fehlt")
                with kern.transaktion() as db:
                    db.execute("DELETE FROM messlaeufe WHERE id = ?", (kennung,))
        for pid in LINUX:
            self.volles_ergebnis(pid, "gruen")
        self.assertEqual(self.tor(), "")

    def test_s1333_c_ohne_einarbeiten_haelt_ein_roter_partner_das_tor(self):
        for rot, gruen in (LINUX, LINUX[::-1]):
            with self.subTest(rot=rot):
                self.berichtet_ohne_einarbeiten()
                self.volles_ergebnis(gruen, "gruen")
                self.volles_ergebnis(rot, "rot")
                self.assertEqual(self.tor(), "nachmessung_rot")

    def test_s1333_c_ohne_einarbeiten_negativ_anderes_produkt_und_macos(self):
        self.berichtet_ohne_einarbeiten()
        with betriebsart("macos"):
            self.assertEqual(self.tor(), "")
        with kern.transaktion() as db:
            db.execute("UPDATE berichtsstaende SET produkt = 'anderes'")
        self.assertEqual(self.tor(), "")


class S1333Stichprobe(O170Test):
    """(b), (c): Der gezogene Fernlauf zählt erst nach gleicher Gegenmessung; dann fordert die Plattform beide Partner an."""

    def setUp(self):
        super().setUp()
        with kern.transaktion() as db:
            db.execute("DELETE FROM messlauf_stichproben")  # ohne frühere Ziehung: ML-901 wird gezogen
        p = mock.patch.object(messlauf, "fern_rechner", lambda m: [messpacht.EINTRAG, ZWEITER])
        p.start()
        self.addCleanup(p.stop)

    def gezogen(self):
        messlauf.ausfuehren("ML-901")
        self.assertEqual(self.partner(), [], "gezogen: noch zählt nichts, noch keine Partner")
        with kern.lesen() as db:
            return db.execute("SELECT gegen FROM messlauf_stichproben WHERE messlauf = 'ML-901'").fetchone()["gegen"]

    def test_s1333_b_gleiche_stichprobe_fordert_beide_partner_an(self):
        gegen = self.gezogen()
        self.ok(messlauf.ausfuehren(gegen))
        self.assertEqual([(z["pruefung"], z["story"], z["commit_hash"], z["zustand"]) for z in self.partner()],
                         [(p, "S-1", C, "angefordert") for p in LINUX])
        with kern.lesen() as db:
            self.assertTrue(messlauf.offen_an(db, "S-1"), "die Vormerkung wartet und wird nicht als vollmessung_ohne_ergebnis verworfen")
        for z in self.partner():
            self.lokal(z["id"], GRUEN)
        voll, _ = self.stand()
        self.assertEqual((voll["fehlt"], voll["rot"]), ([], []), "das grüne Bündel mit beiden Partnern ist vollständig")

    def test_s1333_b_negativ_abweichende_stichprobe_ohne_partner(self):
        gegen = self.gezogen()
        self.ausgabe = self.ausgabe.replace("Ran 3", "Ran 4")
        messlauf.ausfuehren(gegen)
        self.assertEqual(self.partner(), [])


if __name__ == "__main__":
    unittest.main()
