"""S-726 (Z-38 A-k6, Feature F-178, k1; Träger A-k6 Teil k6-Epic und k6-Zwischen, R-35, H-40): Pflichttests k6-Epic und k6-Zwischen.

Eine Änderung an einem Kriterium wird erst nach blinder Prüfung wirksam (F-128 A-k6), transitiv über Story und Epic und auch zwischen zwei Prüfungen. Die
Story baut keinen Code und kein Recht: Sie belegt den Weg von S-691 (Ersetzen und Schärfen, `kriterien_k6_schalter`) und S-692 (Zwischenfreigabe der Art
kriterium, `planpruefung.zwischen_schalter`). Beide Schalter und der Planprüfer werden nur in der Fixture eingeschaltet, über den Weg des Gründers bzw. wie in
den Tests der Vorgänger; ausgeliefert bleibt alles aus. „Transitiv über Epic“ heißt (Antworten zu S-726, Frage 5): Ziel → Epic → Feature → Story, die Story
trägt das Feature, das Feature trägt das Epic; geändert wird ein Story-Kriterium dieser Kette. DA-2 ist nicht Grundlage."""
import unittest

import test_s692_zwischenfreigabe as zw  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal
import test_s691_kriterien_k6 as k6

import backlog
import kern

EPIC_TEXT = dict(was="Epic", fuer_wen="Kunden", wozu="Nutzen", konsequenz="Lücke", qualitaet="hoch")
EPIC_KRITERIEN = [{"schluessel": "e1", "messbar": "Muss: Kunden kommen wieder", "pruefart": "zahl"}]
ALT = "Test grün"  # s1 der Story `alt` aus der Fixture (hilfe.story_bereit)
ZWEITE = "Test grün, auch unter Last, je Lauf"


class Fassung:
    """Lesehilfen: die geltende Fassung eines Kriteriums."""

    def fassung(self, eintrag, schluessel="s1"):
        with kern.lesen() as db:
            k = {z["schluessel"]: z for z in backlog._kriterien_aktuell(db, eintrag)}[schluessel]
        return k["version"], k["messbar"]


class EpicAufbau(Fassung, k6.Aufbau):
    """Wie S-691, aber das Feature hängt an einem Epic des Ziels: Ziel → Epic → Feature → Story. Das Feature-Kriterium f1 trägt das Epic-Kriterium e1, s1 der
    Story trägt f1 (`hilfe.traeger_setzen` über das echte Verb `kriterium_traegt`)."""

    def ziel_bereit(self):
        ziel = super().ziel_bereit()
        with self.als(None):
            self.epic = self.ok(backlog.epic_anlegen_mensch("gruender", ziel, kriterien=EPIC_KRITERIEN, **EPIC_TEXT))["id"]
        return self.epic

    def einheiten_fertig(self, planung_id):
        """Wie `hilfe.einheiten_fertig`, aber ein Feature unter dem Epic zählt als Beitrag zum Ziel des Epics (die Abkürzung dort vergleicht nur `parent`)."""
        import planung
        m = kern.modell()
        with kern.lesen() as db:
            ziele = planung._ziele(db, planung_id)
            zu_ziel = {f["id"]: (db.execute("SELECT parent FROM eintraege WHERE id = ?", (f["parent"],)).fetchone()["parent"] if f["parent"] == self.epic
                                 else f["parent"]) for f in planung._features(db, planung_id)}
            einheit_von = {f["id"]: f["einheit"] for f in planung._features(db, planung_id)}
            beteiligt = planung.einheiten_der_planung(db, planung_id, m)
        for einheit in beteiligt:
            self.traeger_nachtragen(planung_id, einheit=einheit)
        for einheit, po in beteiligt.items():
            with self.als(po):
                for ziel in ziele:
                    if not any(einheit_von[f] == einheit and z == ziel for f, z in zu_ziel.items()):
                        self.ok(planung.nicht_betroffen(planung_id, ziel, "kein Beitrag"))
                self.impulse_beantworten(planung_id, "einheit", einheit)
                self.ok(planung.einheit_fertig(planung_id))
    def bericht_nicht_bestanden(self, antrag):
        """Wie `k6.Aufbau.bericht`, auf dem echten Weg (`pruefung_kriterium_abgeben`) zum Plan-Hash nach der Änderung, aber mit einem Befund mit Regel-ID und
        Schwere hoch: Die Plattform rechnet `nicht_bestanden` (G-23, `planpruefer.urteil_rechnen`)."""
        import planpruefer
        import planpruefung
        paket = self.stand(antrag)["paket"]
        befund = {"regel": "R-1", "kennung": "B-726", "text": "Einwand mit Regel-ID", "zitat": "", "schwere": "hoch"}
        with self.als(k6.PRUEFER):
            return planpruefung.pruefung_kriterium_abgeben(antrag, planpruefer.eingabe_sha256(paket), {"planung": self.p, "plan_hash": paket["plan_hash"],
                                                                                                      "urteil": "nicht_bestanden", "befunde": [befund]})

    def kette_steht(self):
        """Die Kette Story → Feature → Epic steht, wie k6-Epic sie verlangt."""
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT parent FROM eintraege WHERE id = ?", (self.feature,)).fetchone()["parent"], self.epic)
            self.assertEqual(db.execute("SELECT ebene, parent FROM eintraege WHERE id = ?", (self.epic,)).fetchone()["ebene"], "epic")
        self.assertIn(f"{self.feature}:{self.f1}", [t for t, _ in self.traeger(self.alt, "s1")])
        self.assertIn(f"{self.epic}:e1", [t for t, _ in self.traeger(self.feature, self.f1)])


