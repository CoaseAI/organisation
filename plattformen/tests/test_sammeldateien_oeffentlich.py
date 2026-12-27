"""S-1478 (ADR 172, lockert 160): Der Takt arbeitet die zwei Listen der öffentlichen Fassung zeilenweise selbst ein und lässt im Manifest Zeilen zu
Dateien unter `oeffentlich/` zu, die die Story trägt.

Die Klassen aus `test_sammeldateien_takt` werden nur als Modul angesprochen, damit deren Tests hier nicht noch einmal laufen.
"""
from unittest import mock

from hilfe import FirmaTest
import test_sammeldateien_takt as takt

import integration

ZU, NEU = "oeffentlich/zuordnung.tsv", "oeffentlich/neu.txt"
MANIFEST, MESSLAUF = takt.MANIFEST, takt.MESSLAUF
ERSATZ = "oeffentlich/ersatz/docs/s.md"

ZU_BASIS = "# Z\na.py\toeffentlich\nb.py\tanpassen\nc.py\tprivat\n"
NEU_BASIS = "# N\nA.md\nB.md\nC.md\n"
BASIS = {**takt.BASIS, ZU: ZU_BASIS, NEU: NEU_BASIS}

# Je Datei: (Inhalt der Basis, erste Zeile, letzte Zeile, neue Zeile zum Namen)
LISTEN = {ZU: (ZU_BASIS, "a.py\toeffentlich", "c.py\tprivat", lambda name: f"{name}.py\tprivat"),
          NEU: (NEU_BASIS, "A.md", "C.md", lambda name: f"{name}.md")}


class Oeffentlich(takt.SammeldateienTakt):
    def lauf(self, story_dateien, main_dateien, nachweis=True, basis=None):
        return super().lauf(story_dateien, main_dateien, nachweis=nachweis, basis=basis or BASIS)


class Listen(Oeffentlich):
    def an_derselben_stelle(self, datei):
        basis, erste, _, neu = LISTEN[datei]
        ordner = self.eingearbeitet({datei: takt.unter(basis, erste, neu("s"))}, {datei: takt.unter(basis, erste, neu("m"))})
        self.assertEqual(self.lesen(ordner, datei), takt.unter(takt.unter(basis, erste, neu("m")), erste, neu("s")))

    def test_zuordnung_beide_fuegen_an_derselben_stelle_ein(self):
        self.an_derselben_stelle(ZU)

    def test_neu_beide_fuegen_an_derselben_stelle_ein(self):
        self.an_derselben_stelle(NEU)

    def test_story_aendert_eine_zeile_main_fuegt_woanders_ein(self):
        geaendert = ZU_BASIS.replace("a.py\toeffentlich", "a.py\tanpassen")
        ordner = self.eingearbeitet({ZU: geaendert, NEU: NEU_BASIS.replace("A.md", "A2.md")},
                                    {ZU: takt.unter(ZU_BASIS, "c.py\tprivat", "m.py\tprivat"), NEU: takt.unter(NEU_BASIS, "C.md", "m.md")})
        self.assertEqual(self.lesen(ordner, ZU), takt.unter(geaendert, "c.py\tprivat", "m.py\tprivat"))
        self.assertEqual(self.lesen(ordner, NEU), takt.unter(NEU_BASIS, "C.md", "m.md").replace("A.md", "A2.md"))

    def test_beide_fuegen_dieselbe_zeile_an_derselben_stelle_ein(self):
        gleich = takt.unter(ZU_BASIS, "a.py\toeffentlich", "x.py\tprivat")
        ordner = self.eingearbeitet({ZU: gleich, MANIFEST: takt.manifest("plattformen/s.py")},
                                    {ZU: gleich, MANIFEST: takt.manifest("plattformen/m.py")})
        self.assertEqual(self.lesen(ordner, ZU), gleich)


