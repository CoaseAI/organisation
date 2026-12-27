"""S-719 (E7-h, F-189): Das Feld `sperre_einspielen` am Release und sein Hinweis in `firma lage`.

Das Feld ist ja genau dann, wenn `einspielen --vollmacht` den berichteten Stand verweigert (`vollmacht_ausnahme:*`, nach S-709 auch
`vollmacht_schluessel_geschuetzt`); es ruft dieselbe Funktion wie das Einspielen (`vollmacht.einspielen_sperre`). Gegen ein echtes Git-Repo mit den echten
Dateien des Produkts (`test_vollmacht_weg.EinspielGeruest`); jeder Stand trägt genau einen Auslöser, so hängt kein Test von der Reihenfolge der Prüfung ab.
Die gesperrten Dateien `model/policies/*` ändern die Tests nur im temporären Repo."""
import contextlib
import io
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER

import backlog
import cli
import dashboard
import einspielen
import einspielsperre
import kern
import sicherung
import vollmacht
import zustimmung
import test_vollmacht_weg  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal

PLATFORMS = test_vollmacht_weg.EinspielGeruest.PLATFORMS
HINWEIS = "Einspielen nur durch den Gründer"
ETAPPEN_KOPF = "## Etappen laufender Planungen (E7-a)"
DATEI = "model/platforms.yaml"
# Je Fall genau eine Änderung gegen den alten Stand und der erwartete Grund (code, datei, schluessel); None: das Feld ist nein.
STAENDE = {
    "vollmacht_architekt": ({DATEI: PLATFORMS.replace("aktiv: true", "aktiv: false")}, ("vollmacht_ausnahme:a", DATEI, "vollmacht_architekt")),
    "unumstoesslich": ({"model/policies/unumstoesslich.yaml": "y\n"}, ("vollmacht_ausnahme:b", "model/policies/unumstoesslich.yaml", None)),
    "budgetdeckel": ({DATEI: PLATFORMS.replace("steuer_deckel: 1", "steuer_deckel: 2")}, ("vollmacht_ausnahme:e", DATEI, "steuer_deckel")),
    "handlung_weg": ({"plattformen/handlung_weg.py": "# anders\n"}, ("vollmacht_ausnahme:a", "plattformen/handlung_weg.py", None)),
    "frei": ({"docs/a.md": "x\n", "decisions/b.md": "x\n", "CHANGELOG.md": "x\n", DATEI: PLATFORMS.replace("anderes: 1", "anderes: 2")}, None),
    "s709": ({DATEI: PLATFORMS + "fachreviews: []\n"}, ("vollmacht_schluessel_geschuetzt", DATEI, "fachreviews")),
    "codedatei": ({"plattformen/dashboard.py": "# anders\n"}, ("vollmacht_ausnahme:a", "plattformen/dashboard.py", None)),
}
AUSLOESER = ("vollmacht_architekt", "unumstoesslich", "budgetdeckel", "handlung_weg")


def hinweis_text(story, grund):
    """Der Hinweis, wie `firma lage` ihn zeigen soll, unabhängig von `einspielsperre.hinweis` gebaut."""
    code, datei, schluessel = grund
    return f"{HINWEIS} ({story}: " + ", ".join(t for t in (code, datei, schluessel) if t) + ")"


