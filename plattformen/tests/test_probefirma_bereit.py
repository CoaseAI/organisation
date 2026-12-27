"""S-482 (SV-25, Z-38 A-k1): der Durchlauf der Probefirma von der Planfreigabe bis „bereit zur Zielabnahme“, drei Stories, alle Rollen als Stubs, mit echtem
git-Repo; ersetzt ist nur die Sandbox des Prüflaufs. Den Endzustand liest der produktive Weg (`kette.endzustand`, `./firma kette Z-n`)."""
import contextlib
import copy
import io
import types

import probefirma as pf
import test_einarbeiten  # als Modul, damit dessen Testklassen hier nicht noch einmal laufen
import durchlauf_geruest as durchlauf  # ebenso

import aussen
import backlog
import bus
import cli
import kern
import kette

STORIES = 3  # SV-25: mindestens drei
ZIEL = dict(was="Beispielprodukt enthält HALLO.md", fuer_wen="Kunden", wozu="Nutzen", konsequenz="Lücke", qualitaet="hoch")


class BereitTest(durchlauf.DurchlaufTest, test_einarbeiten.EinarbeitenTest):
    """Aufbau ohne eigene Tests. `mechanisch`: die Kriterien der Fixture, die die Plattform misst (seit Entscheidung 079 k1, k2 und k3, alle mit Prüfart test);
    ihre Prüfung (test, unittest) erbt jede Story."""

    def mechanisch(self):
        return [{**k, "pruefung": "unittest"} for k in copy.deepcopy(pf.fixture()["ziel"]["kriterien"]) if k["pruefart"] == "test"]

    def vorbereiten(self, kriterien=None):
        with self.als(None):
            self.ziel = self.ok(backlog.ziel_anlegen_mensch("gruender", kriterien=kriterien or self.mechanisch(), **ZIEL))["id"]
        self.feature = self.feature_bereit(self.ziel)
        self.stories = [self.story_bereit(self.feature, freigeben=False, pruefung="unittest") for _ in range(STORIES)]
        self.p = self.planung_von(self.feature)["id"]
        self.teams_fertig(self.p)
        self.freigabe = self.planung_freigeben(self.p)

    def umsetzung(self, agent):
        self.berichten(self.story, {f"hallo/{self.story}.md": self.stub["T-UT"].antwort("bericht") + "\n"}, agent=agent)
        self.assertEqual(self.pruefen(self.story)["ergebnis"], "gruen")

    def stories_durchlaufen(self, anzahl=STORIES):
        for self.story in self.stories[:anzahl]:
            for art, agent in durchlauf.SCHRITTE[:-1]:
                getattr(self, art)(agent)

    def alles(self):
        self.stories_durchlaufen()
        self.feature_abnahme("einheit-a-po")

    def ende(self):
        with kern.lesen() as db:
            return kette.endzustand(db, self.ziel)

    def zeile(self):
        text = io.StringIO()
        with contextlib.redirect_stdout(text):
            self.assertEqual(cli.kette(types.SimpleNamespace(kennung=self.ziel)), 0)
        return text.getvalue().splitlines()[-1]


