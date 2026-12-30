"""S-1658 (H-37 H1): Was der Konsequenzautomat als rote Iteration zählt. Technikfehler, Warten und Halt auf Anweisung zählen nicht, aber nur mit Beleg
aus Plattformdaten; die Rundengrenze bleibt. Je Art ein Test mit Gegenfall.

S-1733 (FR-596 B1 bis B3): Ein eigener Außenschritt der Umsetzung belegt kein Warten, ausgenommen ist nur eine Rückgabe, deren Ursache das Warten selbst
ist, und ein Export, der am Inhalt des Commits scheitert, ist kein Technikfehler."""
import errno
import os
import subprocess
import unittest
from unittest import mock

from test_aussen import ERWARTET, ZWECK
from test_c_k3_automat import AutomatTest

import aussen
import backlog
import kern
import konsequenzautomat
import messlauf
import prueflauf
import rahmen

UT = "a1-autor-1"
WARTET = {"ursache": "infrastruktur"}


class ZaehlTest(AutomatTest):
    def setUp(self):
        super().setUp()
        self.einschalten()

    def gezogen(self):
        story = self.story_bereit()
        self.ok(self.ziehen(story))
        return story

    def gezogen_nach_abschluss(self):
        story = self.story_bereit()
        self.ok(self.ziehen(story, "a1-autor-2"))
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET claim_agent = ? WHERE id = ?", (UT, story))
        return story

    def zurueck(self, story, grund="geht nicht", akteur=UT, **felder):
        with self.als(akteur):
            return self.ok(backlog.zurueckgeben(story, grund, **felder))

    def rot(self, story):
        return konsequenzautomat.rote_iterationen(self.eintrag(story))

    def ausnahmen(self, story):
        return self.zeilen("SELECT nachher FROM eintrag_aenderungen WHERE eintrag = ? AND feld = ?", story, konsequenzautomat.UNGEZAEHLT)

    def aussenschritt(self, story, akteur=UT, zweck=ZWECK):
        with self.als(akteur):
            return self.ok(aussen.aussenschritt_anlegen("werkzeug", story, zweck, ERWARTET, "", wirkung="keine"))["id"]

    def vorgaengerin(self, story):
        with kern.transaktion() as db:
            db.execute("INSERT INTO story_vorgaenger (story, vorgaengerin, von, ts) VALUES (?, 'S-999', 'plattform', ?)", (story, kern.jetzt_iso()))

    def fremder_schritt(self, story):
        """Ein Schritt, den nicht die Umsetzung angelegt hat: der T-PO."""
        return self.aussenschritt(story, akteur="a1-po", zweck=ZWECK + " (T-PO)")  # sonst `duplikat` hinter einem eigenen Schritt