class SperreTest(test_vollmacht_weg.EinspielGeruest):
    """Eine laufende Planung PL-1 mit Ziel Z-1 und Feature F-1 in Etappe 1; die Stories legt jeder Test selbst an."""

    def setUp(self):
        super().setUp()
        ts = kern.jetzt_iso()
        with kern.transaktion() as db:
            db.execute("INSERT INTO planungen (id, status, etappen, aktive_etappe, gestartet_von, erstellt, geaendert) "
                       "VALUES ('PL-1', 'freigegeben', 1, 1, 'gruender', ?, ?)", (ts, ts))
            self.eintrag(db, "Z-1", "ziel", None, "", "bereit")
            db.execute("INSERT INTO planung_ziele (ziel, planung) VALUES ('Z-1', 'PL-1')")
            self.eintrag(db, "F-1", "feature", "Z-1", "1", "bereit")

    def eintrag(self, db, kennung, ebene, parent, etappe, status, was="x"):
        ts = kern.jetzt_iso()
        db.execute("INSERT INTO eintraege (id, ebene, parent, fuer_wen, was, wozu, konsequenz, qualitaet, etappe, status, ersteller, erstellt, geaendert) "
                   "VALUES (?, ?, ?, 'x', ?, 'x', 'x', 'x', ?, ?, 'x', ?, ?)", (kennung, ebene, parent, was, etappe, status, ts, ts))

    def story(self, kennung, commit, release=True, fertig=1, status="in_arbeit", was="x"):
        """Story unter F-1 mit berichtetem Stand `commit` im Produkt organisation (Runde 1); `release`: Kennzeichen in `release_kennzeichen`."""
        ts = kern.jetzt_iso()
        with kern.transaktion() as db:
            self.eintrag(db, kennung, "story", "F-1", "1", status, was)
            db.execute("UPDATE eintraege SET bericht_fertig = ? WHERE id = ?", (fertig, kennung))
            db.execute("INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) VALUES (?, 1, 'organisation', ?, 'R-1', ?)",
                       (kennung, commit, ts))
            if release:
                db.execute("INSERT INTO release_kennzeichen (eintrag, von, ts) VALUES (?, 'einheit-a-po', ?)", (kennung, ts))

    def festhalten(self, story, commit):
        """Wie beim fertigen Bericht: `vor_bericht` außerhalb, `festhalten` in der Transaktion; liefert das gespeicherte Feld."""
        with mock.patch.object(einspielsperre, "_geruest", return_value=self.repo):
            vorab = einspielsperre.vor_bericht(story, [{"produkt": "organisation", "commit": commit}])
        with kern.transaktion() as db:
            einspielsperre.festhalten(db, story, vorab)
        with kern.lesen() as db:
            return einspielsperre.feld(db, story)

    def einspielen_weigerung(self, neu):
        """(Code, Daten) der Weigerung von `einspielen --vollmacht` für den Stand `neu`, ("", {}) wenn es ihn nimmt."""
        def pruefen():
            with mock.patch.object(kern, "geruest", return_value=self.repo):
                try:
                    einspielen.vollmacht_stand_pruefen(neu)
                except kern.Verweigert as fehler:
                    return fehler.grund, fehler.daten
            return "", {}
        with self.wirksam("E16-09"):
            return self.im_weg("einspielen", pruefen)

    def lage(self):
        aus = io.StringIO()
        with mock.patch.object(einspielsperre, "_geruest", return_value=self.repo), contextlib.redirect_stdout(aus):
            self.assertEqual(cli.lage(None), 0)
        return aus.getvalue()

    def zeile(self):
        """Die Teile der Zeile „PL-1 Etappe 1“ im Abschnitt E7-a von `firma lage`."""
        text = self.lage()
        self.assertIn(ETAPPEN_KOPF, text)
        abschnitt = text.split(ETAPPEN_KOPF, 1)[1].split("\n## ", 1)[0]
        zeilen = [z[2:].split(" · ") for z in abschnitt.splitlines() if z.startswith("- PL-1 Etappe 1")]
        self.assertEqual(len(zeilen), 1, abschnitt)
        return zeilen[0]

    def gesperrt_mit_grund(self, fall, story="S-1"):
        """k1 (a) und Klarstellung: Feld ja mit Grund, Hinweis samt Grund in der Zeile des Release."""
        aenderungen, grund = STAENDE[fall]
        neu = self.neuer_stand(aenderungen)
        self.story(story, neu)
        code, datei, schluessel = grund
        self.assertEqual(self.festhalten(story, neu), {"commit": neu, "sperre": True, "grund": {"code": code, "datei": datei, "schluessel": schluessel}})
        self.assertEqual(self.zeile(), ["PL-1 Etappe 1", "Stories abgenommen 0 von 1", "Abschlusskriterien 0 von 0", hinweis_text(story, grund)])
        return neu