class Durchlauf(BereitTest):
    def test_beispielziel_bis_bereit_zur_zielabnahme(self):
        """Nur das Muss der Plattform (Prüfart test, k1 bis k3), belegt durch den Prüflauf jeder Story. Das ganze Beispielziel misst `test_z36_k1_ganzes_beispielziel`."""
        self.assertEqual(pf.zaehle_menschliche_messer(pf.fixture()), 0)
        self.vorbereiten()
        self.assertFalse(self.ende()["bereit"])
        self.alles()
        d = self.zaehlung()
        self.assertEqual((d["handlungen_mensch"], d["nachrichten_ohne_spur"], d["laeufe"], d["ok"]), (0, 0, [], True))
        self.assertEqual(self.ende(), {"status": "bereit", "muss_offen": [], "eintraege_offen": [], "kind_abgenommen": True, "aussenschritte_offen": [],
                                       "einwaende_offen": 0, "bereit": True})
        self.assertEqual(self.zeile(), "Endzustand: bereit zur Zielabnahme.")
        with kern.lesen() as db:
            rest = db.execute("SELECT COUNT(*) FROM eintraege WHERE parent = ? AND status = 'abgenommen'", (self.feature,)).fetchone()[0]
        self.assertEqual(rest, STORIES)
        with self.als(None):  # Gegenprobe: Das Tor sieht dasselbe. Die Abnahme liegt hinter dem Endzustand.
            self.ok(backlog.ziel_abnehmen_mensch("gruender", self.ziel))
        self.assertFalse(self.ende()["bereit"])
        self.assertEqual(self.zeile(), "Endzustand: Ziel im Status abgenommen, nicht bereit zur Zielabnahme.")

    def test_z36_k1_ganzes_beispielziel(self):
        """Alle Kriterien der Fixture, wie sie dort stehen. Seit Entscheidung 079 messen k2 und k3 wie k1 die Plattform (Prüfart test), vorher Prüfzelle und T-PO."""
        self.vorbereiten([{**k, "pruefung": "unittest"} if k["pruefart"] == "test" else k for k in pf.fixture()["ziel"]["kriterien"]])
        self.alles()
        d = self.zaehlung()
        self.assertEqual((d["handlungen_mensch"], d["nachrichten_ohne_spur"], d["ok"]), (0, 0, True))
        self.assertEqual(self.ende()["muss_offen"], [], "kein Weg ohne Menschen zu einem Ergebnis am Ziel")
        self.assertTrue(self.ende()["bereit"])