class Technikfehler(ZaehlTest):
    BEHAUPTUNG = {"art": "infra", "ursache": "infrastruktur"}
    DEFINITION = {"id": "suite", "befehl": ["python3", "-m", "unittest"]}

    def setUp(self):
        super().setUp()
        echt = prueflauf.pruefungen
        ersatz = mock.patch.object(prueflauf, "pruefungen",
                                   lambda m: {**echt(m), "suite": {**self.DEFINITION, "umgebung": "fremd"} if m.get("aus_commit") else self.DEFINITION})
        ersatz.start()
        self.addCleanup(ersatz.stop)

    def messlauf(self, story, zustand="fehler", grund="pruefumgebung_fehlt", runde=None, auswahl="", definition=None):
        if definition is None:
            definition = prueflauf.definition_sha(self.DEFINITION)
        with kern.transaktion() as db:
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, grund, angefordert_von, angefordert, auswahl, "
                       "definition) VALUES (?, 'p', ?, ?, 'A1', 'c', 'suite', ?, ?, ?, ?, ?, ?)",
                       (kern.neue_id(db, "ML"), story, runde or self.eintrag(story)["runde"], zustand, grund, UT, kern.jetzt_iso(), auswahl, definition))

    def rote_folge(self, story):
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET rote_folge = 1 WHERE id = ?", (story,))

    def test_abweichende_oder_fehlende_definition_im_commit_zaehlt(self):
        faelle = {"abweichend": ({"grund": "keine_sperrdatei", "definition": "abweichend"}, 1),
                  "fehlt_im_commit": ({"grund": "pruefung_unbekannt", "definition": ""}, 1),
                  "gleich": ({"grund": "keine_sperrdatei"}, 0),
                  "abbruch_mit_gleicher_definition": ({"grund": "lauf_abgebrochen"}, 0)}
        for name, (lauf, rot) in faelle.items():
            with self.subTest(name):
                story = self.gezogen_nach_abschluss()
                self.messlauf(story, **lauf)
                self.zurueck(story, **self.BEHAUPTUNG)
                self.assertEqual(self.rot(story), rot)

    def test_automat_liest_nur_den_festgehaltenen_wert_ohne_git(self):
        story = self.gezogen_nach_abschluss()
        self.messlauf(story, grund="lauf_abgebrochen")
        with mock.patch.object(messlauf, "modell_des_commits", side_effect=AssertionError("git in der Rückgabe")) as git:
            self.zurueck(story, **self.BEHAUPTUNG)
        git.assert_not_called()
        self.assertEqual(self.rot(story), 0)

    def test_abbruch_ohne_festgehaltenen_wert_zaehlt_auch_bei_alten_laeufen(self):
        for grund in ("lauf_abgebrochen", "lauf_ohne_wirkung"):
            with self.subTest(grund):
                story = self.gezogen_nach_abschluss()
                self.messlauf(story, grund=grund, definition="")
                with mock.patch.object(messlauf, "modell_des_commits", return_value=kern.modell()):  # heute lesbar, am Lauf steht nichts
                    self.zurueck(story, **self.BEHAUPTUNG)
                self.assertEqual(self.rot(story), 1)

    def test_roter_lauf_wird_nicht_verdeckt(self):
        rot_lauf = {"zustand": "rot", "grund": "exit 1"}
        faelle = {"technik_nach_rot": ([rot_lauf, {}], self.BEHAUPTUNG, False, 1),
                  "technik_bei_roter_folge": ([{}], self.BEHAUPTUNG, True, 1),
                  "warten_nach_rot": ([rot_lauf], WARTET, False, 1),
                  "warten_bei_roter_folge": ([], WARTET, True, 1),
                  "rot_von_gruen_ueberholt": ([rot_lauf, {"zustand": "gruen", "grund": ""}, {}], self.BEHAUPTUNG, False, 0)}
        for name, (laeufe, felder, folge, rot) in faelle.items():
            with self.subTest(name):
                story = self.gezogen_nach_abschluss()
                self.vorgaengerin(story)
                for lauf in laeufe:
                    self.messlauf(story, **lauf)
                if folge:
                    self.rote_folge(story)
                self.zurueck(story, **felder)
                self.assertEqual(self.rot(story), rot)

    def test_roter_lauf_mit_auswahl_zaehlt_bis_er_gruen_ueberholt_ist(self):
        eine, andere = '["tests/x.py"]', '["tests/y.py"]'
        rot_lauf = {"zustand": "rot", "grund": "exit 1", "auswahl": eine}
        gruen = {"zustand": "gruen", "grund": ""}
        faelle = {"offen": ([rot_lauf], 1),
                  "andere_auswahl_gruen": ([rot_lauf, {**gruen, "auswahl": andere}], 1),
                  "dieselbe_auswahl_gruen": ([rot_lauf, {**gruen, "auswahl": eine}], 0),
                  "voll_gruen": ([rot_lauf, gruen], 0),
                  "voll_rot_dann_auswahl_gruen": ([{"zustand": "rot", "grund": "exit 1"}, {**gruen, "auswahl": eine}], 1),
                  "umgebung_des_commits_ohne_urteil": ([{"grund": "commit_git_fehler"}], 0)}
        for name, (laeufe, rot) in faelle.items():
            with self.subTest(name):
                story = self.gezogen_nach_abschluss()
                self.vorgaengerin(story)
                for lauf in laeufe:
                    self.messlauf(story, **lauf)
                self.zurueck(story, **WARTET)
                self.assertEqual(self.rot(story), rot)

    def test_belegter_technikfehler_zaehlt_nicht_und_ohne_beleg_zaehlt_er(self):
        story = self.gezogen()
        self.messlauf(story)
        self.zurueck(story, **self.BEHAUPTUNG)
        self.assertEqual((self.rot(story), len(self.ausnahmen(story)), self.sperre(story)), (0, 1, ""))
        gegen = self.gezogen_nach_abschluss()
        self.zurueck(gegen, "Technikfehler: die Sandbox ist kaputt", **self.BEHAUPTUNG)
        self.assertEqual((self.rot(gegen), self.ausnahmen(gegen)), (1, []))

    def test_negativ_diese_laeufe_belegen_nichts(self):
        faelle = {"rot": [{"zustand": "rot", "grund": "exit 1"}], "zeitlimit": [{"grund": "zeitlimit"}], "auswahl": [{"auswahl": '["tests/x.py"]'}],
                  "von_gruen_ueberholt": [{}, {"zustand": "gruen", "grund": ""}], "andere_runde": [{"runde": 9}]}
        for name, laeufe in faelle.items():
            with self.subTest(name):
                story = self.gezogen_nach_abschluss()
                for lauf in laeufe:
                    self.messlauf(story, **lauf)
                self.zurueck(story, **self.BEHAUPTUNG)
                self.assertEqual((self.rot(story), self.ausnahmen(story)), (1, []))

    def test_negativ_ohne_art_infra_zaehlt_die_rueckgabe(self):
        story = self.gezogen()
        self.messlauf(story)
        self.zurueck(story)
        self.assertEqual(self.rot(story), 1)

    def repo(self, name, link):
        ordner = self.home / name
        ordner.mkdir()
        (ordner / "datei.txt").write_text("x", encoding="utf-8")
        os.symlink(link, ordner / "verweis")
        for befehl in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t.invalid", "commit", "-q", "-m", "c"]):
            subprocess.run(["git", "-C", str(ordner), *befehl], check=True, capture_output=True)
        return ordner

    def export_grund(self, ordner):
        try:
            prueflauf._export(ordner, "HEAD", ordner.with_name(ordner.name + "-export"))
        except prueflauf._Fehler as fehler:
            return fehler.grund
        return ""

    def test_export_am_commit_zaehlt_und_ein_technikfehler_beim_export_nicht(self):
        symlink = self.export_grund(self.repo("symlink", "/etc/hostname"))
        with mock.patch.object(prueflauf.tarfile.TarFile, "extractall", side_effect=OSError(errno.ENOSPC, "voll")):
            technik = self.export_grund(self.repo("technik", "datei.txt"))
        self.assertEqual((symlink, technik), ("export_unvollstaendig", "export_fehlgeschlagen"))
        for grund, rot in ((symlink, 1), (technik, 0)):
            with self.subTest(grund):
                story = self.gezogen_nach_abschluss()
                self.messlauf(story, grund=grund)
                self.zurueck(story, **self.BEHAUPTUNG)
                self.assertEqual(self.rot(story), rot)


