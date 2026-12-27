"""S-471 (A-k23 Teil 3 Rest, T-92): Ist der Hauptzweig bei der Abnahme weiter, arbeitet die Plattform ein und misst die Pflicht-Suiten neu. Erst ein Konflikt
gibt zurück; `hauptzweig_weiter` zählt nicht als Runde. Echte temporäre git-Repos wie in `test_einarbeiten`, die Suiten laufen nicht (`messlaeufe` gesetzt)."""
import json
from datetime import timedelta
from unittest import mock

import test_einarbeiten  # als Modul, damit dessen Testklassen hier nicht noch einmal laufen
from hilfe import schreibe_json
from test_prueflauf import PRODUKT

import backlog
import integration
import is_alive
import kern
import messlauf
import prueflauf
import takt


class HauptzweigWeiter(test_einarbeiten.EinarbeitenTest):
    def pflicht_suiten(self, *suiten):
        """Erst nach dem Bericht eingeschaltet: Gegenstand ist die Messung nach dem Einarbeiten, nicht das Tor am Bericht (`test_messen_gestuft`)."""
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        m["platforms"]["produkt_pruefungen"] = [*(m["platforms"].get("produkt_pruefungen") or []),
                                                {"produkt": PRODUKT, "pruefungen": [], "vor_zustimmung": list(suiten), "quelle": "Test"}]
        schreibe_json(kern.modell_pfad(), m)

    def bis_einarbeiten(self, main=None):
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        self.bis_aussen(story)
        self.pflicht_suiten("unittest", "org-plattform")
        self.main_weiter(main or {"weiter.txt": "weiter\n"})
        return story, ordner

    def laeufe(self, story):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT * FROM messlaeufe WHERE story = ? ORDER BY rowid", (story,)))

    def rueckgaben(self, story):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT * FROM rueckgaben WHERE eintrag = ? ORDER BY rowid", (story,)))

    def setzen(self, story, zustand, grund=""):
        with kern.transaktion() as db:
            db.execute("UPDATE messlaeufe SET zustand = ?, grund = ?, beendet = ? WHERE story = ?", (zustand, grund, kern.jetzt_iso(), story))

    def abnehmen(self, story):
        with self.als("a1-po"):
            return backlog.abnehmen(story, messungen=self.abnahme_messungen(story))

    def test_weiter_ohne_konflikt_arbeitet_ein_misst_neu_und_nimmt_ab(self):
        story, ordner = self.bis_einarbeiten()
        vorher = self.eintrag(story)
        self.nein(self.abnehmen(story), "hauptzweig_weiter")
        self.ok(self.schritt(story))
        neu = self.kopf(ordner)
        self.assertEqual([(z["pruefung"], z["commit_hash"], z["zustand"], z["auswahl"], z["angefordert_von"]) for z in self.laeufe(story)],
                         [(s, neu, "angefordert", "", "a1-po") for s in ("unittest", "org-plattform")])
        self.assertEqual([a for a in self.arbeit() if a[2] == story], [], "während der neuen Messung weckt der Takt niemanden")
        self.nein(self.abnehmen(story), "messlauf_offen")
        self.setzen(story, "gruen")
        self.assertEqual([a[0] for a in self.arbeit() if a[2] == story], ["abnahme"])
        self.ok(self.abnehmen(story))
        self.assertEqual(self.kopf(self.repo), neu)
        nachher = self.eintrag(story)
        self.assertEqual((nachher["status"], nachher["runde"], nachher["auto_rueckgaben"]), ("abgenommen", vorher["runde"], 0))
        self.assertEqual([r for r in self.rueckgaben(story) if r["art"] == "hauptzweig"], [], "0 Rückgaben mit Grund hauptzweig_weiter")

    def test_negativ_rot_und_ohne_ergebnis_halten_die_abnahme(self):
        story, _ = self.bis_einarbeiten()
        self.ok(self.schritt(story))
        vorher = self.kopf(self.repo)
        self.setzen(story, "rot", "exit 1")
        self.nein(self.abnehmen(story), "nachmessung_rot")
        self.setzen(story, "fehler", sorted(messlauf.OHNE_ERGEBNIS)[0])
        self.assertEqual(len(self.nein(self.abnehmen(story), "nachmessung_fehlt")["daten"]["fehlt"]), 2)
        self.assertEqual((self.kopf(self.repo), self.eintrag(story)["status"]), (vorher, "geprueft_aussen"), "der Hauptzweig bleibt")

    def test_rot_gibt_die_plattform_zurueck_ohne_pruefung_zu_wecken(self):
        story, _ = self.bis_einarbeiten()
        self.ok(self.schritt(story))
        self.setzen(story, "rot", "exit 1")
        arbeit = [a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story]
        self.assertEqual([(a["art"], a["rueckgabe_code"]) for a in arbeit], [("integration", "exit")])
        self.ok(takt._integration_zurueck(arbeit[0]))
        eintrag = self.eintrag(story)
        self.assertEqual((eintrag["status"], eintrag["auto_rueckgaben"]), ("zurueck", 1))
        self.assertEqual([(r["art"], r["von"], r["automatisch"]) for r in self.rueckgaben(story)], [("prueflauf", "takt", 1)])

    def test_rot_auch_wenn_der_hauptzweig_wieder_weiter_ist(self):
        story, _ = self.bis_einarbeiten()
        self.ok(self.schritt(story))
        self.setzen(story, "rot", "exit 1")
        self.main_weiter({"noch.txt": "weiter\n"})
        self.assertEqual([a[0] for a in self.arbeit() if a[2] == story], ["integration"])

    def ohne_ergebnis(self):
        """Der offene Lauf endet über den echten Weg des Takts ohne Ergebnis."""
        with kern.transaktion() as db:
            db.execute("UPDATE messlaeufe SET zustand = 'laeuft' WHERE zustand = 'angefordert'")
        return messlauf.abgebrochene_schliessen(kern.modell())

    def nachrichten(self, story):
        with kern.lesen() as db:
            return [z["an"] for z in db.execute("SELECT an FROM nachrichten WHERE vorgang = ? AND inhalt LIKE 'Messlauf %'", (story,))]

    def test_ohne_ergebnis_begrenzt_wiederholt_und_einmal_gemeldet(self):
        story = self.story_bereit()
        self.berichten(story, {"a.txt": "A\n"})
        self.pflicht_suiten("unittest")
        self.main_weiter({"weiter.txt": "weiter\n"})
        self.ok(self.schritt(story))
        for _ in range(1, prueflauf.ROT_MAX):
            self.assertEqual(len(self.ohne_ergebnis()), 1)
            self.assertEqual(self.nachrichten(story), [], "die Plattform misst selbst neu, ohne Nachricht je Lauf")
            self.assertEqual(len(messlauf.nachmessungen_nachholen(kern.modell())), 1)
        self.ohne_ergebnis()
        self.assertEqual(self.nachrichten(story), ["a1-po"])
        self.assertEqual(messlauf.nachmessungen_nachholen(kern.modell()), [], "am selben Tag kein weiterer Lauf")
        with kern.transaktion() as db:
            db.execute("UPDATE messlaeufe SET beendet = '2000-01-01T00:00:00+00:00' WHERE story = ?", (story,))
        self.assertEqual(len(messlauf.nachmessungen_nachholen(kern.modell())), 1, "am nächsten Tag")

    def test_is_alive_nachmessung(self):
        story = self.story_bereit()
        self.berichten(story, {"a.txt": "A\n"})
        self.pflicht_suiten("unittest")
        self.main_weiter({"weiter.txt": "weiter\n"})
        self.ok(self.schritt(story))
        self.ohne_ergebnis()

        def befund(spaeter):
            with kern.lesen() as db:
                zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
                return is_alive.pruefen(db, zeile, jetzt=kern.jetzt() + timedelta(minutes=spaeter))
        self.assertEqual((befund(30)["zustand"], befund(30)["begruendung"]["grund"]), ("wartet", "nachmessung"))
        self.assertEqual(befund(61)["zustand"], "steht", "misst die Plattform nicht neu, fällt das auf")
        for _ in range(1, prueflauf.ROT_MAX):
            messlauf.nachmessungen_nachholen(kern.modell())
            self.ohne_ergebnis()
        with kern.lesen() as db:
            zeile = dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone())
            ende = db.execute("SELECT MAX(beendet) FROM messlaeufe WHERE story = ?", (story,)).fetchone()[0]
            fehlt = messlauf.nachmessung_stand(db, kern.modell(), zeile)[1]
            self.assertEqual(messlauf.nachmessung_wartet_seit(db, zeile, fehlt), kern.zeit_lesen(kern.naechster_tag(ende)), "die nächste Messung ist erst am Folgetag fällig")

    def test_unter_stop_misst_die_plattform_nicht_nach(self):
        story, _ = self.bis_einarbeiten()
        self.ok(self.schritt(story))
        self.ohne_ergebnis()
        with mock.patch.object(kern, "stop_aktiv", return_value=True):
            self.assertEqual(messlauf.nachmessungen_nachholen(kern.modell()), [])

    def test_vor_der_regel_nur_eine_suite_gemessen_misst_die_plattform_den_rest(self):
        story, ordner = self.bis_einarbeiten()
        self.ok(self.schritt(story))
        with kern.transaktion() as db:
            db.execute("DELETE FROM messlaeufe WHERE story = ? AND pruefung = 'org-plattform'", (story,))
        self.setzen(story, "gruen")
        self.assertEqual([a for a in self.arbeit() if a[2] == story], [])
        messlauf.nachmessungen_nachholen(kern.modell())
        self.assertEqual([(z["pruefung"], z["commit_hash"], z["zustand"]) for z in self.laeufe(story)][-1], ("org-plattform", self.kopf(ordner), "angefordert"))
        self.setzen(story, "gruen")
        self.assertEqual([a[0] for a in self.arbeit() if a[2] == story], ["abnahme"])

    def test_ohne_ergebnis_weckt_niemanden_bis_neu_gemessen_ist(self):
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        self.pflicht_suiten("unittest")
        self.main_weiter({"weiter.txt": "weiter\n"})
        self.ok(self.schritt(story))
        self.setzen(story, "fehler", "lauf_abgebrochen")
        self.assertEqual([a for a in self.arbeit() if a[2] == story], [])
        with self.als("a1-teamcoach"):
            self.nein(backlog.team_pruefung(story), "nachmessung_fehlt")
        self.assertEqual(len(messlauf.nachmessungen_nachholen(kern.modell())), 1, "die Plattform misst selbst, der T-PO fordert nichts an")
        self.assertEqual(messlauf.nachmessungen_nachholen(kern.modell()), [], "nicht, solange der Lauf offen ist")
        self.assertEqual(self.laeufe(story)[-1]["commit_hash"], self.kopf(ordner))
        self.setzen(story, "gruen")
        self.assertEqual([a[0] for a in self.arbeit() if a[2] == story], ["team_pruefung"])

    def test_schon_voll_gemessen_misst_nicht_noch_einmal(self):
        story, ordner = self.bis_einarbeiten()
        self.ok(self.schritt(story))
        self.setzen(story, "gruen")
        with kern.transaktion() as db:
            eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
            self.assertEqual(messlauf.nach_einarbeiten(db, kern.modell(), eintrag, [{"produkt": PRODUKT, "nach": self.kopf(ordner)}]), [])
        self.assertEqual(len(self.laeufe(story)), 2)

    def test_konflikt_gibt_zurueck_und_misst_nicht(self):
        story = self.story_bereit()
        self.berichten(story, {"x/a.txt": "A\n"})
        self.bis_aussen(story)
        self.pflicht_suiten("unittest")
        self.main_weiter({"x": "eine Datei\n"})
        daten = self.ok(self.schritt(story))
        self.assertEqual((daten["status"], daten["grund"], self.eintrag(story)["status"]), ("zurueck", "konflikt", "zurueck"))
        self.assertEqual(len(self.rueckgaben(story)), 1)
        self.assertEqual(self.laeufe(story), [])

    def test_negativ_rueckgabe_von_hand_wegen_hauptzweig_verweigert(self):
        story, _ = self.bis_einarbeiten()
        vorher = self.eintrag(story)
        for agent in ("a1-po", "a1-teamcoach", "qs-pruefer-1"):
            with self.subTest(agent=agent), self.als(agent):
                self.nein(backlog.zurueckgeben(story, "main ist weiter", art="hauptzweig", ursache="infrastruktur"), "hauptzweig_arbeitet_plattform_ein")
        self.assertEqual((self.eintrag(story)["runde"], self.eintrag(story)["status"], self.rueckgaben(story)), (vorher["runde"], "geprueft_aussen", []))

    def test_andere_rueckgabe_bleibt_moeglich(self):
        story, _ = self.bis_einarbeiten()
        with self.als("a1-po"):
            self.ok(backlog.zurueckgeben(story, "fehlt etwas", art="sonstiges", ursache="bau"))
        self.assertEqual(self.eintrag(story)["status"], "zurueck")

    def test_ohne_pflicht_suiten_wie_bisher(self):
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        self.bis_aussen(story)
        self.main_weiter({"weiter.txt": "weiter\n"})
        self.ok(self.schritt(story))
        self.assertEqual(self.laeufe(story), [])
        kopf = self.kopf(ordner)  # vor der Abnahme: danach ist der Arbeitsbaum geräumt
        self.ok(self.abnehmen(story))
        self.assertEqual(self.kopf(self.repo), kopf)

    def test_einarbeitung_von_vor_der_regel_bleibt_abnehmbar(self):
        story, _ = self.bis_einarbeiten()
        self.ok(self.schritt(story))
        with kern.transaktion() as db:
            db.execute("DELETE FROM messlaeufe WHERE story = ?", (story,))
        self.ok(self.abnehmen(story))
        with kern.lesen() as db:
            self.assertTrue(integration.berichtet(db, self.eintrag(story)))