class Negativ(BereitTest):
    def test_offene_story_und_offenes_feature(self):
        self.vorbereiten()
        self.stories_durchlaufen(STORIES - 1)
        d = self.ende()
        self.assertEqual((d["bereit"], d["eintraege_offen"]), (False, sorted([self.feature, self.stories[-1]])))
        self.assertIn(self.stories[-1], self.zeile())

    def test_feature_nicht_abgenommen(self):
        self.vorbereiten()
        self.stories_durchlaufen()
        d = self.ende()
        self.assertEqual((d["bereit"], d["eintraege_offen"], d["kind_abgenommen"]), (False, [self.feature], False))

    def test_t39_offenes_muss_ohne_trotz_verweigert(self):
        """T-39: Das Ziel mit offenem Muss ist nicht bereit, und die Zielabnahme ohne `--trotz` verweigert; mit erfüllter Messung gelten beide."""
        self.vorbereiten([*self.mechanisch(), {"schluessel": "k2", "messbar": "Umsatz > 0", "pruefart": "zahl"}])
        self.alles()
        d = self.ende()
        self.assertEqual((d["bereit"], d["muss_offen"]), (False, [f"{self.ziel}:k2"]))
        self.assertIn(f"Muss nicht erfüllt: {self.ziel}:k2", self.zeile())
        with self.als(None):
            self.nein(backlog.ziel_abnehmen_mensch("gruender", self.ziel), "muss_nicht_erfuellt")
        self.assertEqual(self.status(self.ziel), "bereit")
        self.ziel_messen(self.ziel)
        self.assertTrue(self.ende()["bereit"])
        self.assertGreater(self.zaehlung()["handlungen_mensch"], 0, "die Messung eines Menschen zählt; kein Durchlauf ohne Menschen")

    def test_vererbtes_muss_ohne_gruene_messung(self):
        """Ein Muss mit vererbter Prüfart ist nicht schon durch den Status der Stories erfüllt: Jede abgenommene Story trägt den grünen Prüflauf ihrer Runde.
        Seit Entscheidung 079 tragen k1, k2 und k3 dieselbe vererbte Prüfung (test, unittest); ein fehlender grüner Prüflauf hält darum alle drei."""
        self.vorbereiten()
        alle = [f"{self.ziel}:k1", f"{self.ziel}:k2", f"{self.ziel}:k3"]
        self.assertEqual(self.ende()["muss_offen"], alle, "noch keine Messung")
        self.alles()
        self.assertTrue(self.ende()["bereit"])
        for spalte, wert in (("ergebnis", "rot"), ("runde", 99), ("version", 99)):
            with self.subTest(spalte=spalte):
                with kern.transaktion() as db:
                    alt = db.execute(f"SELECT id, {spalte} AS wert FROM prueflaeufe WHERE story = ? AND kriterium = 's1'", (self.stories[1],)).fetchall()
                    db.execute(f"UPDATE prueflaeufe SET {spalte} = ? WHERE story = ? AND kriterium = 's1'", (wert, self.stories[1]))
                self.assertEqual((self.ende()["bereit"], self.ende()["muss_offen"]), (False, alle))
                self.assertIn(f"Muss nicht erfüllt: {self.ziel}:k1", self.zeile())
                with kern.transaktion() as db:
                    for z in alt:
                        db.execute(f"UPDATE prueflaeufe SET {spalte} = ? WHERE id = ?", (z["wert"], z["id"]))
        self.assertTrue(self.ende()["bereit"])

    def test_nicht_erfuelltes_muss(self):
        """Ein ausdrückliches nicht_erfuellt am Ziel hält jedes Muss, auch die vererbten (k1, k3) und das zahl-Kriterium k2 (es ersetzt als Fassung 2 das k2 der
        Fixture). Seit Entscheidung 079 ist k3 ebenfalls vererbt und darum in der Liste."""
        self.vorbereiten([*self.mechanisch(), {"schluessel": "k2", "messbar": "Umsatz > 0", "pruefart": "zahl"}])
        self.alles()
        self.ziel_messen(self.ziel, "nicht_erfuellt")  # misst auch k1 und k3 mit vererbter Prüfart
        self.assertEqual((self.ende()["bereit"], self.ende()["muss_offen"]), (False, [f"{self.ziel}:k1", f"{self.ziel}:k2", f"{self.ziel}:k3"]))

    def test_offener_aussenschritt_am_ziel_am_feature(self):
        for stelle in ("ziel", "feature"):
            with self.subTest(stelle=stelle):
                if stelle == "ziel":
                    self.vorbereiten()
                    with self.als("einheit-a-po"):
                        am_feature = self.ok(aussen.aussenschritt_anlegen("probe", self.feature, "Zweck", "Erwartet", wirkung="keine"))["id"]
                    self.assertEqual(self.ende()["aussenschritte_offen"], [am_feature])
                    self.assertFalse(self.ende()["bereit"])
                else:
                    with self.als("stabs-agent"):
                        am_ziel = self.ok(aussen.aussenschritt_anlegen("probe", self.ziel, "Zweck Ziel", "Erwartet", wirkung="keine"))["id"]
                    self.assertEqual(self.ende()["aussenschritte_offen"], [am_feature, am_ziel])

    def test_aussenschritt_haelt_fertiges_ziel(self):
        self.vorbereiten()
        self.alles()
        self.assertTrue(self.ende()["bereit"])
        with self.als("stabs-agent"):
            schritt = self.ok(aussen.aussenschritt_anlegen("probe", self.ziel, "Zweck", "Erwartet", wirkung="keine"))["id"]
        self.assertEqual((self.ende()["bereit"], self.ende()["aussenschritte_offen"]), (False, [schritt]))
        self.assertIn(f"Außenschritt offen: {schritt}", self.zeile())

    def test_offener_kriterienantrag_haelt_wie_die_zielabnahme(self):
        """S-507 und S-482: eine Wahrheit. Der Antrag hält Endzustand und Zielabnahme, danach geben beide frei."""
        self.vorbereiten([*self.mechanisch(), {"schluessel": "k2", "messbar": "Umsatz > 0", "pruefart": "zahl"}])
        self.alles()
        self.ziel_messen(self.ziel)
        self.assertTrue(self.ende()["bereit"])
        with self.als("stabs-agent"):
            antrag = self.ok(backlog.kriterium_aendern_beantragen(self.ziel, "k2", "Umsatz > 0, je Monat", "zahl", "genauer"))["id"]
        self.assertEqual((self.ende()["bereit"], self.ende()["antraege_offen"]), (False, [antrag]))
        self.assertIn(f"Kriterienantrag offen: {antrag}", self.zeile())
        with self.als(None):
            self.nein(backlog.ziel_abnehmen_mensch("gruender", self.ziel), "kriterium_antrag_offen")
        with kern.transaktion() as db:
            db.execute("UPDATE kriterium_antraege SET status = 'abgelehnt' WHERE id = ?", (antrag,))
        self.assertTrue(self.ende()["bereit"])
        with self.als(None):
            self.ok(backlog.ziel_abnehmen_mensch("gruender", self.ziel))

    def test_offener_soll_messschritt_haelt_nicht_wie_die_zielabnahme(self):
        """S-533 und S-482: Nur der Messschritt zu einem Soll am Ziel hält nicht; ein Schritt zum Muss hält beide."""
        self.vorbereiten([*self.mechanisch(), {"schluessel": "k2", "messbar": "Umsatz > 0", "pruefart": "zahl", "stufe": "soll"}])
        self.alles()
        with kern.transaktion() as db:
            db.execute("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt, kriterium) "
                       "VALUES ('AS-900', 'messung', ?, 'z', 'e', 'gruender', '', '[]', '', 'anfrage', 'stabs-agent', ?, ?)",
                       (self.ziel, kern.jetzt_iso(), f"{self.ziel}:k2"))
        self.assertEqual((self.ende()["bereit"], self.ende()["aussenschritte_offen"]), (True, []))
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET stufe = 'muss' WHERE eintrag = ? AND schluessel = 'k2'", (self.ziel,))
        self.assertEqual((self.ende()["bereit"], self.ende()["aussenschritte_offen"]), (False, ["AS-900"]))
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET stufe = 'soll' WHERE eintrag = ? AND schluessel = 'k2'", (self.ziel,))
        with self.als(None):
            self.assertEqual(self.ok(backlog.ziel_abnehmen_mensch("gruender", self.ziel))["soll_offen"], ["AS-900"])

    def test_vererbtes_muss_mit_ausdruecklichem_nicht_erfuellt(self):
        self.vorbereiten()
        self.alles()
        self.assertTrue(self.ende()["bereit"])
        with self.als(None):
            self.ok(backlog.kriterium_ergebnis_mensch("gruender", self.ziel, "k1", "nicht_erfuellt", "Zielmessung"))
        self.assertEqual((self.ende()["bereit"], self.ende()["muss_offen"]), (False, [f"{self.ziel}:k1"]))

    def test_vererbtes_muss_an_anderem_commit_oder_ohne_ein_produkt(self):
        """Der grüne Prüflauf zählt nur am berichteten Commit und nur, wenn jedes berichtete Produkt belegt ist. Seit Entscheidung 079 hängen k1, k2 und k3 an
        derselben vererbten Prüfung; fehlt der Beleg, sind alle drei offen."""
        self.vorbereiten()
        self.alles()
        self.assertTrue(self.ende()["bereit"])
        alle = [f"{self.ziel}:k1", f"{self.ziel}:k2", f"{self.ziel}:k3"]
        with kern.transaktion() as db:
            alt = db.execute("SELECT id, commit_hash FROM prueflaeufe WHERE story = ? AND kriterium = 's1'", (self.stories[1],)).fetchall()
            db.execute("UPDATE prueflaeufe SET commit_hash = ? WHERE story = ? AND kriterium = 's1'", ("0" * 40, self.stories[1]))
        self.assertEqual((self.ende()["bereit"], self.ende()["muss_offen"]), (False, alle))
        with kern.transaktion() as db:
            for z in alt:
                db.execute("UPDATE prueflaeufe SET commit_hash = ? WHERE id = ?", (z["commit_hash"], z["id"]))
        self.assertTrue(self.ende()["bereit"])
        with kern.transaktion() as db:
            db.execute("INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) SELECT id, runde, 'zweites', ?, 'R-1', 't' FROM eintraege "
                       "WHERE id = ?", ("1" * 40, self.stories[1]))
        self.assertEqual((self.ende()["bereit"], self.ende()["muss_offen"]), (False, alle))

    def test_vererbtes_muss_nur_an_der_kette_des_berichteten_stands(self):
        """Der Stand vor einer Einarbeitung zählt nur, wenn sie nach dem Bericht kam und zum berichteten Stand führt."""
        self.vorbereiten()
        self.alles()
        story = self.stories[1]
        with kern.transaktion() as db:
            alt = db.execute("SELECT commit_hash FROM prueflaeufe WHERE story = ? AND kriterium = 's1'", (story,)).fetchone()[0]
            stand = db.execute("SELECT produkt, runde, commit_hash FROM berichtsstaende WHERE story = ?", (story,)).fetchone()
            self.assertEqual(stand["commit_hash"], alt)
            db.execute("UPDATE prueflaeufe SET commit_hash = ? WHERE story = ? AND kriterium = 's1'", ("2" * 40, story))
        for nach, zeit, bereit in ((alt, "2000-01-01T00:00:00+00:00", False), ("3" * 40, "2999-01-01T00:00:00+00:00", False), (alt, "2999-01-01T00:00:00+00:00", True)):
            with self.subTest(nach=nach, zeit=zeit):
                with kern.transaktion() as db:
                    db.execute("DELETE FROM einarbeitungen WHERE story = ?", (story,))
                    db.execute("INSERT INTO einarbeitungen (id, story, runde, produkt, von_commit, nach_commit, main_sha, zeit) VALUES ('EI-900', ?, ?, ?, ?, ?, '', ?)",
                               (story, stand["runde"], stand["produkt"], "2" * 40, nach, zeit))
                self.assertEqual(self.ende()["bereit"], bereit)

    def test_handlung_eines_menschen_zaehlt_auch_im_endzustand(self):
        self.vorbereiten()
        self.alles()
        kern.nachweis("backlog.probe", {"id": self.ziel}, akteur="gruender")
        d = self.zaehlung()
        self.assertEqual((d["handlungen_mensch"], d["ok"], self.ende()["bereit"]), (1, False, True))

    def test_nachricht_ohne_trace_oder_code_zaehlt_auch_im_endzustand(self):
        self.vorbereiten()
        self.alles()
        with kern.transaktion() as db:
            bus.systemnachricht(db, "plattform", "a1-po", "info.share", "V-1")
        for feld in ("trace_id", "code"):
            with self.subTest(feld=feld):
                with kern.transaktion() as db:
                    echt = db.execute(f"SELECT {feld} FROM nachrichten WHERE vorgang = 'V-1'").fetchone()[0]
                    db.execute(f"UPDATE nachrichten SET {feld} = '' WHERE vorgang = 'V-1'")
                d = self.zaehlung()
                self.assertEqual((d["nachrichten_ohne_spur"], d["ok"]), (1, False))
                with kern.transaktion() as db:
                    db.execute(f"UPDATE nachrichten SET {feld} = ? WHERE vorgang = 'V-1'", (echt,))

    def test_ohne_ziel_kein_endzustand(self):
        self.vorbereiten()
        with kern.lesen() as db:
            self.assertIsNone(kette.endzustand(db, "Z-999"))
            self.assertIsNone(kette.endzustand(db, self.feature))
        self.assertEqual(kette.endzustand_zeile(None), "Endzustand: Ziel unbekannt.")