class S726K6Epic(EpicAufbau):
    def test_s726_k6_epic_wirkung_erst_nach_blinder_pruefung(self):
        """k1 (a): Über die Epic-Kette gilt die alte Fassung bis zur Erteilung nach bestandener blinder Prüfung zum Plan-Hash nach der Änderung, danach die neue.
        Ein Bericht genügt; die Träger bis zum Epic bleiben stehen."""
        self.kette_steht()
        self.einschalten()
        vorher = self.plan_hash()
        kennung = self.beantragt()["id"]
        freigabe_id = self.ok(self.zustimmen(kennung))["freigabe"]
        stand = self.stand(kennung)
        self.assertEqual(stand["vorher"], vorher)
        self.assertNotEqual(stand["nachher"], vorher)
        self.assertEqual(self.fassung(self.alt), (1, ALT), "vor der Prüfung gilt die alte Fassung")
        bericht = self.ok(self.bericht(kennung))
        self.assertEqual((bericht["urteil"], bericht["plan_hash"]), ("bestanden", stand["nachher"]))
        self.assertEqual(self.fassung(self.alt), (1, ALT), "der Bericht allein ändert nichts")
        self.assertEqual(self.plan_hash(), vorher)
        self.ok(self.architekt_erteilt(freigabe_id))
        self.assertEqual(self.fassung(self.alt), (2, k6.SCHAERFEN), "nach der Erteilung gilt die neue Fassung")
        self.assertEqual(self.plan_hash(), stand["nachher"])
        self.assertEqual(self.traeger(self.alt, "s1"), [(f"{self.feature}:{self.f1}", 2)])
        self.assertIn(f"{self.epic}:e1", [t for t, _ in self.traeger(self.feature, self.f1)])
        self.assertEqual([(z["antrag"], z["pruefung"], z["plan_hash_neu"]) for z in self.fortschreibungen()], [(kennung, bericht["id"], stand["nachher"])])

    def test_s726_k6_epic_negativ_ohne_bestandene_pruefung_nicht_wirksam(self):
        """k1 (a), Negativtest: Ohne bestandene Prüfung zu diesem Plan-Hash verweigert die Erteilung, die alte Fassung gilt weiter: ohne Bericht
        (`pruefung_fehlt`) und mit einem Bericht, dessen Plan-Hash nicht mehr der nach der Änderung ist (`pruefung_anderer_plan`)."""
        self.kette_steht()
        kennung, freigabe_id = self.bereit_zur_erteilung()
        vorher = self.plan_hash()
        self.nicht_erteilt(freigabe_id, "pruefung_fehlt")
        self.assertEqual(self.fassung(self.alt), (1, ALT))
        self.ok(self.bericht(kennung))
        self.sql("UPDATE eintraege SET braucht = 'anders' WHERE id = ?", self.story)
        self.nicht_erteilt(freigabe_id, "pruefung_anderer_plan")
        self.assertEqual(self.fassung(self.alt), (1, ALT))
        self.assertEqual(self.fortschreibungen(), [])
        self.assertNotEqual(self.plan_hash(), vorher, "nur die Änderung der Fixture, nicht der Antrag")
        self.assertIn(f"{self.epic}:e1", [t for t, _ in self.traeger(self.feature, self.f1)])

    def test_s726_befund_2_k6_epic_negativ_bericht_nicht_bestanden_zum_neuen_plan_hash(self):
        """k1 (a), Negativtest, Nachbesserung Befund 1 und 2: „Ohne bestandene Prüfung zu diesem Plan-Hash“ heißt auch: Ein Bericht liegt vor, genau zum
        Plan-Hash nach der Änderung und zum Eingabepaket des Antrags, aber sein Urteil ist `nicht_bestanden`. Die Erteilung durch den Architekten verweigert
        `pruefung_nicht_bestanden` mit diesem Bericht (planpruefung.k6_erteilung_pruefen), die alte Fassung gilt über die Epic-Kette weiter, keine
        Fortschreibung, der Plan-Hash bleibt der vorher, die Träger bis zum Epic bleiben stehen."""
        self.kette_steht()
        kennung, freigabe_id = self.bereit_zur_erteilung()
        vorher = self.plan_hash()
        stand = self.stand(kennung)
        bericht = self.ok(self.bericht_nicht_bestanden(kennung))
        self.assertEqual((bericht["urteil"], bericht["plan_hash"]), ("nicht_bestanden", stand["nachher"]), "Bericht genau zum Plan-Hash nach der Änderung")
        self.assertNotEqual(stand["nachher"], vorher)
        antwort = self.nicht_erteilt(freigabe_id, "pruefung_nicht_bestanden")
        self.assertEqual(antwort["daten"]["pruefung"], bericht["id"], "verweigert wird an genau diesem Bericht, nicht an einem fehlenden oder fremden")
        self.assertEqual(self.fassung(self.alt), (1, ALT), "die alte Fassung gilt weiter")
        self.assertEqual(self.plan_hash(), vorher)
        self.assertEqual(self.fortschreibungen(), [])
        self.assertEqual(self.traeger(self.alt, "s1"), [(f"{self.feature}:{self.f1}", 1)])
        self.assertIn(f"{self.epic}:e1", [t for t, _ in self.traeger(self.feature, self.f1)])


