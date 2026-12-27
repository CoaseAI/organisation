"""S-721 (a) (A-k5, Z. 428, 1451): Ergebnis am Zielkriterium mit Pflichttestliste nur aus der Auswertung, auf jedem Weg, der am Ziel ein Ergebnis schreibt.
Echtes git-Repo. Jeder Lauf geht über `messlauf.ausfuehren` und `prueflauf.commit_pruefen`, die Anforderung in `ImTakt` über den Takt; ersetzt ist nur die
Sandbox (`prueflauf._laufen`), die statt pytest die JUnit-XML an die Stelle aus `--junitxml` schreibt."""
import contextlib
import hashlib
import json
from pathlib import Path
from unittest import mock

import test_einarbeiten  # als Modul, damit dessen Testklassen hier nicht noch einmal laufen
from hilfe import schreibe_json
from test_prueflauf import PRODUKT

import aussen
import backlog
import kern
import messlauf
import prueflauf
import takt
import zaehlung
import zielauswertung

KNOTEN = "tests/test_hallo.py::test_hallo"
SUITE, SUITE_2 = "ziel-pytest", "ziel-pytest-2"
TEXT = dict(was="Was", fuer_wen="Wer", wozu="Wozu", konsequenz="Folge", qualitaet="Hoch")


def junit(*faelle):
    """JUnit-XML mit je einem Test (classname, name, Kindelement)."""
    return ("<testsuite>" + "".join(f'<testcase classname="{k}" name="{n}">{kind}</testcase>' for k, n, kind in faelle) + "</testsuite>").encode()


GRUEN = junit(("tests.test_hallo", "test_hallo", ""), ("tests.test_hallo", "test_zweck", ""))
ROT = junit(("tests.test_hallo", "test_hallo", "<failure/>"), ("tests.test_hallo", "test_zweck", ""))


class AuswertungTest(test_einarbeiten.EinarbeitenTest):
    """Ziel mit k1 (Pflichttests im Wortlaut) und k2 (ohne Test), darunter eine Story mit Bericht; danach hat das Produkt eine pytest-Suite."""
    KRITERIUM = f"{KNOTEN} und test_zweck laufen"

    def setUp(self):
        super().setUp()
        with self.als(None):
            self.ziel = self.ok(backlog.ziel_anlegen_mensch("gruender", kriterien=[{"schluessel": "k1", "messbar": self.KRITERIUM, "pruefart": "urteil"},
                                                                              {"schluessel": "k2", "messbar": "Kunden loben", "pruefart": "urteil"}], **TEXT))["id"]
        self.feature = self.feature_bereit(self.ziel)
        self.story = self.story_bereit(self.feature)
        self.berichten(self.story, {"a.txt": "A\n"})
        self.suiten_setzen()
        self.nummer = 0

    def suiten_setzen(self, *suiten, zeile=None, befehl=("tests", "-q")):
        """Die Pflicht-Suiten des Produkts (oder `zeile` als ganze Zeile); SUITE und SUITE_2 sind pytest."""
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        m["platforms"]["pruefungen"] = [p for p in m["platforms"]["pruefungen"] if p["id"] not in (SUITE, SUITE_2)] + [
            {"id": s, "art": "test", "befehl": ["python3", "-m", "pytest", *befehl], "zeitlimit_s": 60, "nur_vor_zustimmung": True} for s in (SUITE, SUITE_2)]
        m["platforms"]["produkt_pruefungen"] = [z for z in m["platforms"].get("produkt_pruefungen") or [] if z["produkt"] not in (PRODUKT, "zwei")] + [
            {"produkt": p, "pruefungen": [], "quelle": "Test", **({"vor_zustimmung": list(suiten or (SUITE,))} if zeile is None else zeile)} for p in (PRODUKT, "zwei")]
        schreibe_json(kern.modell_pfad(), m)

    @contextlib.contextmanager
    def sandbox(self, daten, zustand="gruen", grund="exit 1", argv=None):
        def stub(art, befehl, baum, platz, zeitlimit, lesbar=()):
            if argv is not None:
                argv.append(list(befehl))
            (platz.parent / f"{platz.name}.ausgabe").write_text("2 passed in 0.1s\n", encoding="utf-8")
            if daten is not None and "--junitxml" in befehl:
                Path(befehl[befehl.index("--junitxml") + 1]).write_bytes(daten)
            return zustand, "" if zustand == "gruen" else grund, "2 passed in 0.1s"
        with mock.patch.object(prueflauf, "sandbox_art", return_value="seatbelt"), mock.patch.object(prueflauf, "sandbox_pruefen", return_value=True), \
                mock.patch.object(prueflauf, "_laufen", side_effect=stub):
            yield

    def messen(self, daten=GRUEN, zustand="gruen", suite=SUITE, produkt=PRODUKT, commit=None, von="takt", auswahl=(), argv=None, **danach):
        """Ein Messlauf von der Anforderung bis zum Ende; `danach` überschreibt Spalten der beendeten Zeile."""
        commit = commit or self.kopf(self.home / "produkte" / produkt)
        with kern.transaktion() as db:
            eintrag = dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (self.story,)).fetchone())
            kennung = messlauf._anlegen(db, eintrag, von, produkt, commit, suite, list(auswahl))["id"]
        with self.sandbox(daten, zustand, argv=argv):
            self.ok(messlauf.ausfuehren(kennung))
        if danach:
            with kern.transaktion() as db:
                db.execute(f"UPDATE messlaeufe SET {', '.join(f'{k} = ?' for k in danach)} WHERE id = ?", (*danach.values(), kennung))
        return kennung

    def eintragen(self, status="erfuellt", schluessel="k1", eintrag=None):
        with self.als(None):
            return backlog.kriterium_ergebnis_mensch("gruender", eintrag or self.ziel, schluessel, status, "Messung im Test")

    def zeilen_k1(self):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT * FROM kriterium_ergebnisse WHERE eintrag = ? AND schluessel = 'k1' ORDER BY rowid", (self.ziel,)))

    def fehlt(self):
        self.nein(self.eintragen(), "auswertung_fehlt")
        self.assertEqual(self.zeilen_k1(), [])