class Warten(ZaehlTest):
    def test_eigener_aussenschritt_zaehlt_und_fremdes_warten_nicht(self):
        story = self.gezogen()
        self.aussenschritt(story)
        self.zurueck(story, **WARTET)
        self.assertEqual((self.rot(story), self.ausnahmen(story)), (1, []))
        gegen = self.gezogen_nach_abschluss()
        schritt = self.fremder_schritt(gegen)
        self.zurueck(gegen, **WARTET)
        self.assertEqual((self.rot(gegen), self.sperre(gegen)), (0, ""))
        self.assertIn(schritt, self.ausnahmen(gegen)[0][0])
        with self.als(None):
            self.ok(aussen.abschliessen_mensch("gruender", schritt, [], "erledigt"))
        self.assertEqual(self.rot(gegen), 0, "die Einordnung ändert sich nicht, wenn das Warten endet")

    def test_fremder_schritt_hinter_einem_eigenen_belegt_das_warten(self):
        story = self.gezogen()
        eigener = self.aussenschritt(story)
        fremder = self.fremder_schritt(story)
        self.zurueck(story, **WARTET)
        self.assertEqual(self.rot(story), 0)
        beleg = self.ausnahmen(story)[0][0]
        self.assertIn(fremder, beleg)
        self.assertNotIn(f'"{eigener}"', beleg)

    def test_negativ_beanstandung_oder_andere_ursache_zaehlt_auch_im_warten(self):
        faelle = {"ursache": {"ursache": "bau"}, "art": {**WARTET, "art": "kriterium_nicht_erfuellt"}, "teamcoach": {**WARTET, "akteur": "a1-teamcoach"}}
        for name, felder in faelle.items():
            with self.subTest(name):
                story = self.gezogen_nach_abschluss()
                self.vorgaengerin(story)
                self.zurueck(story, **felder)
                self.assertEqual((self.rot(story), self.ausnahmen(story)), (1, []))

    def test_negativ_offener_einwand_eines_anderen_zaehlt(self):
        story = self.gezogen()
        self.vorgaengerin(story)
        with kern.transaktion() as db:
            db.execute("INSERT INTO befunde (id, eintrag, runde, art, kriterium, beleg, text, sicherheit, agent, ts) "
                       "VALUES ('B-999', ?, ?, 'einwand', 'k1', 'b', '', 0, 'a1-teamcoach', ?)", (story, self.eintrag(story)["runde"], kern.jetzt_iso()))
        self.zurueck(story, **WARTET)
        self.assertEqual((self.rot(story), self.ausnahmen(story)), (1, []))

    def test_negativ_nur_behauptetes_warten_zaehlt(self):
        story = self.gezogen()
        self.zurueck(story, "Ich warte auf einen Außenschritt AS-1 und die Vorgängerin", **WARTET)
        self.assertEqual((self.rot(story), self.ausnahmen(story)), (1, []))

    def test_offene_vorgaengerin_zaehlt_nicht(self):
        story = self.gezogen()
        self.vorgaengerin(story)
        self.zurueck(story, **WARTET)
        self.assertEqual(self.rot(story), 0)