class ZwischenAufbau(Fassung, zw.Aufbau):
    """Zwei Änderungen an demselben Story-Kriterium nacheinander, beide als Zwischenfreigabe beim Architekten (S-692)."""

    def erste_aenderung(self):
        """Die erste Änderung ist mit bestandener Prüfung erteilt. Liefert den ersten Bericht."""
        kennung, freigabe_id = self.bereit()
        bericht = self.ok(self.bericht(kennung))
        self.ok(self.architekt_erteilt(freigabe_id))
        self.assertEqual(self.fassung(self.alt), (2, k6.SCHAERFEN))
        self.assertEqual(bericht["plan_hash"], self.plan_hash())
        return bericht

    def zweite_aenderung(self):
        kennung = self.beantragt(messbar=ZWEITE)["id"]
        freigabe_id = self.ok(self.zustimmen(kennung))["freigabe"]
        self.assertEqual(self.wartet(freigabe_id), ["architekt"])
        return kennung, freigabe_id

    def weiter_offen(self, freigabe_id, code):
        """Wie `nicht_erteilt` aus S-691, nach einer schon erteilten ersten Änderung: keine neue Fassung, keine weitere Fortschreibung, die Freigabe offen."""
        vorher, fortschreibungen = self.fassung(self.alt), self.fortschreibungen()
        self.nein(self.architekt_erteilt(freigabe_id), code)
        self.assertEqual(self.fassung(self.alt), vorher)
        self.assertEqual(self.fortschreibungen(), fortschreibungen)
        self.assertEqual(self.freigabe_status(freigabe_id), "offen")