class Grenzen(Oeffentlich):
    def verschieden_geaendert(self, datei):
        basis, erste, _, neu = LISTEN[datei]
        self.zurueck({datei: basis.replace(erste, neu("s"))}, {datei: basis.replace(erste, neu("m"))})

    def geaendert_gegen_eingefuegt(self, datei):
        basis, erste, _, neu = LISTEN[datei]
        self.zurueck({datei: basis.replace(erste, neu("s"))}, {datei: takt.unter(basis, erste, neu("m"))})

    def ohne_nachweis(self, datei):
        basis, erste, letzte, neu = LISTEN[datei]
        self.zurueck({datei: takt.unter(basis, erste, neu("s"))}, {datei: takt.unter(basis, letzte, neu("m"))}, nachweis=False)

    def test_zuordnung_dieselbe_zeile_verschieden_geaendert_geht_zurueck(self):
        self.verschieden_geaendert(ZU)

    def test_neu_dieselbe_zeile_verschieden_geaendert_geht_zurueck(self):
        self.verschieden_geaendert(NEU)

    def test_zuordnung_geaenderte_gegen_eingefuegte_zeile_geht_zurueck(self):
        self.geaendert_gegen_eingefuegt(ZU)

    def test_neu_geaenderte_gegen_eingefuegte_zeile_geht_zurueck(self):
        self.geaendert_gegen_eingefuegt(NEU)

    def test_derselbe_pfad_verschieden_an_derselben_stelle_geht_zurueck(self):
        self.zurueck({ZU: takt.unter(ZU_BASIS, "a.py\toeffentlich", "x.py\tprivat")},
                     {ZU: takt.unter(ZU_BASIS, "a.py\toeffentlich", "x.py\toeffentlich")})

    def test_derselbe_pfad_verschieden_an_anderer_stelle_geht_zurueck(self):
        """git meldet hier keinen Konflikt; der Eintrag stünde doppelt."""
        self.zurueck({ZU: takt.unter(ZU_BASIS, "a.py\toeffentlich", "x.py\tprivat")},
                     {ZU: takt.unter(ZU_BASIS, "c.py\tprivat", "x.py\toeffentlich")})

    def test_neu_doppelter_eintrag_an_anderer_stelle_geht_zurueck(self):
        self.zurueck({NEU: takt.unter(NEU_BASIS, "A.md", "x.md")}, {NEU: takt.unter(NEU_BASIS, "C.md", "x.md")})

    def test_zuordnung_ohne_nachweis_geht_zurueck(self):
        self.ohne_nachweis(ZU)

    def test_neu_ohne_nachweis_geht_zurueck(self):
        self.ohne_nachweis(NEU)

    def test_gemeinsame_codedatei_geht_zurueck(self):
        self.zurueck({ZU: takt.unter(ZU_BASIS, "a.py\toeffentlich", "s.py\tprivat"), MESSLAUF: takt.CODE.replace("A = 1", "A = 3")},
                     {ZU: takt.unter(ZU_BASIS, "c.py\tprivat", "m.py\tprivat"), MESSLAUF: takt.CODE.replace("B = 2", "B = 4")})

    def test_sperrliste_bleibt(self):
        self.zurueck({ZU: takt.unter(ZU_BASIS, "a.py\toeffentlich", "s.py\tprivat")},
                     {ZU: takt.unter(ZU_BASIS, "c.py\tprivat", "m.py\tprivat"), "model/platforms.yaml": "a: 2\n"}, grund="sperrliste")

    def test_eingeschmuggelte_zeile_ist_merge_baum_falsch(self):
        story, ordner, alt, _, patch = self.lauf({ZU: takt.unter(ZU_BASIS, "a.py\toeffentlich", "s.py\tprivat")},
                                                 {ZU: takt.unter(ZU_BASIS, "a.py\toeffentlich", "m.py\tprivat")})
        echt = integration.einarbeitbar

        def geschmuggelt(baum, haupt=None):
            ergebnis = echt(baum, haupt)
            blob = integration._blob_schreiben(ordner, (ZU_BASIS + "fremd.py\toeffentlich\n").encode())
            return {**ergebnis, "baum": integration._baum_mit(ordner, ergebnis["baum"], {ZU: ("100644", blob)})}
        with patch, mock.patch.object(integration, "einarbeitbar", side_effect=geschmuggelt):
            self.assertEqual(self.ok(self.schritt(story))["grund"], "merge_baum_falsch")
        self.assertEqual((self.kopf(ordner), self.git(ordner, "status", "--porcelain")), (alt, ""))


class Manifest(Oeffentlich):
    def test_zeile_mit_datei_unter_oeffentlich_wird_eingearbeitet(self):
        ordner = self.eingearbeitet({ERSATZ: "s\n", MANIFEST: takt.manifest(ERSATZ)}, {MANIFEST: takt.manifest("plattformen/m.py")})
        self.assertEqual(self.lesen(ordner, MANIFEST), takt.manifest("plattformen/m.py", ERSATZ))

    def test_pfad_mit_doppelpunkt_geht_zurueck(self):
        self.zurueck({"plattformen/s.py": "s\n", MANIFEST: takt.manifest("oeffentlich/../plattformen/s.py")},
                     {MANIFEST: takt.manifest("plattformen/m.py")})

    def test_zeile_ohne_datei_im_stand_der_story_geht_zurueck(self):
        self.zurueck({MANIFEST: takt.manifest(ERSATZ)}, {MANIFEST: takt.manifest("plattformen/m.py")})

    def test_zeile_unter_model_geht_zurueck(self):
        self.zurueck({"model/x.yaml": "a: 1\n", MANIFEST: takt.manifest("model/x.yaml")}, {MANIFEST: takt.manifest("plattformen/m.py")})


class OhneGit(FirmaTest):
    def test_muster_lehnt_doppelpunkt_auch_mit_vorhandener_datei_ab(self):
        basis = takt.MANIFEST_BASIS.encode()
        for zeile in ("oeffentlich/../plattformen/a.py", "oeffentlich/ersatz/a..md", "oeffentlich//a.md", "oeffentlich/ersatz/", "xoeffentlich/a.md",
                      "model/x.yaml"):
            with self.subTest(zeile=zeile):
                self.assertIsNone(integration._manifest_rechnen(basis, basis + zeile.encode() + b"\n", basis, vorhanden={zeile}))

    def test_ohne_datei_keine_zeile(self):
        basis = takt.MANIFEST_BASIS.encode()
        story = basis + ERSATZ.encode() + b"\n"
        self.assertEqual(integration._manifest_rechnen(basis, story, basis, vorhanden={ERSATZ}), story)
        self.assertIsNone(integration._manifest_rechnen(basis, story, basis))

    def test_listen_und_muster_sind_fest(self):
        self.assertEqual(integration.OEFFENTLICH_DATEIEN, (ZU, NEU))
        self.assertEqual(len(integration.MANIFEST_MUSTER), 3)
        self.assertEqual(integration.TEXT_DATEIEN, (takt.SCH, takt.OFFEN))
