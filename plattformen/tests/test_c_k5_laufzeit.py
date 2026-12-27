"""Z-40 k5, S-594 (ON-k10; R-15 Teil C-E2, R-36, NZ-5): Werkzeug-Schritt nach zwei gleichen Verweigerungen und das Auspacken von Archiven.

Dateiname in test_[a-j]*.py (Suite org-plattform)."""
import hashlib
import io
import json
import stat
import tarfile
import zipfile
from unittest import mock

import test_aussen
from hilfe import FirmaTest
from test_launcher import LauferTest

import archiv
import ausfuehrbarkeit
import aussen
import backlog
import kern
import laufzeit_werkzeug
import takt

CP = [{"tool_name": "Bash", "tool_input": {"command": "cp geheim.txt ziel.txt"}}]
RM = [{"tool_name": "Bash", "tool_input": {"command": "rm geheim.txt"}}]
NETZ = [{"tool_name": "WebFetch", "tool_input": {}}]
UT = "a1-autor-1"


class Laufzeit(FirmaTest):
    def setUp(self):
        super().setUp()
        self.story, self.lauf = self.story_bereit(), 0

    def verweigert(self, denials=CP, agent=UT, story=None):
        """Ein gebuchter Lauf mit Verweigerungen, wie ihn der Launcher bucht und meldet."""
        self.lauf += 1
        run, story = f"L-{900 + self.lauf}", story or self.story
        self.lauf_buchen(run=run, agent=agent, story=story)
        self.ok(ausfuehrbarkeit.befund_melden(run, story, ausfuehrbarkeit.verweigerte(denials)))

    def durchgang(self):
        with kern.im_kontext(kern.plattform_kontext("takt")):
            return laufzeit_werkzeug.durchgang(kern.modell())

    def schritte(self):
        with kern.lesen() as db:
            return [tuple(z) for z in db.execute("SELECT id, art, bezug, status, von, wirkung, bediener FROM aussenschritte ORDER BY rowid")]

    def eintrag(self):
        with kern.lesen() as db:
            return db.execute("SELECT * FROM eintraege WHERE id = ?", (self.story,)).fetchone()

    def im_takt(self):
        arbeit, uebersprungen = takt.faellige_arbeit()
        return [a["agent"] for a in arbeit if a["gegenstand"] == self.story], [u["grund"] for u in uebersprungen if u["gegenstand"] == self.story]