class S726K6Zwischen(ZwischenAufbau):
    def test_s726_k6_zwischen_erst_mit_pruefung_zum_neuen_plan_hash(self):
        """k1 (b): Eine Änderung zwischen zwei Prüfungen wird erst wirksam, wenn eine blinde Prüfung zum Plan-Hash nach dieser Änderung bestanden ist. Der
        erste Bericht deckt den Plan-Hash davor, nicht den danach."""
        erster = self.erste_aenderung()
        kennung, freigabe_id = self.zweite_aenderung()
        stand = self.stand(kennung)
        self.assertEqual(stand["vorher"], erster["plan_hash"])
        self.assertNotEqual(stand["nachher"], erster["plan_hash"])
        self.assertEqual(self.fassung(self.alt), (2, k6.SCHAERFEN), "vor der zweiten Prüfung gilt die Fassung der ersten Änderung")
        zweiter = self.ok(self.bericht(kennung))
        self.assertNotEqual(zweiter["id"], erster["id"])
        self.assertEqual((zweiter["urteil"], zweiter["plan_hash"]), ("bestanden", stand["nachher"]))
        self.ok(self.architekt_erteilt(freigabe_id))
        self.assertEqual(self.fassung(self.alt), (3, ZWEITE))
        self.assertEqual(self.plan_hash(), stand["nachher"])
        self.assertEqual(self.beim_gruender(), [])
        self.assertEqual([(z["antrag"], z["pruefung"]) for z in self.fortschreibungen()][-1], (kennung, zweiter["id"]))
        self.assertEqual(len(self.fortschreibungen()), 2)

    def test_s726_k6_zwischen_negativ_frueherer_pruefbericht_verweigert(self):
        """k1 (b), Negativtest: Die Erteilung mit dem früheren Prüfbericht wird verweigert und die alte Fassung gilt weiter. Zwei Teilfälle:
        - Echter Weg: Der erste Bericht selbst bleibt an den ersten Antrag gebunden; am zweiten Antrag liegt kein eigener Bericht vor (`pruefung_fehlt`).
          Dass dabei der erste Bericht selbst geprüft und am Plan-Hash verworfen wird, belegt `S726Befund.test_s726_befund_1_echter_frueherer_bericht`.
        - Nachgebaut: Eine per SQL angelegte, inhaltsgleiche Kopie PP-901 des ersten Berichts (gleicher Plan-Hash, gleiche Eingabe, Urteil bestanden) einer
          per SQL eingefügten zweiten Identität `a1-autor-2`, an den zweiten Antrag gebunden (`pruefung_anderer_plan`). Belegt ist damit, dass die
          Plattform den Plan-Hash gegen den Stand nach der zweiten Änderung prüft; die Herkunft des Berichts prüft sie nicht (S-691, Befund 3)."""
        erster = self.erste_aenderung()
        kennung, freigabe_id = self.zweite_aenderung()
        self.weiter_offen(freigabe_id, "pruefung_fehlt")
        # Ein Bericht gehört zu genau einem Antrag (`planpruefung_antraege.pruefung` ist Primärschlüssel), und je Planung, Plan-Hash, Eingabepaket und Prüfer
        # gibt es nur einen: Den ersten Bericht selbst kann man nicht an den zweiten Antrag binden. Nachgebaut wird deshalb eine Kopie über eine zweite gültige
        # Identität, wie test_s692_zwischenfreigabe.S692Negativ (PP-900).
        self.sql("INSERT INTO planpruefer_identitaeten (agent, erteilt) VALUES ('a1-autor-2', ?)", kern.jetzt_iso())
        self.sql("INSERT INTO planpruefungen (id, planung, plan_hash, eingabe_sha256, bericht, bericht_sha256, urteil, wer, ts) SELECT 'PP-901', planung, "
                 "plan_hash, eingabe_sha256, bericht, bericht_sha256, urteil, 'a1-autor-2', ts FROM planpruefungen WHERE id = ?", erster["id"])
        self.sql("INSERT INTO planpruefung_antraege (pruefung, antrag) VALUES ('PP-901', ?)", kennung)
        self.weiter_offen(freigabe_id, "pruefung_anderer_plan")
        self.assertEqual(self.fassung(self.alt), (2, k6.SCHAERFEN), "die alte Fassung gilt weiter")
        self.assertEqual(self.plan_hash(), erster["plan_hash"])
        self.assertEqual(len(self.fortschreibungen()), 1)
        self.assertEqual(self.freigabe_status(freigabe_id), "offen")


