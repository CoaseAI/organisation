"""S-1746 (N5b, zu E16-21): Die Übernahme eines Bündels durch den Architekten ist rücknehmbar, und alles andere bleibt gleich. Kriterien k1 bis k4, je mit
Gegenfall; dazu aus FR-608 das erneute Lesen des Schalters vor dem Anlegen des Refs."""
import argparse
import contextlib
import contextvars
import io
import shlex
from pathlib import Path
from unittest import mock

from test_prueflauf import PRODUKT, PrueflaufTest
from test_vollmacht_weg import ZIEL, WegTest

import backlog
import cli
import controlling
import einspielen
import fachreview
import freigabe
import handlung_weg
import kern
import vollmacht
import werkstatt
import zustimmung
import test_vollmacht_buendel as uebernahme  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal
from hilfe import kleines_modell, schreibe_json

SCHALTER = uebernahme.SCHALTER
PFLICHT = (*uebernahme.VOLLMACHT, *uebernahme.GRUND, *uebernahme.RUECKNAHME)
git = uebernahme.git


class Basis(uebernahme.Basis):
    def uebernehmen(self):
        code, text = self.rufen(*PFLICHT)
        self.assertEqual(code, 0, text)

    def ref(self):
        return git(self.repo, "for-each-ref", "--format=%(refname) %(objectname)", "refs/buendel/")


class K1Ruecknahme(Basis):
    def setUp(self):
        super().setUp()
        self.schalten()

    def test_loeschen_laesst_die_zweige_und_dieselbe_uebernahme_gelingt_wieder(self):
        vorher = self.stand()
        self.uebernehmen()
        angelegt = self.ref()
        git(self.repo, "update-ref", "-d", f"refs/buendel/{self.kopf}")  # der Gründer im eigenen Terminal
        self.assertEqual((self.ref(), self.stand()), ("", vorher))
        self.uebernehmen()
        self.assertEqual((self.ref(), self.stand()), (angelegt, vorher))

    def test_kein_weg_des_architekten_loescht_den_ref(self):
        self.uebernehmen()
        angelegt = self.ref()
        for aktion in ("loeschen", "entfernen", "zuruecknehmen"):
            with self.subTest(aktion=aktion), self.sitzung(), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                contextvars.copy_context().run(cli.main, ["buendel", aktion, str(self.bundle), self.kopf, *PFLICHT])
        self.assertEqual([h for z in handlung_weg.E16 for h in (*z["cli"], *z["intern"]) if "buendel" in h], ["buendel.uebernehmen"])
        code, text = self.rufen(*PFLICHT)  # ein zweiter Aufruf ersetzt und löscht nichts
        self.assertEqual(code, 1, text)
        self.assertIn("buendel_schon_uebernommen", text)
        self.schalten(an=False)
        self.assertEqual(self.ref(), angelegt)


class SchalterVorDemRef(Basis):
    def test_inzwischen_ausgeschaltet_entsteht_kein_ref(self):
        """FR-608 (1): Der Schalter geht nach der ersten Prüfung und vor dem fetch aus."""
        self.schalten()
        aus, original = [], backlog.schalter_an

        def schalter_an(schalter, *rest, **namen):
            return False if schalter == SCHALTER and aus else original(schalter, *rest, **namen)

        with mock.patch.object(backlog, "schalter_an", side_effect=schalter_an), \
                mock.patch.object(vollmacht, "zweite_stimme_vorab", side_effect=lambda kopf: aus.append(kopf)):
            self.abgelehnt("nur_gruender_terminal", *PFLICHT)
        self.assertEqual(aus, [self.kopf])


class GleichzeitigeUebernahme(Basis):
    """Der Gründer übernimmt dasselbe Bündel, nachdem der Architekt die Prüfung `buendel_schon_uebernommen` bestanden hat."""

    def waehrenddessen(self):
        self.schalten()
        fremd = lambda kopf: git(self.repo, "update-ref", f"refs/buendel/{kopf}", kopf)
        return mock.patch.object(vollmacht, "zweite_stimme_vorab", side_effect=fremd)

    def test_der_zweite_aufruf_wird_verweigert_und_der_ref_bleibt(self):
        with self.waehrenddessen():
            code, text = self.rufen(*PFLICHT)
        self.assertEqual(code, 1, text)
        self.assertIn("buendel_schon_uebernommen", text)
        self.assertEqual(self.ref(), f"refs/buendel/{self.kopf} {self.kopf}")

    def test_auch_ein_scheiternder_nachweis_loescht_den_fremden_ref_nicht(self):
        with self.waehrenddessen(), mock.patch.object(vollmacht, "entscheidung_melden", side_effect=kern.Verweigert("probe_nachricht")):
            self.assertEqual(self.rufen(*PFLICHT)[0], 1)
        self.assertEqual(self.ref(), f"refs/buendel/{self.kopf} {self.kopf}")


