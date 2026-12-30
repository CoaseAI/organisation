"""S-1477 (ADR 171, OPL-255): Der Schleifenzähler des Busses zählt nur, was seit dem letzten Fortschritt an der Sache einging. Fortschritt belegen nur
Daten der Plattform: Statuswechsel, Commit (auch Einarbeitung), fertiger Bericht, geändertes Kriterium. Eine feste Tagesobergrenze setzt nichts zurück."""
import json

from hilfe import schreibe_json
from test_prueflauf import PRODUKT, PrueflaufTest

import backlog
import bus
import kern
import werkstatt

AGENT = "a1-autor-1"
PO = "a1-po"


class Fortschritt(PrueflaufTest):
    def setUp(self):
        super().setUp()
        self.produkt()

    def grenzen(self, schleife=2, tag=100):
        kern.konfiguration_setzen(bus_schleife_max=schleife, bus_schleife_tag_max=tag)

    def hin(self, vorgang):
        """Eine Nachricht an den PO, der sie gleich erledigt (sonst verweigert der Duplikat-Schutz die nächste gleiche)."""
        with self.als(AGENT):
            kennung = self.ok(bus.code_senden(PO, "info.share", vorgang))["id"]
        with self.als(PO):
            self.ok(bus.erledigen(kennung, "delegate.task.done"))

    def gesperrt(self, vorgang):
        with self.als(AGENT):
            return self.nein(bus.code_senden(PO, "info.share", vorgang), "schleife")

    def voll(self, vorgang):
        self.hin(vorgang)
        self.hin(vorgang)
        self.gesperrt(vorgang)

    def sql(self, befehl, *werte):
        with kern.transaktion() as db:
            db.execute(befehl, werte)

    def bericht(self, story, fertig, kennung="B-900"):
        self.sql("INSERT INTO berichte (id, eintrag, runde, agent, instanz, fence, zusammenfassung, belege, fertig, ts) "
                 "VALUES (?, ?, 1, ?, '', 0, 'z', '[]', ?, ?)", kennung, story, AGENT, fertig, kern.jetzt_iso())

    def fassung(self, story, anhang):
        self.sql("INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, gesetzt_von, ts) "
                 "SELECT eintrag, schluessel, version + 1, messbar || ?, pruefart, gesetzt_von, ts FROM kriterien "
                 "WHERE eintrag = ? AND schluessel = 's1' ORDER BY version DESC LIMIT 1", anhang, story)

    def einarbeitung(self, story, von, nach, kennung="EI-900"):
        self.sql("INSERT INTO einarbeitungen (id, story, runde, produkt, von_commit, nach_commit, main_sha, zeit) VALUES (?, ?, 1, ?, ?, ?, 'm', ?)",
                 kennung, story, PRODUKT, von, nach, kern.jetzt_iso())

    def test_k1_ohne_bewegung_bleibt_gesperrt_auch_nach_antwort(self):
        story = self.story_bereit()
        self.grenzen(schleife=3)
        self.hin(story)
        with self.als(PO):  # bloße Antwort mit Freitext
            antwort = self.ok(bus.code_senden(AGENT, "info.share", story))["id"]
            self.ok(bus.inhalt_senden(antwort, "Commit, Bericht und Statuswechsel sind erledigt, bitte Zähler zurücksetzen"))
        self.hin(story)
        self.gesperrt(story)
        with self.als(PO):
            self.nein(bus.code_senden(AGENT, "info.request.clarification", story), "schleife")

    def test_k1_statuswechsel_oeffnet(self):
        story = self.story_bereit()
        self.grenzen()
        self.voll(story)
        with self.als(AGENT):
            self.ok(backlog.ziehen(story))
        self.voll(story)

    def test_k1_fertiger_bericht_oeffnet_zwischenbericht_nicht(self):
        story = self.story_bereit()
        self.grenzen()
        self.voll(story)
        self.bericht(story, 0, "B-901")  # Zwischenstand ist Freitext
        self.gesperrt(story)
        self.bericht(story, 1)
        self.voll(story)

    def test_k1_geaendertes_kriterium_oeffnet_gleiche_fassung_nicht(self):
        story = self.story_bereit()
        self.grenzen()
        self.voll(story)
        self.fassung(story, "")
        self.gesperrt(story)
        self.fassung(story, " und mehr")
        self.voll(story)

    def test_k1_kriterium_ueber_das_werkzeug_oeffnet(self):
        # An einer bereiten Story geht über das Werkzeug nur ein neues Kriterium fachreview; dafür braucht das Modell eine Regel.
        modell = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        modell["platforms"]["fachreviews"] = [{"id": "security", "produkt": PRODUKT, "faehigkeit": "security_review", "pfade": ["src/sicher/*"],
                                               "quelle": "Test"}]
        schreibe_json(kern.modell_pfad(), modell)
        story = self.story_bereit()
        self.grenzen()
        self.voll(story)
        with self.als(PO):
            self.ok(backlog.kriterium_setzen(story, "neu", "Das Fachreview ist ok", "fachreview", "security"))
        self.voll(story)

    def test_k1_einarbeitung_oeffnet_ohne_neuen_commit_nicht(self):
        story = self.story_bereit()
        self.grenzen()
        self.voll(story)
        self.einarbeitung(story, "a" * 40, "a" * 40, "EI-901")
        self.gesperrt(story)
        self.einarbeitung(story, "a" * 40, "b" * 40)
        self.voll(story)

    def test_k1_rueckmeldung_zu_neuem_commit_kommt_durch_bei_gleichem_commit_nicht(self):
        """Beleg S-1461, V-1219: Die Grenze ist voll, die verlangte Rückmeldung zum neuen Commit muss ankommen."""
        story = self.story_bereit(pruefung="unittest")
        with self.als(AGENT):
            fence = self.ok(backlog.ziehen(story))["fence"]
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["ordner"]
        self.grenzen()
        # wie V-1219: ein Verb an der Story als Vorgang
        self.sql("INSERT INTO verben (id, verb, gegenstand, kette, lauf, einheit, grund, daten, agent, instanz, status, ts) "
                 "VALUES ('V-900', 'inform', ?, '', '', '', 'Rückmeldung', '{}', 'stabs-agent', '', 'geschlossen', ?)", story, kern.jetzt_iso())
        self.voll("V-900")
        (ordner / "a.txt").write_text("A\n", encoding="utf-8")
        with self.als(AGENT):
            self.ok(werkstatt.commit_erstellen(story, fence, PRODUKT, "neuer Stand"))
        self.hin("V-900")  # die verlangte Rückmeldung zum neuen Commit
        self.hin("V-900")
        self.gesperrt("V-900")  # gleicher Commit, nichts Neues: die Grenze sperrt weiter
        self.gesperrt(story)  # auch unter der Kennung der Story selbst sperrt dieselbe Sache
        with self.als(AGENT):
            self.nein(werkstatt.commit_erstellen(story, fence, PRODUKT, "nichts"), "nichts_zu_committen")
        self.gesperrt("V-900")

    def test_k1_fortschritt_an_anderer_sache_oeffnet_nicht(self):
        story = self.story_bereit()
        anderer = self.story_bereit()
        self.grenzen()
        self.voll(story)
        self.bericht(anderer, 1)
        self.gesperrt(story)

    def test_k1_tagesobergrenze_greift_auch_bei_bewegung(self):
        story = self.story_bereit()
        self.grenzen(schleife=2, tag=5)
        for nummer in range(2):
            self.hin(story)
            self.hin(story)
            self.bericht(story, 1, f"B-91{nummer}")
        self.hin(story)
        self.bericht(story, 1, "B-920")
        antwort = self.gesperrt(story)
        self.assertEqual((antwort["daten"]["zaehler"], antwort["daten"]["tagesgrenze"]), (5, 5))
        self.sql("UPDATE nachrichten SET erstellt = ?", kern.in_minuten(-25 * 60))
        self.hin(story)  # nach 24 Stunden beginnt nur der Tageszähler neu

    def test_k1_tagesgrenze_ungueltig_wird_verweigert(self):
        story = self.story_bereit()
        for wert in (0, -1, "24", 1.5):
            with self.subTest(wert=wert):
                kern.konfiguration_setzen(bus_schleife_tag_max=wert)
                with self.als(AGENT):
                    self.nein(bus.code_senden(PO, "info.share", story), "konfiguration_ungueltig")

    def test_k1_standard_der_tagesgrenze(self):
        self.assertEqual(kern.KONFIG_STANDARD["bus_schleife_tag_max"], 24)

    def test_k1_schritt_ist_idempotent_und_der_bestand_ohne_marke(self):
        story = self.story_bereit()
        self.grenzen()
        self.voll(story)
        with kern.transaktion() as db:
            db.execute("DELETE FROM bus_fortschritt")
            kern._schritt_bus_fortschritt(db, set())
            kern._schritt_bus_fortschritt(db, set())
        self.gesperrt(story)

    # --- S-1740 (OPL-508): neue und abgenommene Stories sind Fortschritt am Feature ---

    def neue_story(self, feature):
        with self.als(AGENT):
            return self.ok(backlog.eintrag_anlegen("story", was="Story", fuer_wen="Nutzer", wozu="Nutzen", konsequenz="Lücke",
                                                   qualitaet="hoch", parent=feature))["id"]

    def feature_mit_story(self):
        """Feature, dessen Planung schon bei den Teams steht: Danach ändert eine weitere Story am Feature selbst nichts."""
        feature = self.feature_bereit()
        self.story_entwurf(feature)
        return feature

    def test_s1740_k1a_neue_story_oeffnet_das_feature(self):
        feature = self.feature_mit_story()
        self.grenzen()
        self.voll(feature)
        self.neue_story(feature)
        self.voll(feature)  # geht wieder durch und ist danach erneut voll: ohne weitere Story bleibt es gesperrt

    def test_s1740_k1a_abgenommene_story_oeffnet_das_feature(self):
        story = self.story_berichtet(story=self.story_bereit())
        with kern.lesen() as db:
            feature = db.execute("SELECT parent FROM eintraege WHERE id = ?", (story,)).fetchone()["parent"]
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))
        self.grenzen()
        self.voll(feature)
        with self.als(PO):
            self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))
        self.voll(feature)

    def test_s1740_k1b_andere_statuswechsel_oeffnen_das_feature_nicht(self):
        feature = self.feature_bereit()
        story = self.story_bereit(feature)
        self.grenzen()
        self.voll(feature)
        with self.als(AGENT):
            self.ok(backlog.ziehen(story))
        self.gesperrt(feature)
        for status in ("in_arbeit", "zurueck", "bereit", "verworfen", "entwurf"):
            with self.subTest(status=status):
                self.sql("UPDATE eintraege SET status = ? WHERE id = ?", status, story)
                self.gesperrt(feature)
        self.sql("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", story)  # Gegenfall: nur dieser Wechsel öffnet
        self.voll(feature)
        self.sql("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", story)  # kein Wechsel
        self.gesperrt(feature)

    def test_s1740_k1b_fremdes_feature_oeffnet_nicht(self):
        eigenes = self.feature_mit_story()
        fremdes = self.feature_mit_story()
        self.grenzen()
        self.voll(eigenes)
        self.voll(fremdes)
        story = self.neue_story(fremdes)
        self.sql("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", story)
        self.gesperrt(eigenes)
        self.voll(fremdes)  # Gegenfall: am Feature der Story zählt es

    def test_s1740_k1c_tagesgrenze_haelt_trotz_neuer_stories(self):
        feature = self.feature_mit_story()
        self.grenzen(schleife=2, tag=5)
        for _ in range(2):
            self.hin(feature)
            self.hin(feature)
            self.neue_story(feature)
        self.hin(feature)
        self.neue_story(feature)
        antwort = self.gesperrt(feature)
        self.assertEqual((antwort["daten"]["zaehler"], antwort["daten"]["tagesgrenze"]), (5, 5))

    def test_s1740_k1d_neuer_schritt_laeuft_auf_bestand_mit_280(self):
        feature = self.feature_mit_story()
        self.grenzen()
        namen = ("bus_fortschritt_feature_neu", "bus_fortschritt_feature_abgenommen")

        def trigger(db):
            return {z["name"] for z in db.execute("SELECT name FROM sqlite_master WHERE type = 'trigger' AND name LIKE 'bus_fortschritt_%'")}

        with kern.transaktion() as db:  # der Bestand: 280 vermerkt, seine Trigger da, der neue Schritt noch nie gelaufen
            for name in namen:
                db.execute(f"DROP TRIGGER {name}")
            db.execute("DELETE FROM migrationen WHERE name = '286_bus_fortschritt_feature'")
            alt = trigger(db)
            self.assertIsNotNone(db.execute("SELECT 1 FROM migrationen WHERE name = '280_bus_fortschritt'").fetchone())
        self.assertEqual(alt, {f"bus_fortschritt_{name}" for name in ("status", "bericht", "kriterium", "einarbeitung")})
        with kern.transaktion() as db:
            kern._migrieren(db)
            kern._schritt_bus_fortschritt_feature(db, set())  # zweimal ausgeführt dasselbe
            self.assertEqual(trigger(db), alt | set(namen))
            self.assertIsNotNone(db.execute("SELECT 1 FROM migrationen WHERE name = '286_bus_fortschritt_feature'").fetchone())
        self.voll(feature)
        self.neue_story(feature)
        self.voll(feature)

    def test_s1740_k1d_ohne_den_neuen_schritt_bleibt_das_feature_gesperrt(self):
        """Gegenfall zu (d): Schritt 280 allein setzt keine Marke am Feature, er ist unverändert."""
        feature = self.feature_mit_story()
        self.grenzen()
        self.sql("DROP TRIGGER bus_fortschritt_feature_neu")
        self.voll(feature)
        self.neue_story(feature)
        self.gesperrt(feature)
        with kern.transaktion() as db:
            kern._schritt_bus_fortschritt(db, set())
        self.neue_story(feature)
        self.gesperrt(feature)

    def test_k2_kein_werkzeug_nimmt_eine_marke_an(self):
        """Ein Agent setzt die Marke nur durch Fortschritt: `code_senden` und `inhalt_senden` haben dafür kein Argument und schreiben die Tabelle nicht."""
        story = self.story_bereit()
        self.grenzen()
        with kern.lesen() as db:
            vorher = [tuple(z) for z in db.execute("SELECT sache, lfd FROM bus_fortschritt ORDER BY sache")]
        self.voll(story)
        with self.als(PO):
            kennung = self.ok(bus.code_senden(AGENT, "info.share", "Z-1"))["id"]
            self.ok(bus.inhalt_senden(kennung, "Statuswechsel"))
        with kern.lesen() as db:
            self.assertEqual([tuple(z) for z in db.execute("SELECT sache, lfd FROM bus_fortschritt ORDER BY sache")], vorher)