class Halt(ZaehlTest):
    ANWEISUNG = "Halt auf Anweisung: vom Stab zurückgestellt (OPL-478)"

    def zurueckstellen(self, story):
        rahmen.festlegen("mensch:gruender")  # ohne festgelegten Rahmen entscheidet auch der Stab nichts
        with self.als("stabs-agent"):
            return self.ok(rahmen.verb("defer", story, "warten", kette="K-1", bedingung=kern.in_minuten(2880)))["id"]

    def test_zurueckstellung_durch_den_stab_zaehlt_nicht_freitext_schon(self):
        story = self.gezogen()
        verb = self.zurueckstellen(story)
        self.zurueck(story, self.ANWEISUNG, **WARTET)
        self.assertEqual(self.rot(story), 0)
        self.assertIn(verb, self.ausnahmen(story)[0][0])
        with kern.transaktion() as db:
            db.execute("UPDATE verben SET status = 'erledigt' WHERE id = ?", (verb,))
        self.assertEqual(self.rot(story), 0, "die Einordnung ändert sich nicht, wenn der Halt endet")
        self.ok(self.ziehen(story))
        self.zurueck(story, self.ANWEISUNG, **WARTET)
        self.assertEqual(self.rot(story), 1, "Gegenfall: nur im Freitext behauptet, auch nach einem geschlossenen defer")

    def test_halt_zum_nachtragen_des_umfangs_zaehlt_nicht_andere_ursache_schon(self):
        for ursache, rot in {"umfang": 0, "bau": 1, "kriterium": 1}.items():
            with self.subTest(ursache):
                story = self.gezogen_nach_abschluss()
                self.zurueckstellen(story)
                self.zurueck(story, self.ANWEISUNG, ursache=ursache)
                self.assertEqual(self.rot(story), rot)

    def test_negativ_halt_nimmt_keine_beanstandung_und_keinen_roten_lauf_aus(self):
        faelle = {"teamcoach": {"akteur": "a1-teamcoach"}, "kriterium": {"kriterium": "s1"}, "einwand": {},  # s1: das Kriterium der Teststory
                  "art": {"art": "kriterium_nicht_erfuellt"}, "rote_folge": {}}
        for name, felder in faelle.items():
            with self.subTest(name):
                story = self.gezogen_nach_abschluss()
                self.zurueckstellen(story)
                if name == "einwand":
                    with kern.transaktion() as db:
                        db.execute("INSERT INTO befunde (id, eintrag, runde, art, kriterium, beleg, text, sicherheit, agent, ts) "
                                   "VALUES ('B-998', ?, ?, 'einwand', 'k1', 'b', '', 0, 'a1-teamcoach', ?)",
                                   (story, self.eintrag(story)["runde"], kern.jetzt_iso()))
                if name == "rote_folge":
                    with kern.transaktion() as db:
                        db.execute("UPDATE eintraege SET rote_folge = 1 WHERE id = ?", (story,))
                self.zurueck(story, self.ANWEISUNG, **{**WARTET, **felder})
                self.assertEqual((self.rot(story), self.ausnahmen(story)), (1, []))
        with self.subTest("prueflauf"):
            story = self.gezogen_nach_abschluss()
            self.zurueckstellen(story)
            with kern.transaktion() as db:
                eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
                prueflauf._zurueckgeben(db, eintrag, "rot", codes=["exit"], gezaehlt=True)
            self.assertEqual((self.rot(story), self.ausnahmen(story)), (1, []))

    def test_negativ_der_t_ut_stellt_nicht_selbst_zurueck(self):
        story = self.gezogen()
        with self.als(UT):
            self.nein(rahmen.verb("defer", story, "warten", kette="K-1", bedingung=kern.in_minuten(2880)), "nur_stab_oder_tandem")