class S719Ausloeser(SperreTest):
    """k1 (a): je Auslöser ein Test, zusammen 4."""

    def test_s719_a_vollmacht_architekt(self):
        self.gesperrt_mit_grund("vollmacht_architekt")

    def test_s719_a_unumstoesslich(self):
        self.gesperrt_mit_grund("unumstoesslich")

    def test_s719_a_budgetdeckel(self):
        self.gesperrt_mit_grund("budgetdeckel")

    def test_s719_a_bindung_handlung_weg(self):
        self.gesperrt_mit_grund("handlung_weg")


class S719Frei(SperreTest):
    def test_s719_b_stand_ohne_ausloeser_feld_nein_ohne_hinweis(self):
        """k1 (b): nur Doku und ein freier oberster Schlüssel, auch kein Schlüssel aus S-709."""
        aenderungen, grund = STAENDE["frei"]
        self.assertIsNone(grund)
        self.assertNotIn("anderes", vollmacht.STAND_SCHLUESSEL)
        neu = self.neuer_stand(aenderungen)
        self.story("S-1", neu)
        self.assertEqual(self.festhalten("S-1", neu), {"commit": neu, "sperre": False, "grund": None})
        zeile = self.zeile()
        self.assertEqual(zeile, ["PL-1 Etappe 1", "Stories abgenommen 0 von 1", "Abschlusskriterien 0 von 0"])
        self.assertNotIn(HINWEIS, " · ".join(zeile))


class S719GleichEinspielen(SperreTest):
    def test_s719_c_feld_ja_genau_dann_wenn_einspielen_verweigert(self):
        """k1 (c): für jeden der 5 Stände aus (a) und (b) dasselbe Urteil, derselbe Code und dieselben Angaben wie `einspielen --vollmacht`."""
        faelle = (*AUSLOESER, "frei")
        self.assertEqual(len(faelle), 5)
        for fall in faelle:
            with self.subTest(fall=fall):
                aenderungen, grund = STAENDE[fall]
                neu = self.neuer_stand(aenderungen)
                with mock.patch.object(einspielsperre, "_geruest", return_value=self.repo):
                    feld = einspielsperre.sperre(neu)
                code, daten = self.einspielen_weigerung(neu)
                self.assertEqual(feld["sperre"], code.startswith("vollmacht_ausnahme"))
                self.assertEqual(feld["sperre"], grund is not None)
                if feld["sperre"]:
                    self.assertEqual((feld["grund"]["code"], feld["grund"]["datei"], feld["grund"]["schluessel"]),
                                     (code, daten.get("datei"), daten.get("schluessel")))
                else:
                    self.assertEqual((code, feld["grund"]), ("", None))


class S719Entfaellt(SperreTest):
    def test_s719_d_laufender_stand_ohne_abweichung_kein_hinweis_mehr(self):
        """k1 (d): `lage` rechnet bei jedem Aufruf neu. Steht das Gerüst auf dem berichteten Stand, entfällt der Hinweis; das gespeicherte Feld bleibt ja."""
        neu = self.gesperrt_mit_grund("handlung_weg")
        self.git("checkout", "-q", "--detach", neu)  # der laufende Stand der Firma ist jetzt der berichtete
        self.assertEqual(self.zeile(), ["PL-1 Etappe 1", "Stories abgenommen 0 von 1", "Abschlusskriterien 0 von 0"])
        with kern.lesen() as db:
            self.assertTrue(einspielsperre.feld(db, "S-1")["sperre"], "lage liest nicht nur den gespeicherten Wert")


