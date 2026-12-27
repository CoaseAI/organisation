"""S-1278 (OPL-305): Hinweise zur Story gehen nicht im Posteingangs-Lauf verloren. k1 (a) Sperre in `bus.erledigen`, (b) sonst unverändert, (c) der Auftrag des
Story-Laufs nennt die Nachrichten zum Vorgang, (d) der Takt weckt den Story-Lauf und keinen Posteingangs-Lauf. Stand der Story und Läufe stehen als Daten."""
import json
import time

from hilfe import schreibe_json
from test_launcher import LauferTest

import backlog
import bus
import kern
import takt

HINWEIS = "task.deliverable.request"
PO, UT, ZWEITER = "a1-po", "a1-autor-1", "a1-autor-2"


class Basis(LauferTest):
    def setUp(self):
        super().setUp()
        self.budget()
        self.story = self.story_bereit()
        with self.als(UT):
            self.ok(backlog.ziehen(self.story))

    def sende(self, an=UT, code=HINWEIS, vorgang=None, text="Bitte vor dem Bericht lesen", von=PO):
        with self.als(von):
            kennung = self.ok(bus.code_senden(an, code, vorgang or self.story))["id"]
            if text:
                self.ok(bus.inhalt_senden(kennung, text))
        return kennung

    def lauf_an(self, story):
        """Die `prozess.json` des Testlaufs (COASE_RUN=run-test), wie der Launcher sie vor dem ersten Werkzeugaufruf schreibt."""
        ordner = kern.laufzeit() / "laeufe" / "run-test"
        ordner.mkdir(parents=True, exist_ok=True)
        schreibe_json(ordner / "prozess.json", {"run": "run-test", "story": story})

    def erledigen(self, kennung, agent=UT):
        with self.als(agent):
            return bus.erledigen(kennung, "info.share")

    def status(self, kennung):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM nachrichten WHERE id = ?", (kennung,)).fetchone()["status"]

    def anderer_vorgang(self):
        """Das Feature der Story: ein Vorgang, den es gibt (sonst `vorgang_unbekannt`) und den der T-UT nicht als Story umsetzt."""
        with kern.lesen() as db:
            return db.execute("SELECT parent FROM eintraege WHERE id = ?", (self.story,)).fetchone()["parent"]

    def setze(self, **werte):
        with kern.transaktion() as db:
            db.execute(f"UPDATE eintraege SET {', '.join(f'{k} = ?' for k in werte)} WHERE id = ?", (*werte.values(), self.story))

    def arbeit(self, art, agent=UT):
        return [a for a in takt.faellige_arbeit()[0] if a["art"] == art and a["agent"] == agent]


class Sperre(Basis):
    def test_a_lauf_ohne_die_story_verweigert_in_jedem_der_drei_status(self):
        for status in ("gezogen", "in_arbeit", "zurueck"):
            with self.subTest(status=status):
                self.setze(status=status)
                kennung = self.sende(text=f"Hinweis {status}", code=HINWEIS, von=PO if status == "gezogen" else "stabs-agent")
                for lauf in (None, "S-999"):  # ohne prozess.json und im Lauf einer anderen Story
                    if lauf:
                        self.lauf_an(lauf)
                    self.nein(self.erledigen(kennung), "nur_im_story_lauf")
                    self.assertEqual(self.status(kennung), "offen")
                self.lauf_an(self.story)
                self.ok(self.erledigen(kennung))
                self.assertEqual(self.status(kennung), "erledigt")
                (kern.laufzeit() / "laeufe" / "run-test" / "prozess.json").unlink()

    def test_b_andere_vorgaenge_codes_empfaenger_und_status_bleiben(self):
        anderer_vorgang = self.sende(vorgang=self.anderer_vorgang())
        anderer_code = self.sende(code="task.reminder.followup")
        nicht_halter = self.sende(an=ZWEITER)
        for kennung, agent in ((anderer_vorgang, UT), (anderer_code, UT), (nicht_halter, ZWEITER)):
            self.ok(self.erledigen(kennung, agent))
        self.setze(status="geprueft_team")
        self.ok(self.erledigen(self.sende(von="stabs-agent")))