class Auswertung(AuswertungTest):
    def test_ergebnis_zielkriterium_ohne_auswertung_verweigert(self):
        for status in ("erfuellt", "nicht_erfuellt"):
            with self.subTest(status=status):
                daten = self.nein(self.eintragen(status), "auswertung_fehlt")["daten"]
                self.assertEqual((daten["kriterium"], daten["pflichttests"]), (f"{self.ziel}:k1", 2))
        self.assertEqual(self.zeilen_k1(), [])

    def test_ergebnis_abweichend_von_auswertung_verweigert(self):
        self.messen(ROT, "rot")
        daten = self.nein(self.eintragen("erfuellt"), "auswertung_abweichend")["daten"]
        self.assertEqual((daten["auswertung"], daten["gruende"]), ("nicht_erfuellt", [f"rot:{KNOTEN}"]))
        self.messen(GRUEN)
        self.nein(self.eintragen("nicht_erfuellt"), "auswertung_abweichend")
        self.assertEqual(self.zeilen_k1(), [])

    def test_ergebnis_aus_der_auswertung_uebernommen(self):
        kennung = self.messen()
        self.ok(self.eintragen())
        zeile = self.zeilen_k1()[-1]
        self.assertEqual((zeile["status"], zeile["produkt"], zeile["commit_hash"]), ("erfuellt", PRODUKT, self.kopf(self.repo)))
        auswertung = self.letzter("backlog.kriterium_ergebnis")["daten"]["auswertung"]
        self.assertEqual((auswertung["messlauf"], auswertung["commit"], auswertung["sha256_junit"]),
                         (kennung, self.kopf(self.repo), hashlib.sha256(GRUEN).hexdigest()))

    def test_nicht_erfuellt_aus_der_auswertung_uebernommen(self):
        self.messen(ROT, "rot")
        self.ok(self.eintragen("nicht_erfuellt"))
        self.assertEqual([z["status"] for z in self.zeilen_k1()], ["nicht_erfuellt"])

    def test_zuruecksetzen_auf_offen_bleibt(self):
        self.ok(self.eintragen("offen"))

    def test_zielkriterium_ohne_liste_bleibt(self):
        self.ok(self.eintragen("erfuellt", "k2"))
        self.assertNotIn("auswertung", self.letzter("backlog.kriterium_ergebnis")["daten"])

    def test_feature_und_story_bleiben(self):
        self.ok(self.eintragen("erfuellt", "f1", self.feature))
        self.ok(self.eintragen("erfuellt", "s1", self.story))

    def test_pflichttest_der_story_zaehlt_zum_ziel(self):
        """M-2: auch der Test im Kriterium der Story, die k1 über das Feature trägt."""
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET messbar = ? WHERE eintrag = ?", ("tests/test_story.py::test_story grün", self.story))
        with kern.lesen() as db:
            self.assertEqual(zielauswertung.pflichttestliste(db, self.ziel, "k1"), ["test_zweck", KNOTEN, "tests/test_story.py::test_story"])
        self.messen()
        daten = self.nein(self.eintragen(), "auswertung_abweichend")["daten"]
        self.assertEqual(daten["gruende"], ["fehlt:tests/test_story.py::test_story"])

    def test_fehlender_oder_mehrdeutiger_name_zaehlt_als_fehlend(self):
        for faelle in (GRUEN.replace(b"test_zweck", b"test_anders"),
                       junit(("tests.test_hallo", "test_hallo", ""), ("tests.test_hallo", "test_zweck", ""), ("tests.test_zwei", "test_zweck", ""))):
            with self.subTest(faelle=faelle):
                self.messen(faelle)
                daten = self.nein(self.eintragen(), "auswertung_abweichend")["daten"]
                self.assertEqual(daten["gruende"], ["fehlt:nicht_aufgeloest.py::test_zweck"])

    def test_uebersprungen_und_xfail_sind_nicht_erfuellt(self):
        for kind, grund in (("<skipped/>", "uebersprungen"), ('<skipped type="pytest.xfail"/>', "xfail")):
            with self.subTest(grund=grund):
                self.messen(junit(("tests.test_hallo", "test_hallo", kind), ("tests.test_hallo", "test_zweck", "")))
                self.assertEqual(self.nein(self.eintragen(), "auswertung_abweichend")["daten"]["gruende"], [f"{grund}:{KNOTEN}"])


