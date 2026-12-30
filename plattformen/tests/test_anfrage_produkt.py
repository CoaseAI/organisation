"""S-1652 (F-329): Produkt am Anfrageticket. Geschlossene Liste, je Kanal eine Regel, keine Änderung eines fest gesetzten Werts durch die KI.

Checked by: S-1652:k1."""
import sqlite3
import unittest

import test_anfrage_eingang as eingang  # als Modul, damit dessen Testklassen hier nicht noch einmal laufen
import test_anfrage_weiterleitung as weiter

import anfrage_eingang
import anfrage_weiterleitung as weiterleitung
import kern
import tickets

REPOS = {"beispiel/org": "organisation", "beispiel/proto": "a2a", "beispiel/falsch": "crm"}
THEMEN = {"Website": "website", "mdOffice": "mdoffice", "Sonstiges": "unklar"}


class Produkt(weiter.Weiterleitung):
    def setUp(self):
        super().setUp()
        self.zuordnen(REPOS, THEMEN)
        self.nummer = 500

    def zuordnen(self, repos, themen):
        kern.json_schreiben(kern.konfiguration_pfad(), {**kern.konfiguration(), anfrage_eingang.REPOS_SCHLUESSEL: repos,
                                                        anfrage_eingang.THEMEN_SCHLUESSEL: themen})

    def github(self, repo, rumpf="Die Installation bricht ab.", link=None):
        self.nummer += 1
        issue = {**eingang.issue(rumpf, nummer=self.nummer), "html_url": link or f"https://github.com/{repo}/issues/{self.nummer}"}
        return anfrage_eingang.annehmen("github_issues", issue)["ticket"]

    def formular(self, rumpf):
        return anfrage_eingang.annehmen("formular", eingang.signiert(eingang.formular(rumpf)))["ticket"]

    def email(self, rumpf):
        return anfrage_eingang.annehmen("email", {"roh": eingang.mail(rumpf)})["ticket"]

    def waehlen(self, kennung, produkt, klasse="frage"):
        with self.als("q7-triage-1"):
            return weiterleitung.anfrage_klassifizieren(kennung, klasse, "", produkt)

    def stand(self, kennung):
        zeile = self.zeile(kennung)
        return zeile["produkt"], bool(zeile["produkt_fest"])