class K3AndereRechte(Basis):
    def entschieden(self, art):
        with kern.transaktion() as db:
            kennung = freigabe.antrag_einfuegen(db, art, {}, "Probe", "warum", "risiko", "rollback", "nachweis", "stabs-agent")
            db.execute("UPDATE freigaben SET status = 'abgelehnt' WHERE id = ?", (kennung,))
        return kennung

    def antwort(self, befehl):
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                return self.firma(*befehl)
        except SystemExit as ende:  # der Befehl kennt den Weg des Architekten nicht
            return ende.code, ""

    def befehle(self):
        """Je Zeile „nur Terminal“ der Probeaufruf der Live-Probe (ohne E16-21, das der Schalter gerade regelt), dazu Schalter und die zwei Verbote."""
        arten = {"E16-01": "ziel", "E16-02": "organisation", "E16-04": "budget"}
        befehle = [shlex.split(p["befehl"].replace("<F-n>", self.entschieden(arten[p["zeile"]]) if p["zeile"] in arten else ""))
                   for p in handlung_weg.PROBEN if p["zeile"] != "E16-21"]
        befehle += [["k9", "schalten", name, "an", "--grund", "Probe", "--mensch", "gruender"] for name in (SCHALTER, "story_besetzen")]
        befehle.append(["story", "extern-abnehmen", "S-1", "--ref", "abcdef1", "--grund", "x", "--mensch", "gruender"])
        return befehle

    def test_gleiche_antwort_mit_schalter_an_wie_aus(self):
        befehle = self.befehle()
        andere = lambda: {name: backlog.schalter_an(name) for name in backlog.K9_SCHALTER if name != SCHALTER}
        schalter_vorher = andere()
        aus = [self.antwort(b) for b in befehle]
        self.schalten()
        an = [self.antwort(b) for b in befehle]
        for befehl, ohne, mit in zip(befehle, aus, an):
            with self.subTest(befehl=" ".join(befehl)):
                self.assertNotEqual(ohne[0], 0, ohne[1])
                self.assertEqual(mit, ohne)
        self.assertEqual(andere(), schalter_vorher)
        self.assertEqual(self.ref(), "")

    def test_budget_und_ziel_gelingen_mit_und_ohne_schalter(self):
        self.gruender(controlling.plan_setzen_mensch, "einheit", "A", "betrieb", 100)
        for an in (False, True):
            if an:
                self.schalten()
            with self.subTest(schalter=an):
                self.gelingt("plan", "einheit", "A", "betrieb", "150", "--mensch", "gruender")
                self.gelingt(*ZIEL, "--mensch", "gruender")
                self.verweigert("vollmacht_ausnahme:e", "plan", "einheit", "A", "betrieb", "1000", "--mensch", "gruender")

    def test_extern_abnehmen_und_auftrag_an_bleiben_verweigert(self):
        """`extern-abnehmen` verweigert die Funktion selbst auf dem Weg des Architekten; `auftrag_an` kennt diesen Weg nicht und verlangt das Terminal."""
        datei = self.home / "auftrag.txt"
        datei.write_text("Auftrag\n", encoding="utf-8")
        auftrag = ["auftrag_an", "a1-po", "--datei", str(datei)]
        for an in (False, True):
            if an:
                self.schalten()
            with self.subTest(handlung="extern-abnehmen", schalter=an):
                antwort = self.im_weg("plan", lambda: backlog.extern_abnehmen_mensch("gruender", "S-1", "abcdef1", "x"))
                self.assertEqual((antwort["status"], antwort["grund"]), ("REFUSED", "nur_gruender_terminal"), antwort)
            with self.subTest(handlung="auftrag_an mit --als", schalter=an):
                self.assertEqual(self.antwort(auftrag)[0], 2)  # argparse: der Befehl hat kein --als
            with self.subTest(handlung="auftrag_an ohne --als", schalter=an):
                ausgabe = io.StringIO()
                with self.sitzung(), contextlib.redirect_stdout(ausgabe):
                    code = contextvars.copy_context().run(cli.main, auftrag)
                self.assertEqual(code, 1, ausgabe.getvalue())
                self.assertTrue(ausgabe.getvalue().startswith("REFUSED "), ausgabe.getvalue())

    def test_nur_die_uebernahme_liest_den_schalter(self):
        ordner = Path(einspielen.__file__).parent
        leser = {p.name for p in ordner.glob("*.py") if "BUENDEL_ARCHITEKT_SCHALTER" in p.read_text(encoding="utf-8")}
        self.assertEqual(leser, {"backlog.py", "einspielen.py"})