class Werkzeug(Laufzeit):
    def test_werkzeug_nach_zwei_verweigerungen(self):
        self.verweigert()
        self.verweigert()
        self.assertEqual(self.durchgang(), [(self.story, "datei_kopieren", "AS-1")])
        self.assertEqual(self.schritte(), [("AS-1", "werkzeug", self.story, "anfrage", "takt", "keine", "gruender")])
        self.assertEqual(self.letzter("aussen.werkzeug_intern")["daten"]["bezug"], self.story)
        self.assertNotIn("geheim.txt", kern.nachweis_pfad().read_text(encoding="utf-8"))
        self.assertEqual(self.durchgang(), [], "einmal")
        # Ab da keine Runde: Der Takt vergibt die Story nicht, und ziehen verweigert.
        geweckt, gruende = self.im_takt()
        self.assertEqual(geweckt, [])
        self.assertIn("aussenschritt", gruende)
        with self.als(UT):
            self.nein(backlog.ziehen(self.story), "aussenschritt_offen")
        with self.als(None):
            self.ok(aussen.abschliessen_mensch("gruender", "AS-1", notiz="kopiert"))
        with kern.lesen() as db:
            an = [z[0] for z in db.execute("SELECT an FROM nachrichten WHERE von = 'plattform' OR inhalt LIKE '%AS-1%' ORDER BY rowid")]
        self.assertIn("einheit-a-po", an)
        self.assertNotIn("takt", an)
        self.assertEqual(self.durchgang(), [], "nach dem Abschluss zählen nur neue Verweigerungen")
        with self.als(UT):
            self.ok(backlog.ziehen(self.story))

    def test_laufende_story_verliert_keine_runde(self):
        """S-468 (H-37, E1 des Gründers 03.12.): geänderte Testerwartung. Die Rückgabe neben dem offenen werkzeug-Schritt (Art sonstiges, kein belegtes Hindernis)
        zählt jetzt als Runde; bis S-468 stand sie als Wartezeit in `warte_rueckgaben`."""
        with self.als(UT):
            self.ok(backlog.ziehen(self.story))
        self.verweigert()
        self.verweigert()
        self.durchgang()
        vorher = self.eintrag()["runde"]
        gezaehlt = backlog.gezaehlte_runden(self.eintrag())
        with self.als(UT):
            self.ok(backlog.zurueckgeben(self.story, "geht nicht"))
        self.assertEqual((self.eintrag()["runde"], self.eintrag()["warte_rueckgaben"]), (vorher + 1, 0), "S-468: keine Wartezeit mehr in der Spalte")
        self.assertEqual(backlog.gezaehlte_runden(self.eintrag()), gezaehlt + 1, "S-468 (H-37): die Rückgabe im Warten zählt gegen die Rundengrenze")

    def test_eine_verweigerung_kein_werkzeug(self):
        self.verweigert()
        self.assertEqual(self.durchgang(), [])
        self.verweigert(NETZ)  # eine andere Fähigkeit zählt nicht dazu
        self.assertEqual(self.durchgang(), [])
        self.verweigert(agent="a1-po")  # kein Lauf der Umsetzung
        self.assertEqual(self.durchgang(), [])
        self.assertEqual(self.schritte(), [])
        self.assertNotIn("aussenschritt", self.im_takt()[1])
        self.verweigert(agent="a1-autor-2")  # dieselbe Story, dieselbe Fähigkeit, ein anderer T-UT
        self.assertEqual(len(self.durchgang()), 1)

    def test_zwei_verweigerungen_an_zwei_stories(self):
        self.verweigert()
        self.verweigert(story=self.story_bereit())
        self.assertEqual(self.durchgang(), [])

    def test_nach_abschluss_zaehlen_zwei_neue_nach_ablehnung_keine(self):
        self.verweigert()
        self.verweigert()
        self.durchgang()
        with self.als(None):
            self.ok(aussen.abschliessen_mensch("gruender", "AS-1", notiz="kopiert"))
        self.verweigert()
        self.assertEqual(self.durchgang(), [])
        self.verweigert()
        self.assertEqual(self.durchgang(), [(self.story, "datei_kopieren", "AS-2")])
        with self.als(None):
            self.ok(aussen.ablehnen_mensch("gruender", "AS-2", "geht ohne"))
        for _ in range(3):
            self.verweigert()
        self.assertEqual(self.durchgang(), [])

    def test_ausfuehrbarkeit(self):
        """Der Schritt entsteht nur, wo die Fähigkeit der Rolle nach Profil und Guard wirklich fehlt, kein Ersatzweg besteht und der Plan die Regel trägt."""
        with kern.lesen() as db:
            self.assertEqual([l["art"] for l in ausfuehrbarkeit._faehigkeit_luecken(self.eintrag(), "datei_kopieren", [], kern.modell())], ["recht"])
        self.verweigert(RM)
        self.verweigert(RM)
        self.assertTrue(ausfuehrbarkeit.faehigkeiten()["datei_loeschen"])
        self.assertEqual(self.durchgang(), [], "Ersatzweg")
        self.verweigert()
        self.verweigert()
        with mock.patch.object(ausfuehrbarkeit, "darf_ausfuehren", return_value=True):
            self.assertEqual(self.durchgang(), [], "die Rolle darf es")
        for spalte, wert, zurueck in (("status", "abgeschlossen", "freigegeben"), ("ausfuehrbarkeit", "alt", "pflicht")):
            with kern.transaktion() as db:
                db.execute(f"UPDATE planungen SET {spalte} = ?", (wert,))
            self.assertEqual(self.durchgang(), [], spalte)
            with kern.transaktion() as db:
                db.execute(f"UPDATE planungen SET {spalte} = ?", (zurueck,))
        for faehigkeit in ausfuehrbarkeit.OHNE_AUSWEG:
            with mock.patch.object(laufzeit_werkzeug, "verweigerungen", return_value={faehigkeit: 5}):
                self.assertEqual(self.durchgang(), [], faehigkeit)
        self.assertEqual(self.schritte(), [])
        self.assertEqual(len(self.durchgang()), 1)
        for text in ("cp a b", "shasum a"):  # NZ-5: kein Shell-Muster für Umsetzer kam dazu
            self.assertFalse(ausfuehrbarkeit.darf_ausfuehren(UT, text, kern.modell()), text)

    def test_ein_anderer_t_ut_hat_die_faehigkeit(self):
        """Der Ausweg ist die andere Rolle; ein Schritt sperrte auch sie."""
        self.verweigert()
        self.verweigert()
        with mock.patch.object(ausfuehrbarkeit, "darf_ausfuehren", side_effect=lambda agent, text, m: agent != UT):
            self.assertEqual(self.durchgang(), [])
        self.assertEqual(self.schritte(), [])
        self.assertEqual(len(self.durchgang()), 1)