class KeineAuswertung(AuswertungTest):
    """Fail-closed: Was nicht genau ein eigener, voller Messlauf am Kopf des Hauptzweigs ist, ist keine Auswertung."""

    def test_mit_auswahl(self):
        kennung = self.messen()
        with kern.transaktion() as db:
            db.execute("UPDATE messlaeufe SET auswahl = ? WHERE id = ?", (json.dumps([KNOTEN]), kennung))
        self.fehlt()

    def test_uebernommener_lauf(self):
        self.messen(ursprung="ML-0")
        self.fehlt()

    def test_ohne_ergebnis(self):
        for zustand in ("laeuft", "fehler", "abgebrochen"):
            with self.subTest(zustand=zustand):
                kennung = self.messen()
                with kern.transaktion() as db:
                    db.execute("UPDATE messlaeufe SET zustand = ? WHERE id = ?", (zustand, kennung))
                self.fehlt()

    def test_hauptzweig_weiter(self):
        self.messen()
        self.main_weiter({"neu.txt": "neu\n"})
        self.fehlt()

    def test_story_eines_anderen_ziels(self):
        self.messen(story="S-999")
        self.fehlt()

    def test_juengster_lauf_gilt_auch_wenn_seine_datei_fehlt(self):
        self.messen()
        kennung = self.messen(ROT, "rot")
        datei = kern.laufzeit() / "messlauf_junit" / f"{kennung}.xml"
        datei.unlink()
        self.fehlt()
        datei.symlink_to(kern.laufzeit() / "messlauf_junit" / "ML-1.xml")
        self.fehlt()

    def test_veraenderte_datei(self):
        kennung = self.messen(ROT, "rot")
        (kern.laufzeit() / "messlauf_junit" / f"{kennung}.xml").write_bytes(GRUEN)
        self.fehlt()

    def test_doppelter_test_unlesbare_datei_und_entitaet(self):
        doppelt = junit(("tests.test_hallo", "test_hallo", "<failure/>"), ("tests.test_hallo", "test_hallo", ""), ("tests.test_hallo", "test_zweck", ""))
        for daten in (doppelt, b"<testsuite>", b"<!DOCTYPE x>" + GRUEN, b"\xff"):
            with self.subTest(daten=daten):
                self.messen(daten)
                self.fehlt()

    def test_skript_fehlt(self):
        self.messen()
        with mock.patch.object(zaehlung, "_auswertung_bytes", side_effect=OSError):
            self.fehlt()


    def test_lauf_eines_agenten_ist_keine_auswertung(self):
        argv = []
        self.messen(von="a1-po", argv=argv)
        # S-849: auch der Lauf eines Agenten hält die echte JUnit fest; als Auswertung gilt er trotzdem nie (nur `angefordert_von` takt)
        self.assertIn("--junitxml", argv[0])
        self.fehlt()

    def test_ohne_junit_bleibt_der_lauf_und_gilt_nicht(self):
        kennung = self.messen(None)
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT zustand FROM messlaeufe WHERE id = ?", (kennung,)).fetchone()[0], "gruen")
        self.fehlt()

    def test_anderer_befehl_im_commit_oder_nach_dem_lauf(self):
        self.messen(befund=json.dumps({"junit": {"tests": 2, "fehlschlaege": 0, "fehler": 0}, "pruefung_aus_commit": True, "befehl_abweichend": True,
                                       "pruefung_befehl": ["python3", "-m", "pytest", "tests", "-q"]}))
        self.fehlt()
        self.messen()
        self.suiten_setzen(befehl=("tests/unit", "-q"))
        self.fehlt()

    def test_junit_gegen_den_ausgang_des_laufs(self):
        for daten, zustand in ((ROT, "gruen"), (GRUEN, "rot")):
            with self.subTest(zustand=zustand):
                self.messen(daten, zustand)
                self.fehlt()

    def test_pflichttest_ausserhalb_der_suiten_ist_nicht_gemessen(self):
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET messbar = ? WHERE eintrag = ?", ("bootstrap/tests/test_x.py::test_x grün", self.story))
        self.messen()
        for status in ("erfuellt", "nicht_erfuellt"):
            self.nein(self.eintragen(status), "auswertung_fehlt")

    def test_suite_mit_einschraenkung_zaehlt_nicht(self):
        for befehl in (("tests", "-q", "-x"), ("tests", "-k", "test_hallo"), ("tests", "--deselect=tests/a.py::b"), (KNOTEN, "-q")):
            with self.subTest(befehl=befehl):
                self.suiten_setzen(befehl=befehl)
                self.messen()
                self.fehlt()

    def test_produkt_ohne_pytest_suite_und_unbekannte_suite(self):
        self.messen()
        for suiten in (("unittest",), (SUITE, "gibt-es-nicht")):
            with self.subTest(suiten=suiten):
                self.suiten_setzen(*suiten)
                self.fehlt()