class K4Pruefungen(Basis):
    """Je Fall derselbe Code beim Gründer und beim Architekten, ohne neuen Ref."""

    def setUp(self):
        super().setUp()
        self.schalten()

    def beide(self, grund, datei=None, kopf=None):
        datei, kopf = str(datei or self.bundle), self.kopf if kopf is None else kopf
        vorher = self.ref()
        with self.als(None):
            gruender = einspielen.buendel_uebernehmen_mensch("gruender", datei, kopf)
        self.assertEqual((gruender["status"], gruender.get("grund")), ("REFUSED", grund), gruender)
        ausgabe = io.StringIO()
        with self.sitzung(), contextlib.redirect_stdout(ausgabe):
            code = contextvars.copy_context().run(cli.main, ["buendel", "uebernehmen", datei, kopf, *PFLICHT])
        self.assertEqual(code, 1, ausgabe.getvalue())
        self.assertTrue(ausgabe.getvalue().startswith(f"REFUSED {grund}"), ausgabe.getvalue())
        self.assertEqual(self.ref(), vorher)

    def test_ungueltiger_kopf(self):
        for kopf in ("", "abc", self.kopf[:12], self.kopf.upper()):
            with self.subTest(kopf=kopf):
                self.beide("buendel_kopf_ungueltig", kopf=kopf)

    def test_fehlende_datei_oder_symlink(self):
        link = self.home / "link.bundle"
        link.symlink_to(self.bundle)
        for datei in (self.home / "gibt-es-nicht.bundle", self.home, link):
            with self.subTest(datei=datei.name):
                self.beide("buendel_fehlt", datei=datei)

    def test_beschaedigtes_buendel(self):
        kaputt = self.home / "kaputt.bundle"
        kaputt.write_bytes(b"kein Buendel\n")
        self.beide("buendel_ungueltig", datei=kaputt)
        git(self.repo, "reflog", "expire", "--expire=now", "--all")
        git(self.repo, "gc", "--quiet", "--prune=now")  # sonst nimmt git die Objekte aus dem Repo und liest das Paket nicht
        inhalt = self.bundle.read_bytes()
        kaputt.write_bytes(inhalt[:inhalt.index(b"PACK") + 20])  # Kopfzeilen heil, Paket abgeschnitten
        self.beide("git_fehler", datei=kaputt)

    def test_abweichender_kopf(self):
        self.beide("buendel_kopf_abweichend", kopf=self.basis)

    def test_schon_uebernommen(self):
        self.uebernehmen()
        self.beide("buendel_schon_uebernommen")


AUTOR, ZWEITER = "a1-autor-1", "a1-autor-2"