class ImTakt(LauferTest):
    def test_der_takt_legt_an(self):
        self.budget()
        story = self.story_bereit()
        for run in ("L-901", "L-902"):
            self.lauf_buchen(run=run, story=story, kosten=0.1)
            self.ok(ausfuehrbarkeit.befund_melden(run, story, ["datei_kopieren"]))
        self.ok(takt.einmal())
        self.assertEqual(self.letzter("aussen.werkzeug_intern")["daten"]["bezug"], story)
        with kern.lesen() as db:
            laeufe = db.execute("SELECT COUNT(*) FROM laeufe WHERE story = ?", (story,)).fetchone()[0]
        self.assertEqual(laeufe, 2, "ab der zweiten Verweigerung beginnt kein Lauf an der Story")


def tar(*eintraege, modus="w"):
    """eintraege: (Name, Bytes) oder eine fertige TarInfo."""
    puffer = io.BytesIO()
    with tarfile.open(fileobj=puffer, mode=modus) as t:
        for e in eintraege:
            if isinstance(e, tarfile.TarInfo):
                t.addfile(e)
            else:
                info = tarfile.TarInfo(e[0])
                info.size = len(e[1])
                t.addfile(info, io.BytesIO(e[1]))
    return puffer.getvalue()


def sonder(name, art, ziel=""):
    info = tarfile.TarInfo(name)
    info.type, info.linkname = art, ziel
    return info


def zip_(*eintraege):
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as z:
        for name, inhalt in eintraege:
            z.writestr(name, inhalt)
    return puffer.getvalue()


BAUM = [(f"src/teil{n}.py", f"wert = {n}\n".encode()) for n in range(7)] + [("LIESMICH.md", b"Quellbaum\n")]