class MehrereSuiten(AuswertungTest):
    """Je Suite und Produkt ein Lauf; ein Pflichttest muss in jeder Suite seines Produkts bestehen."""

    def test_gruene_suite_ueberdeckt_keine_rote(self):
        self.suiten_setzen(SUITE, SUITE_2)
        self.messen(ROT, "rot", suite=SUITE)
        self.fehlt()
        self.messen(suite=SUITE_2)
        self.nein(self.eintragen(), "auswertung_abweichend")
        self.messen(suite=SUITE)
        self.ok(self.eintragen())
        auswertung = self.letzter("backlog.kriterium_ergebnis")["daten"]["auswertung"]
        self.assertEqual((auswertung["messlauf"], [w["messlauf"] for w in auswertung["weitere"]]), ("ML-3", ["ML-2"]))

    def test_pflichttest_fehlt_in_einer_suite(self):
        self.suiten_setzen(SUITE, SUITE_2)
        self.messen(suite=SUITE)
        self.messen(junit(("tests.test_hallo", "test_hallo", "")), suite=SUITE_2)
        self.assertEqual(self.nein(self.eintragen(), "auswertung_abweichend")["daten"]["gruende"], ["fehlt:tests/test_hallo.py::test_zweck"])

    def zweites_produkt(self):
        repo = self.home / "produkte" / "zwei"
        repo.mkdir(parents=True)
        self.git(repo, "init", "--quiet", "-b", "main")
        (repo / "README.md").write_text("zwei\n", encoding="utf-8")
        self.git(repo, "add", "-A")
        self.git(repo, *test_einarbeiten.GIT_ICH, "commit", "--quiet", "-m", "Start")
        with kern.transaktion() as db:
            db.execute("INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) SELECT id, runde, 'zwei', ?, 'R-1', 't' FROM eintraege WHERE id = ?",
                       (self.kopf(repo), self.story))

    def test_pflichttests_aus_zwei_produkten(self):
        self.zweites_produkt()
        self.messen(junit(("tests.test_hallo", "test_hallo", "")))
        self.fehlt()
        self.messen(junit(("tests.test_zwei", "test_zweck", "")), produkt="zwei")
        self.ok(self.eintragen())
        self.assertEqual([z["messlauf"] for z in self.letzter("backlog.kriterium_ergebnis")["daten"]["auswertung"]["weitere"]], ["ML-2"])
        self.assertEqual(self.zeilen_k1()[-1]["produkt"], "", "zwei Stände: Sie stehen in der Kette")

    def test_zweites_produkt_ohne_suite_ist_keine_auswertung(self):
        """Fail-closed: Das Produkt ohne gültige Suite fällt nicht still weg, sonst entschiede das andere allein."""
        self.zweites_produkt()
        self.messen()
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        for zeile in ({"vor_zustimmung": ["unittest"]}, {"vor_zustimmung": [SUITE, "gibt-es-nicht"]}):
            with self.subTest(zeile=zeile):
                m["platforms"]["produkt_pruefungen"] = [{"produkt": "zwei", "pruefungen": [], "quelle": "Test", **zeile} if z["produkt"] == "zwei" else z
                                                        for z in m["platforms"]["produkt_pruefungen"]]
                schreibe_json(kern.modell_pfad(), m)
                for status in ("erfuellt", "nicht_erfuellt"):
                    self.nein(self.eintragen(status), "auswertung_fehlt")
        self.assertEqual(self.zeilen_k1(), [])

    def test_gemessen_gilt_je_produkt(self):
        """Das zweite Produkt misst nur plattformen/tests (oder alles). Ein Test unter tests/, den keine XML nennt, gehört vielleicht ihm: nicht gemessen statt fehlend."""
        self.zweites_produkt()
        for eng, weit in ((["plattformen/tests", "-q"], ["tests", "-q"]), (["plattformen/tests", "-q"], ["-q"])):
            with self.subTest(weit=weit):
                m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
                for p in m["platforms"]["pruefungen"]:
                    if p["id"] in (SUITE, SUITE_2):
                        p["befehl"] = ["python3", "-m", "pytest", *(weit if p["id"] == SUITE else eng)]
                m["platforms"]["produkt_pruefungen"] = [{**z, "vor_zustimmung": [SUITE_2]} if z["produkt"] == "zwei" else z for z in m["platforms"]["produkt_pruefungen"]]
                schreibe_json(kern.modell_pfad(), m)
                self.messen()
                self.messen(junit(("plattformen.tests.test_zwei", "test_zwei", "")), suite=SUITE_2, produkt="zwei")
                self.nein(self.eintragen("nicht_erfuellt"), "auswertung_abweichend")  # Gegenprobe: Beide Läufe gelten.
                with kern.transaktion() as db:
                    db.execute("UPDATE kriterien SET messbar = ? WHERE eintrag = ?", ("tests/test_x.py::test_x grün", self.story))
                for status in ("erfuellt", "nicht_erfuellt"):
                    self.nein(self.eintragen(status), "auswertung_fehlt")
                with kern.transaktion() as db:
                    db.execute("UPDATE kriterien SET messbar = 'Test grün' WHERE eintrag = ?", (self.story,))

    def test_derselbe_knoten_in_zwei_produkten_ist_mehrdeutig(self):
        self.zweites_produkt()
        self.messen()
        self.messen(junit(("tests.test_hallo", "test_hallo", "")), produkt="zwei")
        self.assertEqual(self.nein(self.eintragen(), "auswertung_abweichend")["daten"]["gruende"], ["fehlt:nicht_aufgeloest.py::test_hallo"])