class Auftrag(Basis):
    def lauf_buchen(self):
        with kern.transaktion() as db:
            db.execute("INSERT INTO laeufe (run, agent, instanz, modell, org_version, story, kette, ziel, topf, einheit, team, start, ende, dauer_ms, turns, "
                       "kosten_usd, is_error, permission_denials, art) VALUES ('L-alt', ?, 'I', 'm', '', ?, '', '', 'betrieb', 'A', 'A1', ?, ?, 1, 3, 0, 0, '[]', "
                       "'umsetzung')", (UT, self.story, kern.jetzt_iso(), kern.jetzt_iso()))

    def auftrag(self):
        (arbeit,) = self.arbeit("umsetzung")
        return arbeit["auftrag"]

    def test_c_nachrichten_seit_dem_letzten_lauf_auch_erledigte(self):
        alt = self.sende(code="info.share", text="alt und gelesen")
        self.ok(self.erledigen(alt))
        time.sleep(1.1)
        self.lauf_buchen()
        time.sleep(1.1)
        erledigt = self.sende(code="info.share", text="Nimm den zweiten Weg")
        self.ok(self.erledigen(erledigt))
        lang = self.sende(text="x" * (bus.HINWEIS_TEXT_MAX + 50))
        auftrag = self.auftrag()
        self.assertIn(f"- {erledigt} von {PO} an {UT} (info.share, erledigt): «Nimm den zweiten Weg»", auftrag)
        self.assertIn(f"- {lang} von {PO}", auftrag)
        self.assertIn("x" * bus.HINWEIS_TEXT_MAX + " … (gekürzt)»", auftrag)
        self.assertNotIn("x" * (bus.HINWEIS_TEXT_MAX + 1), auftrag)
        self.assertNotIn(alt, auftrag)
        self.assertNotIn("alt und gelesen", auftrag)

    def test_c_offener_hinweis_von_vor_dem_letzten_lauf_bleibt_genannt(self):
        offen = self.sende(text="noch offen")
        time.sleep(1.1)
        self.lauf_buchen()
        self.assertIn(f"- {offen} von {PO}", self.auftrag())
        self.assertIn("offen an dich", self.auftrag())

    def test_c_ohne_nachricht_kein_abschnitt(self):
        self.assertNotIn("Nachrichten zum Vorgang", self.auftrag())

    def test_c_schriftwechsel_mit_der_pruefzelle_ohne_text(self):
        with kern.lesen() as db:
            eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (self.story,)).fetchone()
        m = kern.modell()
        zelle = next(k for k, a in m["agents"].items() if kern.ist_pruefzelle(a))
        kennung = self.sende(an=zelle, code="info.share", text="verdeckter Anker", von="stabs-agent")
        with kern.lesen() as db:
            abschnitt = bus.hinweise_zur_story(db, eintrag, UT, m)
        self.assertIn(kennung, abschnitt)
        self.assertNotIn("verdeckter Anker", abschnitt)


class Wecken(Basis):
    def test_d_story_lauf_statt_eingang(self):
        for status in ("gezogen", "zurueck"):
            with self.subTest(status=status):
                if status == "zurueck":
                    with self.als(UT):
                        self.ok(backlog.zurueckgeben(self.story, "Teilstand", ursache="bau"))
                kennung = self.sende(text=f"Hinweis {status}", von=PO if status == "gezogen" else "stabs-agent")
                self.assertEqual(self.arbeit("eingang"), [])
                (umsetzung,) = [a for a in takt.faellige_arbeit()[0] if a["art"] == "umsetzung"]
                self.assertEqual(umsetzung["gegenstand"], self.story)
                self.assertIn(kennung, umsetzung["auftrag"])

    def test_d_gegenfall_andere_nachricht_weckt_den_eingang_ohne_den_hinweis(self):
        hinweis = self.sende()
        andere = self.sende(vorgang=self.anderer_vorgang(), code="task.reminder.followup")
        (eingang,) = self.arbeit("eingang")
        self.assertEqual(eingang["zustand"], andere)
        self.assertNotIn(hinweis, json.dumps(eingang))