class K2NurUeberEineStory(PrueflaufTest):
    """Das Bündel hat der Architekt übernommen. In den Hauptzweig kommt es nur über eine eigene Story mit allen Prüfungen."""
    sitzung = WegTest.sitzung

    def setUp(self):
        super().setUp()
        m = kleines_modell()
        m["platforms"]["vollmacht_architekt"] = uebernahme.zeilen.BLOCK
        m["platforms"]["fachreviews"] = [{"id": "security", "produkt": PRODUKT, "faehigkeit": "security_review", "pfade": ["neu.txt"], "quelle": "Test"}]
        m["platforms"]["produkt_pruefungen"] = [{"produkt": PRODUKT, "pruefungen": [], "vor_zustimmung": ["unittest"], "quelle": "Test"}]
        for agent in (m["agents"] if isinstance(m["agents"], list) else m["agents"].values()):
            if agent["id"] in (AUTOR, ZWEITER):  # auch der Autor hat die Fähigkeit: Es zählt allein, dass er nicht der Autor ist
                agent["faehigkeiten"] = ["security_review"]
        schreibe_json(kern.modell_pfad(), m)
        self.repo = self.produkt()
        self.main = self.git(self.repo, "rev-parse", "main")
        self.kopf = self.buendel_vom_architekten()

    def buendel_vom_architekten(self):
        self.git(self.repo, "checkout", "-q", "-b", "vorarbeit")
        (self.repo / "neu.txt").write_text("Vorarbeit\n", encoding="utf-8")
        self.git(self.repo, "add", "neu.txt")
        self.git(self.repo, *uebernahme_ich(), "commit", "-q", "-m", "vorarbeit")
        kopf = self.git(self.repo, "rev-parse", "HEAD")
        datei = self.home / "vorarbeit.bundle"
        self.git(self.repo, "bundle", "create", "-q", str(datei), "vorarbeit", f"^{self.main}")
        self.git(self.repo, "checkout", "-q", "main")
        self.git(self.repo, "branch", "-q", "-D", "vorarbeit")
        with self.als(None):
            self.ok(backlog.k9_einschalten_mensch("gruender", SCHALTER, "Fixture: Wort des Gründers"))
        ausgabe = io.StringIO()
        with mock.patch.object(zustimmung, "ORG_PRODUKT", PRODUKT), self.sitzung(), contextlib.redirect_stdout(ausgabe):
            code = contextvars.copy_context().run(cli.main, ["buendel", "uebernehmen", str(datei), kopf, "--produkt", PRODUKT, *PFLICHT])
        self.assertEqual(code, 0, ausgabe.getvalue())
        return kopf

    def hauptzweig_unveraendert(self):
        self.assertEqual(self.git(self.repo, "rev-parse", "main"), self.main)

    def verweigert_als(self, agent, grund, funktion, *argumente):
        with self.als(agent):
            self.nein(funktion(*argumente), grund)
        self.hauptzweig_unveraendert()

    def test_ohne_story_bleibt_der_hauptzweig(self):
        self.hauptzweig_unveraendert()
        story = self.story_bereit()
        with self.als(AUTOR):
            fence = self.ok(backlog.ziehen(story))["fence"]
            self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))
        self.verweigert_als(AUTOR, "buendel_nicht_genannt", werkstatt.einarbeiten_anfordern, story, fence, PRODUKT, "buendel:" + self.kopf)

    def test_jede_fehlende_pruefung_haelt_den_hauptzweig(self):
        story = self.story_bereit()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET braucht = ? WHERE id = ?", (f"refs/buendel/{self.kopf}", story))
        with self.als(AUTOR):
            fence = self.ok(backlog.ziehen(story))["fence"]
            self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))
            self.ok(werkstatt.einarbeiten_anfordern(story, fence, PRODUKT, "buendel:" + self.kopf))
            # Pflicht-Suite an genau diesem Stand fehlt
            offen = self.nein(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]), "messplan_offen")["daten"]
        self.verweigert_als("a1-teamcoach", "status_falsch", backlog.team_pruefung, story)
        self.verweigert_als("a1-po", "status_falsch", backlog.abnehmen, story)
        with kern.transaktion() as db:
            for lauf in offen["laeufe"]:
                db.execute("UPDATE messlaeufe SET zustand = 'gruen', beendet = ? WHERE id = ? AND zustand = 'angefordert'", (kern.jetzt_iso(), lauf["id"]))
        with self.als(AUTOR):
            self.ok(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]))
        # Fachreview durch einen Nicht-Autor fehlt
        self.verweigert_als(AUTOR, "ersteller_prueft_nicht", fachreview.fachreview_abgeben, story, "security", "ok")
        self.verweigert_als("a1-teamcoach", "fachreview_fehlt", backlog.team_pruefung, story)
        with self.als(ZWEITER):
            self.ok(fachreview.fachreview_abgeben(story, "security", "ok"))
        # Teamprüfung fehlt
        self.verweigert_als("qs-pruefer-1", "status_falsch", backlog.aussen_pruefung, story)
        self.verweigert_als("a1-po", "status_falsch", backlog.abnehmen, story)
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        # Außenprüfung fehlt
        self.verweigert_als("a1-po", "status_falsch", backlog.abnehmen, story)
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))
        with self.als("a1-po"):
            self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))
        self.git(self.repo, "merge-base", "--is-ancestor", self.kopf, "main")  # Gegenprobe: mit allem kommt der Stand an


def uebernahme_ich():
    return ("-c", "user.name=P", "-c", "user.email=p@example.invalid")
