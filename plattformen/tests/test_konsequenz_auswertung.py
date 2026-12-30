"""S-1660 (H-37 H3, k1): die Auswertung alter gegen neue Zählung liest die Kopie der Datenbank nur und nennt je Story beide Sperren, den Grund des
Unterschieds, die nicht belegbaren Rückgaben und getrennt die Rückgaben im Warten auf einen selbst angelegten Außenschritt."""
import contextlib
import hashlib
import io
import json
import sqlite3
import subprocess
import unittest
from unittest import mock

from test_konsequenz_zaehlung import UT, WARTET, ZaehlTest

import kern
import konsequenz_auswertung
import konsequenzautomat


class Auswertung(ZaehlTest):
    def altbestand(self, *stories):
        """Wie vor H1: Die Plattform hat bei der Rückgabe nichts festgehalten."""
        with kern.transaktion() as db:
            for story in stories:
                db.execute("DELETE FROM eintrag_aenderungen WHERE eintrag = ? AND feld = ?", (story, konsequenzautomat.UNGEZAEHLT))

    def kopie(self):
        ziel = self.home / "kopie.sqlite"
        ziel.unlink(missing_ok=True)
        with kern.lesen() as db:
            neu = sqlite3.connect(ziel)
            db.backup(neu)
            neu.close()
        return ziel

    def auswerten(self):
        ziel = self.kopie()
        vorher = hashlib.sha256(ziel.read_bytes()).hexdigest()
        ergebnis = konsequenz_auswertung.auswerten(ziel)
        self.assertEqual(hashlib.sha256(ziel.read_bytes()).hexdigest(), vorher, "die Kopie ist danach unverändert")
        self.assertEqual(sorted(p.name for p in ziel.parent.glob("kopie.sqlite*")), ["kopie.sqlite"])
        return ergebnis

    def je_story(self, ergebnis):
        return {s["story"]: s for s in ergebnis["stories"]}

    def test_beide_zahlen_sperren_und_grund_des_unterschieds(self):
        story = self.gezogen()
        self.zurueck(story)
        self.ok(self.ziehen(story))
        schritt = self.fremder_schritt(story)
        self.zurueck(story, **WARTET)
        for quelle in ("festgehalten", "nachtraeglich"):
            with self.subTest(quelle):
                if quelle == "nachtraeglich":
                    self.altbestand(story)
                zeile = self.je_story(self.auswerten())[story]
                self.assertEqual((zeile["rote_alt"], zeile["rote_neu"], zeile["sperre_alt"], zeile["sperre_neu"]), (2, 1, "gesperrt_impuls", ""))
                self.assertEqual([(u["quelle"], u["belege"]["warten"]["aussenschritt"]) for u in zeile["unterschied"]], [(quelle, schritt)])
                beim_einschalten = (1, "") if quelle == "festgehalten" else (2, "gesperrt_impuls")  # nachträglich Belegtes nimmt der Automat nicht aus
                self.assertEqual((zeile["rote_beim_einschalten"], zeile["sperre_beim_einschalten"]), beim_einschalten)
                self.assertEqual((self.rot(story), self.sperre(story)), beim_einschalten, "so rechnet der Automat selbst")

    def test_neue_sperre_ist_die_des_automaten(self):
        story = self.gezogen()
        self.zurueck(story)
        self.runden(story, 1)
        ergebnis = self.auswerten()
        self.assertEqual(self.je_story(ergebnis)[story]["sperre_neu"], self.sperre(story))
        self.assertEqual((ergebnis["gesperrt_alt"], ergebnis["gesperrt_neu"]), ([story], [story]))

    def test_rote_folge_aus_frueherer_runde_zaehlt_im_zweifel(self):
        story = self.gezogen()
        with kern.transaktion() as db:
            db.execute("INSERT INTO prueflaeufe (id, story, runde, kriterium, version, pruefung, produkt, commit_hash, ergebnis, grund, ausgabe, dauer_ms, ts) "
                       "VALUES ('PL-998', ?, ?, 'k1', 1, 'suite', 'p', 'c', 'rot', '', '', 0, ?)", (story, self.eintrag(story)["runde"], kern.jetzt_iso()))
        self.zurueck(story)
        self.ok(self.ziehen(story))
        self.fremder_schritt(story)
        self.zurueck(story, **WARTET)
        self.altbestand(story)
        zeile = self.je_story(self.auswerten())[story]
        self.assertEqual((zeile["rote_alt"], zeile["rote_neu"]), (2, 1), "die Rückgabe des T-UT hat die Folge zurückgesetzt")
        with kern.transaktion() as db:  # wie nach `prueflauf_auto`: Die Plattform gab zurück, die Folge blieb
            db.execute("UPDATE rueckgaben SET automatisch = 1 WHERE rowid = (SELECT MIN(rowid) FROM rueckgaben WHERE eintrag = ?)", (story,))
        ergebnis = self.auswerten()
        zeile = self.je_story(ergebnis)[story]
        self.assertEqual((zeile["rote_neu"], zeile["unterschied"]), (zeile["rote_alt"], []))
        self.assertIn("rote_folge_abgeleitet", ergebnis["nicht_belegbar"][0]["gruende"])

    def test_rote_folge_wie_im_prueflauf_auch_zeitlimit_und_nach_hauptzweig(self):
        """Ein Zeitlimit ist rot wie in `prueflauf`, ein Fehler der Infrastruktur nicht; eine Rückgabe der Art hauptzweig setzt die Folge nicht zurück."""
        for nr, (ergebnis, grund, art, folge) in enumerate((("fehler", "zeitlimit", "", 1), ("fehler", "sandbox_fehlt", "", 0), ("gruen", "", "", 0),
                                                            ("rot", "", "hauptzweig", 1), ("rot", "", "selbst", 0))):
            with self.subTest(ergebnis=ergebnis, grund=grund, art=art), sqlite3.connect(":memory:") as db:
                db.row_factory = sqlite3.Row
                db.execute("CREATE TABLE prueflaeufe (story, runde, produkt, kriterium, pruefung, ergebnis, grund, ts)")
                db.execute("CREATE TABLE rueckgaben (eintrag, runde, art, automatisch, ts)")
                db.execute("INSERT INTO prueflaeufe VALUES ('S', 1, 'p', 'k1', 'suite', ?, ?, '1')", (ergebnis, grund))
                if art:
                    db.execute("INSERT INTO rueckgaben VALUES ('S', 2, ?, 0, '2')", (art,))
                self.assertEqual(konsequenz_auswertung._rote_folge(db, "S", 3, "3"), folge, nr)

    def test_rote_folge_je_lauf_ueber_alle_pruefungen(self):
        """Wie `prueflauf`: Nur ein ganz grüner Lauf setzt die Folge zurück; Grün neben einem Fehler der Infrastruktur lässt sie stehen."""
        infra = ("fehler", "sandbox_fehlt")
        for nr, (laeufe, folge) in enumerate((([[("rot", "")], [("gruen", ""), infra]], 1), ([[("rot", "")], [("gruen", ""), ("gruen", "")]], 0),
                                              ([[("gruen", ""), ("rot", "")]], 1), ([[("gruen", ""), infra]], 0), ([[("rot", "")], [infra]], 1))):
            with self.subTest(nr=nr), sqlite3.connect(":memory:") as db:
                db.row_factory = sqlite3.Row
                db.execute("CREATE TABLE prueflaeufe (story, runde, produkt, kriterium, pruefung, ergebnis, grund, ts)")
                db.execute("CREATE TABLE rueckgaben (eintrag, runde, art, automatisch, ts)")
                for runde, lauf in enumerate(laeufe, 1):
                    for k, (ergebnis, grund) in enumerate(lauf):
                        db.execute("INSERT INTO prueflaeufe VALUES ('S', ?, 'p', ?, 'suite', ?, ?, ?)", (runde, f"k{k}", ergebnis, grund, str(runde)))
                self.assertEqual(konsequenz_auswertung._rote_folge(db, "S", len(laeufe), "9"), folge)  # auch der Lauf der laufenden Runde zählt

    def test_rote_folge_trennt_laeufe_derselben_runde(self):
        with sqlite3.connect(":memory:") as db:
            db.row_factory = sqlite3.Row
            db.execute("CREATE TABLE prueflaeufe (story, runde, produkt, kriterium, pruefung, ergebnis, grund, ts)")
            db.execute("CREATE TABLE rueckgaben (eintrag, runde, art, automatisch, ts)")
            for runde, ergebnis, grund, ts in ((1, "rot", "", "1"), (2, "fehler", "sandbox_fehlt", "2"), (2, "gruen", "", "3")):
                db.execute("INSERT INTO prueflaeufe VALUES ('S', ?, 'p', 'k1', 'suite', ?, ?, ?)", (runde, ergebnis, grund, ts))
            self.assertEqual([konsequenz_auswertung._rote_folge(db, "S", 2, bis) for bis in ("2", "9")], [1, 0])

    def test_unklare_lage_wird_auch_neben_einem_beleg_der_lage_genannt(self):
        story = self.gezogen()
        self.zurueck(story, **WARTET)
        self.altbestand(story)
        with mock.patch.object(konsequenz_auswertung, "_lage", lambda *_: ({"aussenschritt": "AS-1"}, ["vorgaengerinnen_ende_unbekannt"])), \
                mock.patch.object(konsequenzautomat, "_belege", lambda *_: {}):
            ergebnis = self.auswerten()
        self.assertIn("vorgaengerinnen_ende_unbekannt", ergebnis["nicht_belegbar"][0]["gruende"])

    def test_geschlossener_einwand_zaehlt_und_wird_genannt(self):
        story = self.gezogen()
        self.fremder_schritt(story)
        with kern.transaktion() as db:
            db.execute("INSERT INTO befunde (id, eintrag, runde, art, kriterium, beleg, text, sicherheit, agent, ts, geschlossen) "
                       "VALUES ('B-999', ?, ?, 'einwand', 'k1', '', 't', 0, 'a1-autor-2', ?, 'behoben')",
                       (story, self.eintrag(story)["runde"], kern.jetzt_iso()))
        self.zurueck(story, **WARTET)
        self.altbestand(story)
        ergebnis = self.auswerten()
        self.assertEqual(self.je_story(ergebnis)[story]["rote_neu"], 1)
        self.assertEqual(ergebnis["nicht_belegbar"][0]["gruende"], ["einwand_ende_unbekannt"])

    def test_spaeter_aufgehobener_halt_war_damals_offen(self):
        story = self.gezogen()
        with kern.transaktion() as db:
            for kennung, verb, gegenstand, ts in (("V-998", "defer", story, kern.jetzt_iso()), ("V-999", "resolve.evidence", "V-998", kern.in_minuten(60))):
                db.execute("INSERT INTO verben (id, verb, gegenstand, kette, lauf, einheit, grund, daten, agent, instanz, status, ts) "
                           "VALUES (?, ?, ?, '', '', '', 'g', '{}', 'stabs-agent', '', 'geschlossen', ?)", (kennung, verb, gegenstand, ts))
        self.zurueck(story, ursache="umfang")
        self.altbestand(story)
        ergebnis = self.auswerten()
        self.assertEqual((self.je_story(ergebnis)[story]["unterschied"][0]["belege"], ergebnis["nicht_belegbar"]), ({"halt": "V-998"}, []))

    def test_technikfehler_nachtraeglich_aus_dem_prueflauf(self):
        story = self.gezogen()
        with kern.transaktion() as db:
            db.execute("INSERT INTO prueflaeufe (id, story, runde, kriterium, version, pruefung, produkt, commit_hash, ergebnis, grund, ausgabe, dauer_ms, ts) "
                       "VALUES ('PL-999', ?, ?, 'k1', 1, 'suite', 'p', 'c', 'fehler', 'pruefumgebung_fehlt', '', 0, ?)",
                       (story, self.eintrag(story)["runde"], kern.jetzt_iso()))
        self.zurueck(story, art="infra", ursache="infrastruktur")
        self.altbestand(story)
        zeile = self.je_story(self.auswerten())[story]
        self.assertEqual((zeile["rote_alt"], zeile["rote_neu"], zeile["unterschied"][0]["belege"]), (1, 0, {"technik": ["PL-999"]}))

    def test_nicht_belegbare_rueckgaben_zaehlen_und_werden_genannt(self):
        technik = self.gezogen()
        self.zurueck(technik, art="infra", ursache="infrastruktur")
        halt = self.gezogen_nach_abschluss()
        with kern.transaktion() as db:
            db.execute("INSERT INTO verben (id, verb, gegenstand, kette, lauf, einheit, grund, daten, agent, instanz, status, ts) "
                       "VALUES ('V-999', 'defer', ?, '', '', '', 'g', '{}', 'stabs-agent', '', 'erledigt', ?)", (halt, kern.jetzt_iso()))
        self.zurueck(halt, ursache="umfang")
        ergebnis = self.auswerten()
        gruende = {u["story"]: u["gruende"] for u in ergebnis["nicht_belegbar"]}
        self.assertEqual(gruende, {technik: ["technikfehler_ohne_lauf", "warten_nicht_nachweisbar"], halt: ["halt_ende_unbekannt"]})
        self.assertEqual([(s["rote_alt"], s["rote_neu"]) for s in ergebnis["stories"]], [(1, 1), (1, 1)])

    def test_eigener_aussenschritt_getrennt_auch_ohne_wirkung_auf_heute(self):
        offen = self.gezogen()
        schritt = self.aussenschritt(offen)
        self.zurueck(offen, **WARTET)
        ende = self.gezogen_nach_abschluss()
        zweiter = self.aussenschritt(ende, zweck="Ein anderer Zweck für die zweite Story, damit nichts doppelt ist")
        self.zurueck(ende, **WARTET)
        self.setze(ende, status="abgenommen")
        fremd = self.gezogen_nach_abschluss()
        self.fremder_schritt(fremd)
        self.zurueck(fremd, **WARTET)
        ergebnis = self.auswerten()
        eigen = ergebnis["eigener_aussenschritt"]
        self.assertEqual((eigen["zahl"], eigen["zahl_heute"], eigen["stories"], eigen["angelegt_von"]), (2, 1, sorted([offen, ende]), [UT]))
        self.assertEqual([a["id"] for e in eigen["rueckgaben"] for a in e["aussenschritte"]], [schritt, zweiter])
        self.assertNotIn(ende, self.je_story(ergebnis))

    def test_messschritt_an_der_story_ist_kein_eigener_aussenschritt(self):
        story = self.gezogen()
        self.aussenschritt(story)
        self.zurueck(story, **WARTET)
        with mock.patch.object(konsequenz_auswertung.aussen, "misst_an_story", lambda db, z: story):
            self.assertEqual(self.auswerten()["eigener_aussenschritt"]["zahl"], 0)
        self.assertEqual(self.auswerten()["eigener_aussenschritt"]["zahl"], 1)

    def test_commit_kommt_aus_dem_repository_des_skripts(self):
        ordner = self.home / "repo" / "plattformen"
        ordner.mkdir(parents=True)
        umgebung = konsequenz_auswertung.sicherung.git_umgebung()
        with mock.patch.object(konsequenz_auswertung, "__file__", str(ordner / "konsequenz_auswertung.py")):
            self.assertEqual(konsequenz_auswertung._commit(), "", "ohne Repository kein Commit")
            for befehl in (["init", "-q"], ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "--allow-empty", "-m", "t"]):
                subprocess.run(["git", "-C", str(ordner.parent), *befehl], check=True, env=umgebung, capture_output=True)
            kopf = subprocess.run(["git", "-C", str(ordner.parent), "rev-parse", "HEAD"], check=True, env=umgebung, capture_output=True, text=True).stdout.strip()
            self.assertEqual(konsequenz_auswertung._commit(), kopf)

    def test_negativ_kopie_mit_wal_wird_verweigert(self):
        ziel = self.kopie()
        ziel.with_name(ziel.name + "-wal").write_bytes(b"x")
        with self.assertRaises(kern.Verweigert) as fehler:
            konsequenz_auswertung.auswerten(ziel)
        self.assertEqual(fehler.exception.daten, {"feld": "db_wal"})

    def test_aufruf_nennt_den_commit(self):
        ziel = self.kopie()
        ausgabe = io.StringIO()
        with contextlib.redirect_stdout(ausgabe), mock.patch.object(konsequenz_auswertung, "_commit", lambda: "c" * 40):
            self.assertEqual(konsequenz_auswertung.main(["--db", str(ziel), "--home", str(self.home)]), 0)
        ergebnis = json.loads(ausgabe.getvalue())
        self.assertEqual(ergebnis["commit"], "c" * 40)
        with contextlib.redirect_stdout(io.StringIO()), mock.patch.object(konsequenz_auswertung, "_commit", lambda: ""):
            self.assertEqual(konsequenz_auswertung.main(["--db", str(ziel), "--home", str(self.home)]), 2, "ohne Commit kein Beleg")
        self.assertEqual({"commit", "db_sha256", "stories", "nicht_belegbar", "eigener_aussenschritt"} - set(ergebnis), set())


if __name__ == "__main__":
    unittest.main()