class ImTakt(AuswertungTest):
    """Der produktive Weg: Der Takt fordert die vollen Läufe an, führt sie aus, und das Ergebnis am Ziel kommt aus ihrer JUnit-XML."""

    def abgenommen(self):
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'abgenommen', claim_agent = NULL WHERE id IN (?, ?)", (self.story, self.feature))

    def anfordern(self):
        with kern.im_kontext(kern.plattform_kontext("takt")):
            return zielauswertung.messen(kern.modell())

    def offen(self):
        with kern.lesen() as db:
            return [(z["pruefung"], z["auswahl"], z["angefordert_von"]) for z in db.execute("SELECT * FROM messlaeufe WHERE zustand = 'angefordert' ORDER BY rowid")]

    def test_vom_takt_bis_zum_ergebnis(self):
        self.abgenommen()
        argv = []
        with self.sandbox(GRUEN, argv=argv):
            self.ok(takt.einmal())
        voll = [a for a in argv if "--junitxml" in a]
        self.assertEqual([a[1:5] for a in voll], [["-m", "pytest", "tests", "-q"]], "der Befehl der Suite, ohne Auswahl")
        with kern.lesen() as db:
            self.assertEqual([tuple(z) for z in db.execute("SELECT m.zustand, m.auswahl, m.angefordert_von, j.commit_hash FROM messlaeufe m "
                                                           "JOIN messlauf_junit j ON j.messlauf = m.id")], [("gruen", "", "takt", self.kopf(self.repo))])
        self.assertEqual(self.nein(self.eintragen("nicht_erfuellt"), "auswertung_abweichend")["daten"]["auswertung"], "erfuellt")
        self.ok(self.eintragen())
        self.assertEqual(self.anfordern(), [], "kein Lauf nach `erfuellt`")

    def test_rote_suite_bis_nicht_erfuellt(self):
        self.abgenommen()
        kennung = self.anfordern()[0]
        with self.sandbox(ROT, "rot"):
            self.ok(messlauf.ausfuehren(kennung))
        self.nein(self.eintragen(), "auswertung_abweichend")
        self.ok(self.eintragen("nicht_erfuellt"))
        self.assertEqual(self.anfordern(), [], "am selben Kopf nicht noch einmal")
        self.main_weiter({"neu.txt": "neu\n"})
        self.assertEqual(len(self.anfordern()), 1)

    def test_suite_nur_mit_auswahl_misst_die_plattform_voll(self):
        """Wie im Produkt organisation: keine pytest-Suite in `vor_zustimmung`."""
        self.suiten_setzen(zeile={"vor_zustimmung": ["unittest"], "messlauf_nur_mit_auswahl": [SUITE]})
        self.abgenommen()
        kennung = self.anfordern()[0]
        self.assertEqual(self.offen(), [(SUITE, "", "takt")])
        with self.sandbox(GRUEN):
            self.ok(messlauf.ausfuehren(kennung))
        self.ok(self.eintragen())

    def test_negativ_nichts_anzufordern(self):
        self.assertEqual(self.anfordern(), [], "die Story ist offen")
        self.abgenommen()
        kern.stop_pfad().write_text("STOP\n", encoding="utf-8")
        self.assertEqual(self.anfordern(), [])
        kern.stop_pfad().unlink()
        self.assertEqual(len(self.anfordern()), 1)
        self.assertEqual(self.anfordern(), [], "ein offener Lauf genügt")

    def test_negativ_ohne_pflichttestliste(self):
        self.abgenommen()
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET messbar = 'Kunden loben' WHERE eintrag = ?", (self.ziel,))
        self.assertEqual(self.anfordern(), [])

    def test_ohne_urteil_hoechstens_rot_max(self):
        self.abgenommen()
        for _ in range(prueflauf.ROT_MAX):
            kennung = self.anfordern()[0]
            with kern.transaktion() as db:
                db.execute("UPDATE messlaeufe SET zustand = 'fehler', grund = 'lauf_abgebrochen', beendet = ? WHERE id = ?", (kern.jetzt_iso(), kennung))
        self.assertEqual(self.anfordern(), [])
        with kern.transaktion() as db:
            db.execute("UPDATE messlaeufe SET beendet = '2000-01-01T00:00:00Z'")
        self.assertEqual(len(self.anfordern()), 1, "am nächsten Kalendertag wieder")


    def test_gruen_ohne_gueltige_junit_am_naechsten_tag_wieder(self):
        self.abgenommen()
        for _ in range(prueflauf.ROT_MAX):
            kennung = self.anfordern()[0]
            with self.sandbox(None):
                self.ok(messlauf.ausfuehren(kennung))
        self.assertEqual(self.anfordern(), [])
        with kern.transaktion() as db:
            db.execute("UPDATE messlaeufe SET beendet = '2000-01-01T00:00:00Z'")
        self.assertEqual(len(self.anfordern()), 1)


    def bis_zur_grenze(self):
        """Bis zur Obergrenze: jeder Lauf ein Urteil, das nicht gilt (grün ohne JUnit-XML), mit der geltenden Definition, jeder an einem früheren Tag."""
        for nummer in range(prueflauf.ROT_MAX + zielauswertung.NACHLAUF_TAGE):
            kennungen = self.anfordern()
            self.assertEqual(len(kennungen), 1, nummer)
            with self.sandbox(None):
                self.ok(messlauf.ausfuehren(kennungen[0]))
            with kern.transaktion() as db:
                db.execute("UPDATE messlaeufe SET beendet = '2000-01-01T00:00:00Z' WHERE id = ?", (kennungen[0],))

    def infra_meldungen(self):
        with kern.lesen() as db:
            return [(z["an"], z["inhalt"]) for z in db.execute("SELECT an, inhalt FROM nachrichten WHERE von = 'takt' AND vorgang = ? "
                                                               "AND inhalt LIKE '%Messläufe endeten ohne Urteil%' ORDER BY rowid", (self.ziel,))]

    def test_infrastrukturfehler_zaehlen_nicht_auf_die_obergrenze(self):
        """Nach der Reparatur läuft an demselben Kopf wieder ein Lauf, und erst sein Ergebnis gilt. Der Stab erfährt es einmal, gemessen wird weiter."""
        self.abgenommen()
        grenze = prueflauf.ROT_MAX + zielauswertung.NACHLAUF_TAGE
        for nummer in range(grenze + 3):
            kennungen = self.anfordern()
            self.assertEqual(len(kennungen), 1, nummer)
            self.assertEqual(len(self.infra_meldungen()), int(nummer >= grenze), nummer)
            with kern.transaktion() as db:
                db.execute("UPDATE messlaeufe SET zustand = 'fehler', grund = 'zeitlimit', beendet = '2000-01-01T00:00:00Z' WHERE id = ?", (kennungen[0],))
        self.fehlt()
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nachrichten WHERE inhalt LIKE '%kein Messlauf gilt%'").fetchone()[0], 0)
        ((an, text),) = self.infra_meldungen()
        self.assertEqual(an, "stabs-agent")
        self.assertIn(SUITE, text)
        kennung = self.anfordern()[0]
        with self.sandbox(GRUEN):
            self.ok(messlauf.ausfuehren(kennung))
        self.ok(self.eintragen())

    def test_geaenderte_definition_loest_wieder_einen_lauf_aus(self):
        self.abgenommen()
        self.bis_zur_grenze()
        self.assertEqual(self.anfordern(), [], "Grenze erreicht")
        self.suiten_setzen(befehl=("tests/", "-q"))
        kennungen = self.anfordern()
        self.assertEqual(len(kennungen), 1)
        self.fehlt()

    def test_lauf_mit_der_definition_des_commits_zaehlt_solange_sie_abweicht(self):
        m = kern.modell()
        definition = prueflauf.pruefungen(m)[SUITE]
        anders = [*definition["befehl"], "-x"]
        for befund, erwartet in (({"pruefung_befehl": anders, "befehl_abweichend": True}, True), ({"pruefung_befehl": definition["befehl"], "befehl_abweichend": True}, False),
                                 ({"pruefung_befehl": definition["befehl"]}, True), ({"pruefung_befehl": anders}, False)):
            with self.subTest(befund=befund):
                zeile = {"zustand": "rot", "pruefung": SUITE, "definition": "fremd", "befund": json.dumps({"pruefung_aus_commit": True, **befund})}
                self.assertEqual(zielauswertung._zaehlt_zur_grenze(zeile, m), erwartet)

    def test_verglichen_werden_alle_felder_der_definition(self):
        """Gleicher Befehl, andere Umgebung: Die Definition des Commits weicht ab wie beim Lauf (zählt), und ein Lauf gilt nicht mehr, sobald das Modell sie wechselt."""
        import planung
        m = kern.modell()
        definition = prueflauf.pruefungen(m)[SUITE]
        commit = {**definition, "umgebung": "pruefumgebung-3.12"}
        zeile = {"zustand": "gruen", "grund": "", "pruefung": SUITE, "definition": "fremd"}

        def befund(aus, **mehr):
            return json.dumps({"pruefung_aus_commit": True, "pruefung_befehl": definition["befehl"], "pruefung_sha256": planung.befehl_sha(aus),
                               "junit": {"tests": 1, "fehlschlaege": 0, "fehler": 0}, **mehr})
        for aus, mehr, zaehlt, gilt in ((commit, {"befehl_abweichend": True}, True, False), (definition, {"befehl_abweichend": True}, False, False),
                                        (definition, {}, True, True), ({**definition, "zeitlimit_s": 7}, {}, True, True), (commit, {}, False, False)):
            with self.subTest(aus=aus, mehr=mehr):
                lauf = {**zeile, "befund": befund(aus, **mehr)}
                self.assertEqual((zielauswertung._zaehlt_zur_grenze(lauf, m), zielauswertung._gilt(lauf, m)), (zaehlt, gilt))

    def test_abweichende_umgebung_des_commits_endet_mit_einer_meldung(self):
        """Über `messlauf.ausfuehren`: gleicher Befehl, im Modell mit Prüfumgebung, im Commit ohne. Vorher kam das Ende nie."""
        self.abgenommen()
        eigenes = kern.modell()
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        for p in m["platforms"]["pruefungen"]:
            if p["id"] == SUITE:
                p["umgebung"] = "pruefumgebung-3.12"
        schreibe_json(kern.modell_pfad(), m)
        commit = prueflauf.pruefungen(eigenes)[SUITE]
        for nummer in range(prueflauf.ROT_MAX + zielauswertung.NACHLAUF_TAGE):
            kennungen = self.anfordern()
            self.assertEqual(len(kennungen), 1, nummer)
            with mock.patch.object(messlauf, "modell_des_commits", return_value=eigenes), self.sandbox(GRUEN):
                self.ok(messlauf.ausfuehren(kennungen[0]))
            with kern.transaktion() as db:
                befund = json.loads(db.execute("SELECT befund FROM messlaeufe WHERE id = ?", (kennungen[0],)).fetchone()["befund"])
                db.execute("UPDATE messlaeufe SET beendet = '2000-01-01T00:00:00Z' WHERE id = ?", (kennungen[0],))
            self.assertEqual((befund["befehl_abweichend"], befund["pruefung_befehl"]), (True, commit["befehl"]))
        self.assertEqual(self.anfordern(), [])
        self.assertEqual([an for an, _ in self.ende_meldungen()], ["stabs-agent"])
        self.fehlt()

    def ende_meldungen(self):
        with kern.lesen() as db:
            return [(z["an"], z["inhalt"]) for z in db.execute("SELECT an, inhalt FROM nachrichten WHERE von = 'takt' AND vorgang = ? AND inhalt LIKE '%kein Messlauf gilt%' "
                                                               "ORDER BY rowid", (self.ziel,))]

    def test_am_ende_keine_meldung_zum_infrastrukturfehler(self):
        """Beide Grenzen fallen zwischen zwei Durchgängen: Die Urteile zählen mit der ersten Definition, die Fehler liefen unter der zweiten, dann gilt wieder die
        erste. „Die Plattform misst weiter“ wäre dann falsch; es kommt nur die Meldung zum Ende."""
        self.abgenommen()
        self.bis_zur_grenze()
        self.suiten_setzen(befehl=("tests/", "-q"))
        for nummer in range(prueflauf.ROT_MAX + zielauswertung.NACHLAUF_TAGE):
            kennungen = self.anfordern()
            self.assertEqual(len(kennungen), 1, nummer)
            with kern.transaktion() as db:
                db.execute("UPDATE messlaeufe SET zustand = 'fehler', grund = 'zeitlimit', beendet = '2000-01-01T00:00:00Z' WHERE id = ?", (kennungen[0],))
        self.assertEqual((self.infra_meldungen(), self.ende_meldungen()), ([], []))
        self.suiten_setzen()
        self.assertEqual(self.anfordern(), [])
        self.assertEqual([an for an, _ in self.ende_meldungen()], ["stabs-agent"])
        self.assertEqual(self.infra_meldungen(), [])

    def test_nachlauf_endet_mit_einer_meldung(self):
        """Nacharbeit nach dem Mischen: Die Läufe sind Urteile; Infrastrukturfehler zählen seither nicht mehr auf die Obergrenze."""
        self.abgenommen()
        self.bis_zur_grenze()
        for _ in range(2):
            self.assertEqual(self.anfordern(), [], "auch an keinem späteren Tag")
        with kern.lesen() as db:
            meldungen = db.execute("SELECT an, inhalt FROM nachrichten WHERE von = 'takt' AND vorgang = ? AND inhalt LIKE '%kein Messlauf gilt%'", (self.ziel,)).fetchall()
        self.assertEqual([z["an"] for z in meldungen], ["stabs-agent"])
        self.assertIn(SUITE, meldungen[0]["inhalt"])
        self.main_weiter({"neu.txt": "neu\n"})
        self.assertEqual(len(self.anfordern()), 1, "ein neuer Kopf beginnt neu")

    def test_kein_lauf_wenn_ein_pflichttest_in_keinem_pfad_liegt(self):
        self.abgenommen()
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET messbar = ? WHERE eintrag = ?", ("bootstrap/tests/test_x.py::test_x grün", self.story))
        self.assertEqual(self.anfordern(), [])