class Archiv(test_aussen.AussenTest):
    git, ziel, uebernahmen = (getattr(test_aussen.Uebernehmen, n) for n in ("git", "ziel", "uebernahmen"))

    def setUp(self):
        super().setUp()
        repo = self.home / "produkte" / "web"
        repo.mkdir(parents=True)
        (repo / "alt.txt").write_bytes(b"alt\n")
        self.git(repo, "init", "--quiet", "-b", "main")
        self.git(repo, "add", "-A")
        self.git(repo, *test_aussen.GIT_ICH, "commit", "--quiet", "-m", "Start")
        self.story, self.fence = self.story_gezogen(UT)
        with self.als(UT):
            self.baum = self.home / self.ok(backlog.arbeitsbaum_anlegen(self.story, self.fence, "web"))["ordner"]

    def schritt(self, daten, name="baum.tar"):
        """Ein abgeschlossener Schritt mit dieser Ergebnisdatei; liefert die Kennung."""
        kennung = self.ok(self.anlegen(UT, self.story))["id"]
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", kennung, [self.datei(name, daten)], "Quellbaum"))
        return kennung

    def holen(self, kennung, name="baum.tar", ziel=None, agent=UT, **mehr):
        with self.als(agent):
            return aussen.aussen_uebernehmen(kennung, name, self.story, self.fence, ziel or self.ziel("neu"), **{"auspacken": True, **mehr})

    def im_baum(self, ordner="neu"):
        wurzel = self.baum / ordner
        return {p.relative_to(wurzel).as_posix(): p.read_bytes() for p in wurzel.rglob("*") if p.is_file()}

    def test_archiv_auspacken(self):
        for name, daten in (("a.tar", tar(*BAUM)), ("b.tgz", tar(*BAUM, modus="w:gz")), ("c.tar.xz", tar(*BAUM, modus="w:xz")), ("d.zip", zip_(*BAUM))):
            with self.subTest(name=name):
                ordner = name.split(".")[0]
                antwort = self.ok(self.holen(self.schritt(daten, name), name, self.ziel(ordner)))
                self.assertEqual(self.im_baum(ordner), dict(BAUM))
                self.assertGreater(len(antwort["dateien"]), aussen.ERGEBNIS_MAX_DATEIEN, "die Grenze 5 gilt nicht für den Quellbaum")
                self.assertEqual([d["ziel"] for d in antwort["dateien"]], sorted(self.ziel(ordner, *p.split("/")) for p, _ in BAUM))
                self.assertEqual(stat.S_IMODE((self.baum / ordner / "LIESMICH.md").stat().st_mode), 0o644)
                nachweis = self.letzter("aussen.uebernehmen")["daten"]
                liste = [[d["id"], d["ziel"], d["sha256"]] for d in antwort["dateien"]]
                self.assertEqual((nachweis["ausgepackt"], nachweis["liste_sha256"]),
                                 (len(BAUM), hashlib.sha256(json.dumps(liste, ensure_ascii=False).encode("utf-8")).hexdigest()))
        self.assertEqual(len(self.uebernahmen()), 4 * len(BAUM))

    def test_ohne_auspacken_bleibt_das_archiv_eine_datei(self):
        daten = tar(*BAUM)
        self.ok(self.holen(self.schritt(daten), ziel=self.ziel("neu", "baum.tar"), auspacken=False))
        self.assertEqual(self.im_baum(), {"baum.tar": daten})

    def test_negativ_ausbruch_und_sonderdateien(self):
        gut = ("gut.txt", b"gut")
        faelle = [(tar(gut, (n, b"x")), "archiv_pfad_ausbruch") for n in ("../x", "a/../../x", "/x", ".git/config", "a/.GIT/hooks/x", "a\\x", "c:/x")]
        faelle += [(tar(gut, sonder("l", t, "/etc/hosts")), "archiv_eintrag_unzulaessig") for t in (tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.FIFOTYPE, tarfile.CHRTYPE)]
        link = zipfile.ZipInfo("l")
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        faelle += [(zip_(gut, ("../x", b"x")), "archiv_pfad_ausbruch"), (zip_(gut, (link, b"/etc/hosts")), "archiv_eintrag_unzulaessig"),
                   (tar(gut, ("GUT.txt", b"x")), "archiv_pfad_doppelt"), (tar(gut, ("gut.txt/x", b"x")), "archiv_pfad_doppelt"),
                   (tar(), "archiv_leer"), (b"kein Archiv", "archiv_ungueltig"), (tar(*BAUM)[:700], "archiv_ungueltig"),
                   (tar(gut, (".versteckt", b"x")), "ziel_dateiname"), (tar(gut, ("schluessel.pem", b"x")), "ziel_geheim")]
        for daten, grund in faelle:
            with self.subTest(grund=grund, n=len(daten)):
                self.nein(self.holen(self.schritt(daten)), grund)
        self.assertEqual(self.im_baum(), {})
        self.assertEqual(self.uebernahmen(), [])

    def test_negativ_bombe(self):
        for daten in (tar(("a", b"\0" * 100_000), modus="w:gz"), tar(("a", b"\0" * 600), ("b", b"\0" * 600))):
            with self.assertRaises(kern.Verweigert) as r:
                archiv.auspacken(daten, 1000)
            self.assertEqual(r.exception.grund, "archiv_zu_gross")

    def test_negativ_ziel_geaendert_und_fehler_lassen_alles_wie_vorher(self):
        kennung = self.schritt(tar(("a.txt", b"neu"), ("b.txt", b"neu")))
        (self.baum / "neu").mkdir()
        (self.baum / "neu" / "b.txt").write_bytes(b"eigene Arbeit\n")
        self.nein(self.holen(kennung), "ziel_geaendert")
        self.assertEqual(self.im_baum(), {"b.txt": b"eigene Arbeit\n"})
        (self.baum / "neu" / "b.txt").unlink()
        for name in ("_ziel_vorlegen", "_ziel_ersetzen"):
            echt, zahl = getattr(aussen, name), []

            def schreiben(*args, **kwargs):
                zahl.append(1)
                if len(zahl) == 2:
                    raise OSError("voll")
                return echt(*args, **kwargs)
            with self.subTest(name=name), mock.patch.object(aussen, name, side_effect=schreiben):
                self.nein(self.holen(kennung), "interner_fehler")
            self.assertEqual(self.im_baum(), {}, "auch keine vorgelegte Datei")
        self.assertEqual(self.uebernahmen(), [])
        self.ok(self.holen(kennung))

    def test_negativ_neue_ordner_fallen_wieder_weg(self):
        kennung = self.schritt(tar(("a/b/c.txt", b"neu"), ("z.txt", b"neu")))
        (self.baum / "neu").mkdir()
        (self.baum / "neu" / "z.txt").write_bytes(b"eigene Arbeit\n")
        self.nein(self.holen(kennung), "ziel_geaendert")
        self.assertFalse((self.baum / "neu" / "a").exists())
        (self.baum / "neu" / "z.txt").unlink()
        with mock.patch.object(aussen, "_ziel_ersetzen", side_effect=OSError("voll")):
            self.nein(self.holen(kennung), "interner_fehler")
        self.assertEqual(list((self.baum / "neu").iterdir()), [], "der vorhandene Ordner bleibt, sonst nichts")

    def test_geschrieben_wird_vor_der_schreibsperre(self):
        """Unter der Schreibsperre wird nur ersetzt: Die langsame Arbeit hält niemanden an."""
        kennung, echt = self.schritt(tar(*BAUM)), aussen._ziel_vorlegen

        def vorlegen(*args):
            with kern.transaktion():
                pass
            return echt(*args)
        with mock.patch.object(aussen, "_ziel_vorlegen", side_effect=vorlegen) as gerufen:
            self.ok(self.holen(kennung))
        self.assertEqual(gerufen.call_count, len(BAUM))

    def test_tar_mit_namen_wie_eine_signatur(self):
        for name in ("PKG-INFO", "PKBUILD", "PK/x", "BZhinweise.txt", "BZh1.txt"):
            for modus in ("w", "w:gz", "w:xz", "w:bz2"):
                with self.subTest(name=name, modus=modus):
                    self.assertEqual(archiv.auspacken(tar((name, b"x"), modus=modus), 100_000), [(name, b"x")])

    def test_negativ_rechte_wie_bei_einer_datei(self):
        kennung = self.schritt(tar(*BAUM))
        self.nein(self.holen(kennung, agent="a1-autor-2"), "nicht_dein_claim")
        self.nein(self.holen(kennung, ziel="werkstatt/S-999/web/neu"), "ziel_ausserhalb")
        with self.als(UT):
            self.nein(aussen.aussen_uebernehmen(kennung, "baum.tar", self.story, self.fence - 1, self.ziel("neu"), auspacken=True), "fence_veraltet")