class S719Klarstellung(SperreTest):
    def test_s719_s709_geschuetzter_schluessel_feld_ja_hinweis_und_weigerung(self):
        """Klarstellung zu S-709: Ein Stand, der nur einen geschützten Schlüssel ändert: Feld ja, Hinweis in `lage`, beim Einspielen
        `vollmacht_schluessel_geschuetzt`."""
        self.assertIn("fachreviews", vollmacht.STAND_SCHLUESSEL)
        neu = self.gesperrt_mit_grund("s709")
        code, daten = self.einspielen_weigerung(neu)
        self.assertEqual((code, daten.get("datei"), daten.get("schluessel")), ("vollmacht_schluessel_geschuetzt", DATEI, "fachreviews"))

    def test_s719_grund_an_geaenderter_codedatei(self):
        """Klarstellung: der Grund an einem Stand mit geänderter Codedatei ohne einen der vier Auslöser."""
        aenderungen, _ = STAENDE["codedatei"]
        (datei,) = aenderungen
        self.assertNotIn(datei, (*vollmacht.STAND_DECKEL, "plattformen/handlung_weg.py", vollmacht.STAND_UNUMSTOESSLICH, DATEI))
        neu = self.gesperrt_mit_grund("codedatei")
        code, daten = self.einspielen_weigerung(neu)
        self.assertEqual((code, daten.get("datei")), ("vollmacht_ausnahme:a", datei))

    def test_s719_jede_gesperrte_release_story_hat_ihren_hinweis(self):
        """Mehrere Release-Stories in einer Etappe: Jede gesperrte bekommt ihren eigenen Hinweis, eine freie keinen."""
        gesperrt = self.neuer_stand(STAENDE["handlung_weg"][0])
        frei = self.neuer_stand(STAENDE["frei"][0])
        code = self.neuer_stand(STAENDE["codedatei"][0])
        self.story("S-1", gesperrt)
        self.story("S-2", frei)
        self.story("S-3", code)
        self.assertEqual(self.zeile()[3:], [hinweis_text("S-1", STAENDE["handlung_weg"][1]), hinweis_text("S-3", STAENDE["codedatei"][1])])


class S719Grenzen(SperreTest):
    def test_s719_release_nur_aus_kennzeichen_und_nur_mit_fertigem_bericht(self):
        """Release nur aus `release_kennzeichen`, nie aus Text; ohne fertigen Bericht kein Hinweis. Das Kennzeichen am Feature gilt für seine Stories."""
        neu = self.neuer_stand(STAENDE["handlung_weg"][0])
        self.story("S-1", neu, release=False, was="Release E7")
        self.assertIsNone(self.festhalten("S-1", neu))
        self.story("S-2", neu, fertig=0)
        self.assertEqual(len(self.zeile()), 3)
        with kern.transaktion() as db:
            db.execute("INSERT INTO release_kennzeichen (eintrag, von, ts) VALUES ('F-1', 'einheit-a-po', ?)", (kern.jetzt_iso(),))
        self.assertEqual(self.zeile()[3:], [hinweis_text("S-1", STAENDE["handlung_weg"][1])])
        self.assertTrue(self.festhalten("S-1", neu)["sperre"])

    def test_s719_ohne_stand_in_organisation_kein_feld(self):
        neu = self.neuer_stand(STAENDE["handlung_weg"][0])
        self.story("S-1", neu)
        with mock.patch.object(einspielsperre, "_geruest", return_value=self.repo):
            self.assertIsNone(einspielsperre.vor_bericht("S-1", [{"produkt": "coaseai", "commit": neu}]))
            self.assertIsNone(einspielsperre.vor_bericht("S-1", []))
        with kern.lesen() as db:
            self.assertIsNone(einspielsperre.feld(db, "S-1"))

    def test_s719_unbestimmbarer_stand_ist_gesperrt(self):
        """Fail-closed wie beim Einspielen: Ein Commit, den es weder im Gerüst noch im Produkt gibt, ergibt `vollmacht_ausnahme:a` ohne Datei."""
        with mock.patch.object(einspielsperre, "_geruest", return_value=self.repo):
            feld = einspielsperre.sperre("0" * 40)
            self.assertEqual(feld, {"sperre": True, "grund": {"code": "vollmacht_ausnahme:a", "datei": "", "schluessel": None}})
            self.assertEqual(einspielsperre.sperre("kein-commit")["sperre"], True)

    def test_s719_commit_nur_im_produkt_lesend_gelesen(self):
        """Der berichtete Commit liegt nur in `produkte/organisation`: dasselbe Feld wie im Gerüst, und weder Gerüst noch Produkt ändern sich."""
        self.assertEqual(einspielsperre.PRODUKT, zustimmung.ORG_PRODUKT)
        produkt = self.home / "produkte" / "organisation"
        produkt.parent.mkdir(parents=True, exist_ok=True)
        sicherung.git("clone", "-q", "--no-hardlinks", str(self.repo), str(produkt))

        def git(*argumente):
            return sicherung.git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *argumente,
                                 ordner=produkt).stdout.strip()
        for fall in ("handlung_weg", "frei"):
            with self.subTest(fall=fall):
                git("checkout", "-q", "--detach", self.alt)
                for pfad, text in STAENDE[fall][0].items():
                    ziel = produkt / pfad
                    ziel.parent.mkdir(parents=True, exist_ok=True)
                    ziel.write_text(text, encoding="utf-8")
                git("add", "-A")
                git("commit", "-q", "-m", "produkt")
                commit = git("rev-parse", "HEAD")
                kopf = self.git("rev-parse", "HEAD")
                with mock.patch.object(einspielsperre, "_geruest", return_value=self.repo):
                    self.assertFalse(einspielsperre._vorhanden(self.repo, commit), "der Commit steht nicht im Gerüst")
                    feld = einspielsperre.sperre(commit)
                    im_geruest = einspielsperre.sperre(self.neuer_stand(STAENDE[fall][0]))
                self.assertEqual(feld, im_geruest)
                grund = STAENDE[fall][1]
                self.assertEqual(feld["sperre"], grund is not None)
                if grund:
                    self.assertEqual((feld["grund"]["code"], feld["grund"]["datei"], feld["grund"]["schluessel"]), grund)
                self.assertEqual((self.git("rev-parse", "HEAD"), git("rev-parse", "HEAD")), (kopf, commit))
                self.assertFalse(einspielsperre._vorhanden(self.repo, commit), "nichts wurde ins Gerüst geholt")