class S726Befund(ZwischenAufbau):
    """Nachbesserung S-726, Befund 1: Der Negativtest k6-Zwischen legte am zweiten Antrag nur eine per SQL angelegte Kopie des ersten Berichts vor."""

    def test_s726_befund_1_echter_frueherer_bericht(self):
        """k1 (b) mit dem ersten Bericht selbst, ohne SQL-Nachbau: Er ist ein gültiger, bestandener Bericht der Planung zum Plan-Hash vor der zweiten Änderung
        und an den ersten Antrag gebunden. Die Plattform zieht ihn für den zweiten Antrag heran (Suche je Planung und Plan-Hash, S-691 Befund 3) und verwirft
        ihn am Plan-Hash: Zum Plan-Hash nach der zweiten Änderung gibt es keinen Bericht, die Erteilung verweigert `pruefung_fehlt` für den zweiten Antrag,
        die Fassung der ersten Änderung gilt weiter. An den zweiten Antrag binden lässt er sich nicht (ein Bericht, ein Antrag)."""
        import sqlite3
        import planpruefung
        erster = self.erste_aenderung()
        with kern.lesen() as db:
            antrag_1 = db.execute("SELECT antrag FROM planpruefung_antraege WHERE pruefung = ?", (erster["id"],)).fetchone()["antrag"]
        kennung, freigabe_id = self.zweite_aenderung()
        self.assertNotEqual(antrag_1, kennung)
        stand = self.stand(kennung)
        with kern.lesen() as db:
            vorher = planpruefung._pruefung_k6_zum_plan(db, self.p, stand["vorher"])
            self.assertEqual((vorher["id"], vorher["urteil"]), (erster["id"], "bestanden"), "der erste Bericht selbst ist der Bericht zum Stand davor")
            self.assertIsNone(planpruefung._pruefung_k6_zum_plan(db, self.p, stand["nachher"]), "zum Stand nach der zweiten Änderung gibt es keinen")
            self.assertIsNone(planpruefung._pruefung_des_antrags(db, kennung, stand["vorher"]), "der erste Bericht gehört nicht zum zweiten Antrag")
        self.assertEqual(erster["plan_hash"], stand["vorher"])
        with self.assertRaises(sqlite3.IntegrityError):
            with kern.transaktion() as db:
                db.execute("INSERT INTO planpruefung_antraege (pruefung, antrag) VALUES (?, ?)", (erster["id"], kennung))
        self.weiter_offen(freigabe_id, "pruefung_fehlt")
        self.assertEqual(self.nein(self.architekt_erteilt(freigabe_id), "pruefung_fehlt")["daten"]["antrag"], kennung)
        self.assertEqual(self.fassung(self.alt), (2, k6.SCHAERFEN), "die alte Fassung gilt weiter")
        self.assertEqual(self.plan_hash(), erster["plan_hash"])
        self.assertEqual([z["pruefung"] for z in self.fortschreibungen()], [erster["id"]])

    def test_s726_befund_1_beschreibung_nennt_den_nachbau(self):
        """Die Beschreibung des Negativtests k6-Zwischen sagt, was er vorlegt: den ersten Bericht nur im Teilfall `pruefung_fehlt`, für
        `pruefung_anderer_plan` eine per SQL angelegte Kopie einer per SQL eingefügten Identität. Sie behauptet nicht, der erste Bericht liege am zweiten
        Antrag, und nicht, je Antrag gebe es nur einen Bericht (Primärschlüssel ist der Bericht)."""
        import inspect
        quelle = inspect.getsource(S726K6Zwischen.test_s726_k6_zwischen_negativ_frueherer_pruefbericht_verweigert)
        text = " ".join(quelle.split())
        self.assertNotIn("mit dem ersten Bericht am zweiten Antrag", text)
        self.assertNotIn("Je Antrag gibt es nur einen Bericht", text)
        for teil in ("Kopie PP-901", "per SQL", "a1-autor-2", "Primärschlüssel", "test_s726_befund_1_echter_frueherer_bericht"):
            self.assertIn(teil, text)


if __name__ == "__main__":
    unittest.main()