class Rundengrenze(ZaehlTest):
    def test_ausgenommene_rueckgaben_zaehlen_fuer_die_rundengrenze_wie_bisher(self):
        story = self.story_bereit()
        self.vorgaengerin(story)
        for _ in range(backlog.MAX_RUNDEN):
            with kern.transaktion() as db:
                db.execute("UPDATE eintraege SET claim_agent = ? WHERE id = ?", (UT, story))
                eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
                backlog.rueckgabe_buchen(db, eintrag, von=UT, **WARTET)
        eintrag = self.eintrag(story)
        self.assertEqual(self.rot(story), 0)
        self.assertEqual((backlog.gezaehlte_runden(eintrag), bool(eintrag["deckel_seit"]), eintrag["warte_rueckgaben"]), (backlog.MAX_RUNDEN + 1, True, 0))
        with kern.lesen() as db:
            self.assertTrue(backlog.runden_ueber(db, eintrag))

    def test_auch_ausgeschaltet_wird_eingeordnet(self):
        kern.konfiguration_pfad().write_text("{}", encoding="utf-8")
        story = self.gezogen()
        self.vorgaengerin(story)
        self.zurueck(story, **WARTET)
        self.einschalten()
        self.assertEqual((self.rot(story), self.sperre(story)), (0, ""))


if __name__ == "__main__":
    unittest.main()