class S719Kern(SperreTest):
    def test_s719_kern_ohne_auftrag_einspielen_unveraendert(self):
        """Der Kern ist abgespalten: ohne Vollmacht bleibt `einspielen_pruefen` wirkungslos, `einspielen_sperre` verweigert denselben Stand."""
        alt_text, neu_text = PLATFORMS, PLATFORMS.replace("aktiv: true", "aktiv: false")
        self.assertIsNone(vollmacht.auftrag())
        self.assertIsNone(vollmacht.einspielen_pruefen(lambda p: alt_text, lambda p: neu_text, [DATEI]))
        with self.assertRaises(kern.Verweigert) as fehler:
            vollmacht.einspielen_sperre(lambda p: alt_text, lambda p: neu_text, [DATEI])
        self.assertEqual((fehler.exception.grund, fehler.exception.daten["schluessel"]), ("vollmacht_ausnahme:a", "vollmacht_architekt"))
        self.assertIsNone(vollmacht.einspielen_sperre(lambda p: alt_text, lambda p: alt_text, []))
        with self.assertRaises(kern.Verweigert) as fehler:
            vollmacht.einspielen_sperre(lambda p: None, lambda p: None, None)
        self.assertEqual((fehler.exception.grund, fehler.exception.daten.get("stand")), ("vollmacht_ausnahme:a", "aenderungen_unbestimmbar"))

    def test_s719_feld_beim_fertigen_bericht_auf_beiden_wegen(self):
        """Die Plattform setzt das Feld beim fertigen Bericht, auf beiden Wegen: git vor der Transaktion, das Schreiben in ihr."""
        for datei, funktion, schreiben in (("backlog.py", "def bericht_abgeben(", "einspielsperre.festhalten(db, eintrag_id, sperre_vorab)"),
                                           ("messlauf.py", "def bericht_nach_vollmessung(", "einspielsperre.festhalten(db, story, sperre_vorab)")):
            with self.subTest(datei=datei):
                text = (PLATTFORMEN_ORDNER / datei).read_text(encoding="utf-8")
                anfang = text.index(funktion)
                rumpf = text[anfang:text.index("\ndef ", anfang + 1)]
                vorab = rumpf.index("einspielsperre.vor_bericht(")
                self.assertLess(vorab, rumpf.index("with kern.transaktion() as db:"))
                self.assertLess(rumpf.index("with kern.transaktion() as db:"), rumpf.index(schreiben))

    def test_s719_spalte_per_migration_leer_im_bestand(self):
        self.assertIn("078_sperre_einspielen", [name for name, _ in kern.MIGRATIONEN])
        with kern.lesen() as db:
            spalte = {z["name"]: z for z in db.execute("PRAGMA table_info(eintraege)")}["sperre_einspielen"]
            self.assertEqual((spalte["type"], spalte["notnull"], spalte["dflt_value"]), ("TEXT", 1, "''"))
            self.assertIsNone(einspielsperre.feld(db, "F-1"))

    def test_s719_nicht_im_bericht_an_die_grundstruktur(self):
        """Der Bericht an die Grundstruktur (`unternehmen` ohne `lokal`) ruft kein git und zeigt keinen Hinweis."""
        neu = self.neuer_stand(STAENDE["handlung_weg"][0])
        self.story("S-1", neu)
        with mock.patch.object(einspielsperre, "gesperrt", side_effect=AssertionError("git im Bericht")):
            text = dashboard.unternehmen()
        self.assertNotIn(HINWEIS, text)