class Aussenschritt(AuswertungTest):
    """Derselbe Schutz am Abschluss eines Außenschritts mit Zielkriterium: Die Weigerung lässt den Schritt offen."""

    def abschliessen(self, status):
        with self.als("stabs-agent"):
            kennung = self.ok(aussen.aussenschritt_anlegen("messung", self.ziel, f"Zielmessung {self.nummer} {status}", "Ergebnis", wirkung="keine"))["id"]
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET kriterium = ? WHERE id = ?", (f"{self.ziel}:k1", kennung))
        with self.als(None), mock.patch.object(aussen, "_messbar_pruefen"):  # ob die Messung schon dran ist, ist hier nicht Gegenstand
            self.ok(aussen.beginnen_mensch("gruender", kennung))
            return kennung, aussen.abschliessen_mensch("gruender", kennung, [], "Notiz", status=status)

    def stand(self, kennung):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM aussenschritte WHERE id = ?", (kennung,)).fetchone()["status"]

    def test_ohne_auswertung_verweigert(self):
        kennung, antwort = self.abschliessen("erfuellt")
        self.nein(antwort, "auswertung_fehlt")
        self.assertEqual((self.stand(kennung), self.zeilen_k1()), ("in_arbeit", []))

    def test_abweichend_verweigert(self):
        self.messen(ROT, "rot")
        kennung, antwort = self.abschliessen("erfuellt")
        self.nein(antwort, "auswertung_abweichend")
        self.assertEqual((self.stand(kennung), self.zeilen_k1()), ("in_arbeit", []))

    def test_aus_der_auswertung_uebernommen(self):
        lauf = self.messen()
        kennung, antwort = self.abschliessen("erfuellt")
        self.ok(antwort)
        self.assertEqual((self.stand(kennung), self.zeilen_k1()[-1]["status"]), ("abgeschlossen", "erfuellt"))
        self.assertEqual(self.letzter("aussen.abschliessen")["daten"]["auswertung"]["messlauf"], lauf)