class Liste(Produkt):
    def test_geschlossene_liste_und_vorgabe_unklar(self):
        self.assertEqual(tickets.ANFRAGE_PRODUKTE, ("organisation", "a2a", "website", "mdoffice", "unklar"))
        for wert in (None, "", "crm", "Organisation", ["a2a"], 3):
            with self.subTest(wert=wert):
                self.assertEqual(tickets.anfrage_produkt(wert), "unklar")
        for nummer, (argumente, erwartet) in enumerate((((), "unklar"), (("crm",), "unklar"), (("a2a",), "a2a"))):
            with self.subTest(argumente=argumente), kern.transaktion() as db:
                kennung = tickets.anfrage_anlegen(db, "email", f"liste-{nummer}", *argumente)
                self.assertEqual(tickets.anfrage_lesen(db, kennung)["produkt"], erwartet)

    def test_bestand_wird_unklar(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.execute("CREATE TABLE anfrage_tickets (id TEXT PRIMARY KEY)")
        db.execute("INSERT INTO anfrage_tickets (id) VALUES ('TK-1')")
        for _ in range(2):  # zweimal ausgeführt dasselbe Schema
            kern._schritt_anfrage_produkt(db, set())
        self.assertEqual(dict(db.execute("SELECT * FROM anfrage_tickets").fetchone()), {"id": "TK-1", "produkt": "unklar", "produkt_fest": 0})


class GitHub(Produkt):
    def test_produkt_kommt_aus_dem_repo(self):
        for repo, erwartet in (("beispiel/org", "organisation"), ("Beispiel/Proto", "a2a")):
            with self.subTest(repo=repo):
                self.assertEqual(self.stand(self.github(repo)), (erwartet, True))

    def test_repo_ohne_zuordnung_ergibt_unklar(self):
        for repo in ("fremd/repo", "beispiel/falsch"):
            with self.subTest(repo=repo):
                self.assertEqual(self.stand(self.github(repo)), ("unklar", True))
        self.zuordnen("keine Tabelle", {})
        self.assertEqual(self.stand(self.github("beispiel/org")), ("unklar", True))

    def test_text_und_fremder_link_setzen_kein_produkt(self):
        text = "Thema: Website\nSiehe https://github.com/beispiel/org/issues/1"
        self.assertEqual(self.stand(self.github("fremd/repo", text)), ("unklar", True))
        for link in ("https://github.invalid/beispiel/org/issues/{n}", "https://github.com/beispiel/org/issues/{n}/x",
                     "https://github.com/beispiel/org/issues/9{n}"):
            with self.subTest(link=link):
                self.assertEqual(self.stand(self.github("", link=link.format(n=self.nummer + 1))), ("unklar", True))

    def test_ki_kann_den_wert_nicht_aendern(self):
        for repo, fest in (("beispiel/org", "organisation"), ("fremd/repo", "unklar")):
            kennung = self.github(repo)
            for versuch in ("a2a", "crm"):
                with self.subTest(repo=repo, versuch=versuch):
                    self.nein(self.waehlen(kennung, versuch), "anfrage_produkt_fest")
                    self.assertEqual(self.stand(kennung), (fest, True))
                    self.assertEqual(self.zeile(kennung)["status"], "neu")  # die Weigerung verbraucht nichts
            self.assertEqual(self.ok(self.waehlen(kennung, fest))["produkt"], fest)

    def test_bestand_eines_github_tickets_bleibt_unklar(self):
        with kern.transaktion() as db:
            kennung = tickets.anfrage_anlegen(db, "github_issues", "bestand")
        self.nein(self.waehlen(kennung, "a2a"), "anfrage_produkt_fest")
        self.assertEqual(self.ok(self.waehlen(kennung, ""))["produkt"], "unklar")


class Formular(Produkt):
    def test_eindeutiges_thema_setzt_die_plattform(self):
        kennung = self.formular("Thema: Website\nDie Seite lädt nicht.")
        self.assertEqual(self.stand(kennung), ("website", True))
        self.nein(self.waehlen(kennung, "a2a"), "anfrage_produkt_fest")
        self.assertEqual(self.ok(self.waehlen(kennung, ""))["produkt"], "website")

    def test_ohne_eindeutiges_thema_waehlt_die_ki(self):
        for rumpf in ("Ohne Themazeile.", "Thema: Fremdes\nHallo", "Thema: Sonstiges\nHallo", "Thema: Website\nThema: mdOffice\nHallo"):
            with self.subTest(rumpf=rumpf):
                kennung = self.formular(rumpf)
                self.assertEqual(self.stand(kennung), ("unklar", False))
                self.assertEqual(self.ok(self.waehlen(kennung, "mdoffice"))["produkt"], "mdoffice")
                self.assertEqual(self.stand(kennung), ("mdoffice", False))


class Mail(Produkt):
    def test_ki_waehlt_bei_der_triage(self):
        for versuch, erwartet in (("a2a", "a2a"), ("", "unklar"), ("crm", "unklar"), ("unklar", "unklar")):
            with self.subTest(versuch=versuch):
                kennung = self.email(f"Frage {versuch or 'offen'} zum Aufbau.")
                self.assertEqual(self.stand(kennung), ("unklar", False))
                self.assertEqual(self.ok(self.waehlen(kennung, versuch))["produkt"], erwartet)
                self.assertEqual(self.stand(kennung)[0], erwartet)

    def test_themazeile_in_einer_mail_zaehlt_nicht(self):
        self.assertEqual(self.stand(self.email("Thema: Website\nHallo")), ("unklar", False))

    def test_triage_sieht_den_stand(self):
        for kennung, erwartet in ((self.email("Hallo"), ("unklar", False)), (self.github("beispiel/org"), ("organisation", True))):
            with self.als("q7-triage-1"):
                sicht = self.ok(weiterleitung.anfrage_text_lesen(kennung))
            self.assertEqual((sicht["produkt"], sicht["produkt_fest"]), erwartet)


if __name__ == "__main__":
    unittest.main()