class S719Befund(SperreTest):
    """Nachbesserung (Befund 1): `lage` rechnet nur Release-Stories laufender Etappen und nur Stände, die noch nicht eingespielt sind. Das Feld selbst und
    `sperre` bleiben, wie sie sind (k1 c)."""

    def test_s719_befund_eingespielter_release_ohne_hinweis_nach_weiterem_einspielen(self):
        """Szenario des Befunds: S-1 wird eingespielt (HEAD = c1), danach S-2 derselben Etappe mit geänderter Codedatei (HEAD = c2, Nachfahr von c1).
        Die Zeile zeigt für S-1 keinen Hinweis; das Einspielen von c1 wäre ein Rückschritt, und `sperre` verweigert ihn weiter."""
        c1 = self.neuer_stand(STAENDE["handlung_weg"][0])
        self.story("S-1", c1, status="abgenommen")
        self.git("checkout", "-q", "--detach", c1)  # S-1 ist eingespielt
        self.schreiben("plattformen/dashboard.py", "# anders\n")
        c2 = self.commit()  # S-2 ist eingespielt, HEAD rückt weiter
        self.story("S-2", c2)
        self.assertEqual(self.git("rev-parse", "HEAD"), c2)
        self.assertEqual(self.zeile(), ["PL-1 Etappe 1", "Stories abgenommen 1 von 2", "Abschlusskriterien 0 von 0"])
        with mock.patch.object(einspielsperre, "_geruest", return_value=self.repo):
            self.assertEqual(einspielsperre.sperre(c1), {"sperre": True, "grund": {"code": "vollmacht_ausnahme:a", "datei": "plattformen/dashboard.py",
                                                                                 "schluessel": None}}, "das Feld rechnet weiter wie das Einspielen")

    def test_s719_befund_eingespielt_laut_kette_zurueckgerollt_mit_hinweis(self):
        """Befund 2 der Kriterienprüfung 05.12. (ersetzt den umgedrehten Test `…_eingespielt_laut_kette_ohne_hinweis`): Das Gerüst stand laut Kette auf c1
        (`sicherung.update`), steht nach dem Rückweg aber auf einem Stand, der c1 nicht enthält. Das Feld ist ja, `einspielen --vollmacht` verweigert c1,
        also zeigt `lage` auch für S-1 den Hinweis samt Grund (k1 a, c; (d) erlaubt das Entfallen nur, wenn die Abweichung entfällt). Ein noch nicht
        eingespielter Stand derselben Etappe behält seinen Hinweis."""
        c1 = self.neuer_stand(STAENDE["handlung_weg"][0])
        andere = self.neuer_stand(STAENDE["frei"][0])
        offen = self.neuer_stand(STAENDE["codedatei"][0])
        self.story("S-1", c1, status="abgenommen")
        self.assertTrue(self.festhalten("S-1", c1)["sperre"])
        self.story("S-2", offen)
        with kern.transaktion() as db:
            kern.nachweis("sicherung.update", {"alt": self.alt, "neu": c1}, db=db)
            kern.nachweis("sicherung.update", {"alt": c1, "neu": andere}, db=db)  # der Rückweg
        self.git("checkout", "-q", "--detach", andere)
        with mock.patch.object(einspielsperre, "_geruest", return_value=self.repo):
            self.assertFalse(einspielsperre.im_laufenden_stand(c1), "c1 ist kein Vorfahr des laufenden Stands")
            self.assertTrue(einspielsperre.sperre(c1)["sperre"])
        code, daten = self.einspielen_weigerung(c1)
        self.assertEqual((code, daten.get("datei")), ("vollmacht_ausnahme:a", "plattformen/handlung_weg.py"), "das Einspielen verweigert c1 weiter")
        with kern.lesen() as db:
            self.assertTrue(einspielsperre.feld(db, "S-1")["sperre"])
        self.assertEqual(self.zeile()[3:], [hinweis_text("S-1", STAENDE["handlung_weg"][1]), hinweis_text("S-2", STAENDE["codedatei"][1])])

    def test_s719_befund_historie_ausserhalb_laufender_planungen_ohne_git(self):
        """Release-Stories einer abgeschlossenen Planung: `lage` ruft für sie kein git, schon vor dem Filter der Hinweise."""
        for kennung in ("S-1", "S-2", "S-3"):
            self.story(kennung, self.neuer_stand({"plattformen/dashboard.py": f"# {kennung}\n"}), status="abgenommen")
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET status = 'abgeschlossen' WHERE id = 'PL-1'")
        with mock.patch.object(einspielsperre, "_git", wraps=einspielsperre._git) as git:
            text = self.lage()
        self.assertEqual(git.call_count, 0)
        self.assertNotIn(HINWEIS, text)
        with kern.lesen() as db:
            self.assertEqual(dashboard.release_der_etappen(db), {})

    def test_s719_befund_git_je_lage_nur_fuer_laufende_etappen(self):
        """Die Auswahl vor git: nur Release-Stories in Etappe 1 bis `etappen` einer laufenden Planung, je Story ihre Etappe."""
        ts = kern.jetzt_iso()
        with kern.transaktion() as db:
            db.execute("INSERT INTO planungen (id, status, etappen, aktive_etappe, gestartet_von, erstellt, geaendert) "
                       "VALUES ('PL-0', 'abgeschlossen', 1, 1, 'gruender', ?, ?)", (ts, ts))
            self.eintrag(db, "Z-0", "ziel", None, "", "bereit")
            db.execute("INSERT INTO planung_ziele (ziel, planung) VALUES ('Z-0', 'PL-0')")
            self.eintrag(db, "F-0", "feature", "Z-0", "1", "bereit")
            self.eintrag(db, "S-0", "story", "F-0", "1", "abgenommen")
            db.execute("INSERT INTO release_kennzeichen (eintrag, von, ts) VALUES ('S-0', 'einheit-a-po', ?)", (ts,))
        self.story("S-1", self.neuer_stand(STAENDE["handlung_weg"][0]))
        self.story("S-2", self.neuer_stand(STAENDE["frei"][0]), release=False)
        with kern.lesen() as db:
            self.assertEqual(dashboard.release_der_etappen(db), {"S-1": ("PL-1", 1)})
        with mock.patch.object(einspielsperre, "gesperrt", wraps=einspielsperre.gesperrt) as gesperrt:
            self.assertEqual(self.zeile()[3:], [hinweis_text("S-1", STAENDE["handlung_weg"][1])])
        self.assertEqual(sorted(gesperrt.call_args.args[0]), ["S-1"])


class S719BefundKennzeichen(SperreTest):
    """Nachbesserung (Befund 1 der zweiten Prüfung): Kommt das Release-Kennzeichen erst nach dem fertigen Bericht, setzt `release_kennzeichnen` das Feld. Sonst
    zeigte `lage` den Hinweis, während das Feld fehlt (k1 a und c: Feld ja genau dann, wenn …)."""

    def zuordnen(self):
        """F-1 in Einheit A, damit der E-PO `einheit-a-po` kennzeichnen darf; die Stories im Team A1."""
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET einheit = 'A' WHERE id = 'F-1'")
            db.execute("UPDATE eintraege SET einheit = 'A', team = 'A1' WHERE ebene = 'story'")

    def kennzeichnen(self, eintrag, agent="einheit-a-po"):
        with mock.patch.object(einspielsperre, "_geruest", return_value=self.repo), self.als(agent):
            return backlog.release_kennzeichnen(eintrag, True)

    def berichtet_ohne_kennzeichen(self, fall, story="S-1"):
        neu = self.neuer_stand(STAENDE[fall][0])
        self.story(story, neu, release=False)
        self.assertIsNone(self.festhalten(story, neu), "ohne Kennzeichen kein Feld beim fertigen Bericht")
        return neu

    def gespeichert(self, story):
        with kern.lesen() as db:
            return einspielsperre.feld(db, story)

    def test_s719_befund_kennzeichen_am_feature_nach_bericht_setzt_feld(self):
        """Szenario des Befunds: S-1 berichtet fertig mit geänderter `handlung_weg.py`, danach das Kennzeichen an F-1. Das Feld ist ja mit dem Grund aus
        `lage`, ohne einen zweiten fertigen Bericht."""
        neu = self.berichtet_ohne_kennzeichen("handlung_weg")
        self.zuordnen()
        self.ok(self.kennzeichnen("F-1"))
        code, datei, schluessel = STAENDE["handlung_weg"][1]
        self.assertEqual(self.gespeichert("S-1"), {"commit": neu, "sperre": True, "grund": {"code": code, "datei": datei, "schluessel": schluessel}})
        self.assertEqual(self.zeile()[3:], [hinweis_text("S-1", STAENDE["handlung_weg"][1])])

    def test_s719_befund_kennzeichen_an_der_story_nach_bericht_setzt_feld(self):
        """Dasselbe mit dem Kennzeichen an der Story, durch den T-PO; der freie Stand bekommt Feld nein und keinen Hinweis (k1 b)."""
        gesperrt = self.berichtet_ohne_kennzeichen("codedatei")
        frei = self.berichtet_ohne_kennzeichen("frei", story="S-2")
        self.zuordnen()
        self.ok(self.kennzeichnen("S-1", agent="a1-po"))
        self.ok(self.kennzeichnen("S-2", agent="a1-po"))
        code, datei, schluessel = STAENDE["codedatei"][1]
        self.assertEqual(self.gespeichert("S-1"), {"commit": gesperrt, "sperre": True, "grund": {"code": code, "datei": datei, "schluessel": schluessel}})
        self.assertEqual(self.gespeichert("S-2"), {"commit": frei, "sperre": False, "grund": None})
        self.assertEqual(self.zeile()[3:], [hinweis_text("S-1", STAENDE["codedatei"][1])])

    def test_s719_befund_ohne_fertigen_bericht_oder_bei_weigerung_kein_feld(self):
        """Nur schon berichtete Stories bekommen das Feld; eine verweigerte Kennzeichnung (T-UT) schreibt nichts, ein vorhandenes Feld bleibt."""
        self.story("S-1", self.neuer_stand(STAENDE["handlung_weg"][0]), release=False, fertig=0)
        neu = self.berichtet_ohne_kennzeichen("unumstoesslich", story="S-2")
        self.zuordnen()
        self.nein(self.kennzeichnen("S-2", agent="a1-autor-1"), "release_nur_po")
        self.assertIsNone(self.gespeichert("S-2"))
        self.ok(self.kennzeichnen("F-1"))
        self.assertIsNone(self.gespeichert("S-1"), "ohne fertigen Bericht kein Feld")
        vorher = self.gespeichert("S-2")
        self.assertEqual((vorher["commit"], vorher["sperre"], vorher["grund"]["code"]), (neu, True, "vollmacht_ausnahme:b"))
        with mock.patch.object(einspielsperre, "sperre", side_effect=AssertionError("kein git für ein Feld zum selben Commit")):
            self.ok(self.kennzeichnen("F-1"))
        self.assertEqual(self.gespeichert("S-2"), vorher)
