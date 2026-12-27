"""0.13.0, Block 3 (Lücken d und h), Präzisierung nach der blinden Prüfung.

(d) Ein gesperrtes Kriterium ändert sich nur über einen Antrag des T-PO (`kriterium_antraege`, `kriterium_aendern_beantragen`). Die Plattform ordnet
mechanisch ein: schaerfen (die neue Fassung enthält die alte wörtlich, keine benannte Prüfung fällt weg, die Prüfart wird nicht schwächer, misst und ort
bleiben oder kommen neu dazu) mit Zustimmung von E-PO und Prüfzelle (`kriterium_zustimmen`), alles andere ersetzen: Zustimmung des E-PO, dann Freigabe
Art kriterium bei Gruender. Erst dann fügt die Plattform die neue Version ein; Prüflauf und Fachreview sind danach neu fällig. Eine Prüfzelle, die zustimmt,
prüft die Story nicht außen (`vier_augen_kriterium`).
(h) Kriterien tragen `misst` und `ort` in fester Zuordnung (`ort_unpassend`); misst der T-PO (ort abnahmenotiz), verlangt `abnehmen` eine Notiz und legt sie
in `pruefungen` ab (stufe abnahme). Wiederholung des Vorfalls vom 13.11.: S-110 verlangte eine Messung des T-PO „im Bericht“."""
import json
import sqlite3

from hilfe import FirmaTest, _agent, kleines_modell, schreibe_json

import backlog
import fachreview
import freigabe
import kern
import prueflauf
import takt


class KriteriumTest(FirmaTest):
    def antrag(self, story, schluessel="s1", messbar="Test grün, auch unter Last", pruefart="urteil", grund="Die Messung fehlte", **rest):
        with self.als("a1-po"):
            return backlog.kriterium_aendern_beantragen(story, schluessel, messbar, pruefart, grund, **rest)

    def zustimmen(self, agent, antrag):
        with self.als(agent):
            return backlog.kriterium_zustimmen(antrag)

    def zurueckziehen(self, antrag):
        with self.als("a1-po"):
            return self.ok(backlog.kriterium_ablehnen(antrag, "zurückgezogen"))

    def kriterium(self, story, schluessel="s1"):
        with kern.lesen() as db:
            return next(k for k in backlog._kriterien_aktuell(db, story) if k["schluessel"] == schluessel)

    def zeile(self, antrag):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM kriterium_antraege WHERE id = ?", (antrag,)).fetchone())

    def nachrichten(self, vorgang):
        with kern.lesen() as db:
            return sorted(z["an"] for z in db.execute("SELECT an FROM nachrichten WHERE vorgang = ?", (vorgang,)))

    def gesperrte_story(self, kriterien):
        """Story mit diesen Kriterien [(schluessel, messbar, pruefart, pruefung, misst, ort)], bereit in einer freigegebenen Planung: Kriterien gesperrt."""
        story = self.story_entwurf()
        with self.als("a1-po"):
            for schluessel, messbar, pruefart, pruefung, misst, ort in kriterien:
                self.ok(backlog.kriterium_setzen(story, schluessel, messbar, pruefart, pruefung, misst, ort))
            self.ok(backlog.bereit_setzen(story))
        planung_id = self.planung_von(story)["id"]
        self.teams_fertig(planung_id)
        self.planung_freigeben(planung_id)
        return story

    def bis_aussen(self, story, pruefer="qs-pruefer-1"):
        self.story_berichtet(story=story)
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als(pruefer):
            self.ok(backlog.aussen_pruefung(story))


class Antrag(KriteriumTest):
    def test_kriterium_nach_sperre_nur_ueber_antrag(self):
        story = self.story_bereit(freigeben=False)
        self.nein(self.antrag(story), "kriterien_offen")  # Phase C: noch offen, dort gilt kriterium_setzen
        planung_id = self.planung_von(story)["id"]
        self.teams_fertig(planung_id)
        self.planung_freigeben(planung_id)
        with self.als("a1-po"):
            antwort = backlog.kriterium_setzen(story, "s1", "Test grün, auch unter Last", "urteil")
        self.nein(antwort, "kriterien_gesperrt")
        self.assertEqual(antwort["daten"]["ersatz"], "kriterium_aendern_beantragen")
        for agent in ("a1-autor-1", "a1-teamcoach", "einheit-a-po", "qs-pruefer-1"):
            with self.als(agent):
                self.nein(backlog.kriterium_aendern_beantragen(story, "s1", "x", "urteil", "g"), "nur_t_po")
        with self.als("a1-po"):
            feature = self.ok(backlog.lesen(story))["parent"]
            self.nein(backlog.kriterium_aendern_beantragen(feature, "f1", "x", "urteil", "g"), "nur_story")
        self.nein(self.antrag(story, grund=" "), "pflichtfeld_leer:grund")
        self.nein(self.antrag(story, schluessel="s9"), "kriterium_unbekannt")
        self.nein(self.antrag(story, messbar="Test grün"), "kriterium_unveraendert")
        daten = self.ok(self.antrag(story))
        self.assertEqual((daten["art"], daten["status"], daten["gruende"]), ("schaerfen", "offen", []))
        self.assertEqual(self.kriterium(story)["version"], 1, "Erst nach den Zustimmungen gibt es eine neue Version")
        self.assertEqual(self.nachrichten(daten["id"]), ["einheit-a-po", "qs-pruefer-1"])
        self.nein(self.antrag(story, messbar="Test grün, auch nachts"), "antrag_offen")
        kette = [e for e in self.kette() if e["art"] == "backlog.kriterium_aendern_beantragen" and e["ergebnis"] == "DECIDED"][-1]["daten"]
        self.assertEqual((kette["id"], kette["eintrag"], kette["schluessel"], kette["version_alt"], kette["art"]), (daten["id"], story, "s1", 1, "schaerfen"))
        self.assertNotIn("unter Last", json.dumps(kette, ensure_ascii=False), "Texte nur in der Tabelle, die Kette trägt sha256")
        self.assertEqual(self.ok(backlog.lesen_voll(story))["kriterium_antraege"][0]["id"], daten["id"])
        # Am Ende gibt es keinen Antrag mehr
        self.zurueckziehen(daten["id"])
        self.story_durch(story)
        self.nein(self.antrag(story), "status_falsch")

    def test_schaerfen_mechanisch_mit_beiden_zustimmungen(self):
        story = self.story_bereit()
        antrag = self.ok(self.antrag(story))["id"]
        for agent in ("a1-autor-1", "einheit-q-po", "a1-po"):
            self.nein(self.zustimmen(agent, antrag), "nur_e_po_oder_pruefzelle")
        daten = self.ok(self.zustimmen("einheit-a-po", antrag))
        self.assertEqual((daten["status"], daten["wartet_auf"]), ("offen", ["pruefzelle"]))
        self.nein(self.zustimmen("einheit-a-po", antrag), "bereits_zugestimmt")
        self.assertEqual(self.kriterium(story)["version"], 1)
        daten = self.ok(self.zustimmen("qs-pruefer-1", antrag))
        self.assertEqual((daten["status"], daten["version"]), ("angenommen", 2))
        k = self.kriterium(story)
        self.assertEqual((k["version"], k["messbar"], k["pruefart"], k["gesetzt_von"]), (2, "Test grün, auch unter Last", "urteil", "a1-po"))
        z = self.zeile(antrag)
        self.assertEqual((z["status"], z["version_neu"], z["e_po"], z["pruefzelle"], z["freigabe"]), ("angenommen", 2, "einheit-a-po", "qs-pruefer-1", ""))
        self.assertIn("a1-po", self.nachrichten(antrag), "Der T-PO erfährt die neue Version")
        self.nein(self.zustimmen("qs-pruefer-1", antrag), "antrag_entschieden")
        # Andere Reihenfolge; die Prüfart wird stärker (urteil → test mit benannter Prüfung) und misst/ort kommen neu dazu: auch das ist schärfen.
        daten = self.ok(self.antrag(story, messbar="Test grün, auch unter Last; unittest grün", pruefart="test", pruefung="unittest", misst="Plattform",
                                    ort="prueflauf"))
        self.assertEqual(daten["art"], "schaerfen")
        self.assertEqual(self.ok(self.zustimmen("qs-pruefer-1", daten["id"]))["wartet_auf"], ["e_po"])
        self.assertEqual(self.ok(self.zustimmen("einheit-a-po", daten["id"]))["version"], 3)
        k = self.kriterium(story)
        self.assertEqual((k["pruefart"], k["pruefung"], k["misst"], k["ort"]), ("test", "unittest", "Plattform", "prueflauf"))
        self.assertEqual(self.letzter("backlog.kriterium_zustimmen")["daten"], {"id": daten["id"], "rolle": "e_po", "status": "angenommen", "version": 3})

    def test_schaerfen_ohne_alten_text_wird_ersetzen(self):
        story = self.story_bereit()
        daten = self.ok(self.antrag(story, messbar="Ladezeit unter 2 s"))
        self.assertEqual((daten["art"], daten["gruende"]), ("ersetzen", ["alter_text_fehlt"]))
        self.assertEqual(self.nachrichten(daten["id"]), ["einheit-a-po"], "Bei ersetzen fragt die Plattform keine Prüfzelle")
        self.nein(self.zustimmen("qs-pruefer-1", daten["id"]), "pruefzelle_nur_bei_schaerfen")
        self.zurueckziehen(daten["id"])
        self.assertEqual(self.zeile(daten["id"])["status"], "abgelehnt")
        # Wörtlich heißt wörtlich: Ein anderer Anfangsbuchstabe ist nicht mehr der alte Text.
        self.assertEqual(self.ok(self.antrag(story, messbar="test grün, auch unter Last"))["art"], "ersetzen")

    def test_ersetzen_braucht_freigabe_gruender(self):
        story = self.story_bereit()
        antrag = self.ok(self.antrag(story, messbar="Ladezeit unter 2 s", pruefart="zahl", grund="Urteil war nicht messbar"))["id"]
        daten = self.ok(self.zustimmen("einheit-a-po", antrag))
        kennung = daten["freigabe"]
        self.assertEqual(daten["status"], "offen")
        self.assertEqual(self.kriterium(story)["version"], 1, "Die Zustimmung des E-PO allein fügt nichts ein")
        zeile = next(z for z in self.ok(freigabe.liste_mensch())["freigaben"] if z["id"] == kennung)
        self.assertEqual((zeile["art"], zeile["von"]), ("kriterium", "a1-po"))
        gegenstand = zeile["gegenstand"]
        self.assertEqual((gegenstand["antrag"], gegenstand["eintrag"], gegenstand["schluessel"], gegenstand["grund"]), (antrag, story, "s1", "Urteil war nicht messbar"))
        self.assertEqual((gegenstand["alt"]["version"], gegenstand["alt"]["messbar"], gegenstand["alt"]["pruefart"]), (1, "Test grün", "urteil"))
        self.assertEqual((gegenstand["neu"]["messbar"], gegenstand["neu"]["pruefart"]), ("Ladezeit unter 2 s", "zahl"))
        self.nein(self.zustimmen("einheit-a-po", antrag), "liegt_bei_gruender")
        with self.als("a1-po"):
            self.nein(backlog.kriterium_ablehnen(antrag, "doch nicht"), "liegt_bei_gruender")
        with self.als("stabs-agent"):  # Den Antrag legt nur die Plattform an, nie ein Agent selbst
            self.nein(freigabe.freigabe_anfragen("kriterium", "w", "w", "r", "r", "n", {"antrag": antrag}), "anfrage_nicht_erlaubt")
        with self.als(None):
            self.nein(freigabe.erteilen(kennung, "sparring"), "nur_gruender")
            self.ok(freigabe.erteilen(kennung, "gruender"))
        k = self.kriterium(story)
        self.assertEqual((k["version"], k["messbar"], k["pruefart"]), (2, "Ladezeit unter 2 s", "zahl"))
        self.assertEqual((self.zeile(antrag)["status"], self.zeile(antrag)["version_neu"]), ("angenommen", 2))
        # Gruender lehnt ab: Der Antrag ist abgelehnt, keine neue Version.
        zweiter = self.ok(self.antrag(story, messbar="Ladezeit unter 1 s", pruefart="zahl", grund="strenger"))["id"]
        kennung = self.ok(self.zustimmen("einheit-a-po", zweiter))["freigabe"]
        with self.als(None):
            self.ok(freigabe.ablehnen(kennung, "gruender", "2 s reichen"))
        self.assertEqual((self.zeile(zweiter)["status"], self.zeile(zweiter)["ablehnung"]), ("abgelehnt", "2 s reichen"))
        self.assertEqual(self.kriterium(story)["version"], 2)
        # Ablehnen ohne Gruender: E-PO (oder Prüfzelle) vor der Freigabe, der T-PO zieht zurück; andere nicht.
        dritter = self.ok(self.antrag(story, messbar="Ladezeit unter 3 s", pruefart="zahl", grund="lockerer"))["id"]
        with self.als("a1-autor-1"):
            self.nein(backlog.kriterium_ablehnen(dritter, "nein"), "nur_beteiligte")
        with self.als("einheit-a-po"):
            self.ok(backlog.kriterium_ablehnen(dritter, "lockerer geht nicht"))
        self.assertEqual(self.zeile(dritter)["status"], "abgelehnt")
        self.assertIn("a1-po", self.nachrichten(dritter))

    def test_prueffart_schwaecher_ist_ersetzen(self):
        """Ordnung der Prüfarten von schwach nach stark: urteil < fachreview < zahl < test = linter = schema (`backlog.PRUEFART_RANG`)."""
        self.assertEqual(backlog.PRUEFART_RANG, {"urteil": 0, "fachreview": 1, "zahl": 2, "test": 3, "linter": 3, "schema": 3})
        self.assertEqual(set(backlog.PRUEFART_RANG), set(backlog.PRUEFARTEN))
        story = self.gesperrte_story([("s1", "Ladezeit < 2 s", "zahl", "", "", ""), ("s2", "Tests grün", "test", "unittest", "", ""),
                                      ("s3", "Text verständlich", "urteil", "", "T-UT", "bericht")])
        for schluessel, messbar, pruefart, pruefung, art, gruende in (
                ("s1", "Ladezeit < 2 s, auch mobil", "urteil", "", "ersetzen", ["pruefart_schwaecher"]),
                ("s1", "Ladezeit < 2 s, gemessen mit unittest", "test", "unittest", "schaerfen", []),
                ("s2", "Tests grün, alle", "urteil", "", "ersetzen", ["pruefung_faellt_weg", "pruefart_schwaecher"]),
                ("s2", "Tests grün, alle", "linter", "ruff", "ersetzen", ["pruefung_faellt_weg"]),
                ("s2", "Tests grün, alle", "test", "unittest", "schaerfen", [])):
            with self.subTest(schluessel=schluessel, pruefart=pruefart):
                daten = self.ok(self.antrag(story, schluessel, messbar, pruefart, pruefung=pruefung))
                self.assertEqual((daten["art"], daten["gruende"]), (art, gruende))
                self.zurueckziehen(daten["id"])
        # Wer misst und wo, ist Teil der Prüfung: Ein anderer Messender ist ersetzen.
        daten = self.ok(self.antrag(story, "s3", "Text verständlich, auch ohne Vorwissen", "urteil", misst="T-AM", ort="team_notiz"))
        self.assertEqual((daten["art"], daten["gruende"]), ("ersetzen", ["misst_geaendert", "ort_geaendert"]))

    def test_neue_version_macht_prueflauf_neu_faellig(self):
        from test_fachreview import modell
        modell()  # Regel security für den Prüfauftrag
        story = self.story_bereit(pruefung="unittest")  # s1 test unittest
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(story, "s2", "Security-Experte prüft", "fachreview", "security"))
        with kern.transaktion() as db:
            db.execute("INSERT INTO prueflaeufe VALUES ('PL-L1', ?, 1, 's1', 1, 'unittest', '', '', 'gruen', '', '', 1, ?)", (story, kern.jetzt_iso()))
        with kern.lesen() as db:
            eintrag = backlog._eintrag(db, story)
            self.assertEqual(prueflauf.stand(db, eintrag, []), [{"kriterium": "s1", "produkt": "", "stand": "ok"}])
            self.assertEqual(fachreview.angefordert(db, story), {"security": "s2:1"})
        for schluessel, messbar, pruefart, pruefung in (("s1", "Test grün, auch unter Last", "test", "unittest"),
                                                        ("s2", "Security-Experte prüft, mit Beleg je Fund", "fachreview", "security")):
            antrag = self.ok(self.antrag(story, schluessel, messbar, pruefart, pruefung=pruefung))
            self.assertEqual(antrag["art"], "schaerfen")
            self.ok(self.zustimmen("einheit-a-po", antrag["id"]))
            self.assertEqual(self.ok(self.zustimmen("qs-pruefer-1", antrag["id"]))["version"], 2)
        with kern.lesen() as db:
            eintrag = backlog._eintrag(db, story)
            self.assertEqual(prueflauf.stand(db, eintrag, []), [{"kriterium": "s1", "produkt": "", "stand": "fehlt"}], "Grün galt für Version 1")
            with self.assertRaises(kern.Verweigert) as fehler:
                prueflauf.tor(db, eintrag, [])
            self.assertEqual(fehler.exception.grund, "prueflauf_fehlt")
            self.assertEqual(fachreview.angefordert(db, story), {"security": "s2:2"}, "Ein Review zur alten Fassung zählt nicht mehr")

    def test_pruefzelle_stimmt_zu_und_prueft_nicht_aussen(self):
        story = self.story_bereit()
        antrag = self.ok(self.antrag(story))["id"]
        self.ok(self.zustimmen("qs-pruefer-1", antrag))
        self.ok(self.zustimmen("einheit-a-po", antrag))
        self.story_berichtet(story=story)
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            antwort = backlog.aussen_pruefung(story)
        self.nein(antwort, "vier_augen_kriterium")
        self.assertEqual(antwort["daten"]["antraege"], [antrag])
        _, uebersprungen = takt.faellige_arbeit(kern.modell())
        self.assertIn({"gegenstand": story, "grund": "keine_pruefzelle"}, uebersprungen, "Der Takt weckt sie dafür nicht")
        # Mit einer zweiten Prüfzelle prüft die andere.
        m = kleines_modell()
        m["agents"].append(_agent("qs-pruefer-2", "pruefer", "K5", unit="pruefzelle"))
        schreibe_json(kern.modell_pfad(), m)
        arbeit, _ = takt.faellige_arbeit(kern.modell())
        self.assertIn(("aussen_pruefung", "qs-pruefer-2"), [(a["art"], a["agent"]) for a in arbeit if a["gegenstand"] == story])
        with self.als("qs-pruefer-2"):
            self.ok(backlog.aussen_pruefung(story))

    def test_einfuegen_prueft_status_und_version_erneut(self):
        """Zwischen Antrag und letzter Zustimmung kann die Story in die Prüfung gehen oder das Kriterium neu gesetzt sein. Dann fügt die Plattform nichts ein,
        und die Zustimmung, die einfügen würde, zählt nicht (sie rollt mit zurück). Erteilt Gruender nach einer Ablehnung des Sparrings, gilt der Antrag (N14)."""
        def in_die_pruefung(story):
            self.story_berichtet(story=story)
            with self.als("a1-teamcoach"):
                self.ok(backlog.team_pruefung(story))
        # Schärfen: Die Prüfzelle stimmt zu, als die Story schon geprüft ist.
        story = self.story_bereit()
        antrag = self.ok(self.antrag(story))["id"]
        self.ok(self.zustimmen("einheit-a-po", antrag))
        in_die_pruefung(story)
        self.nein(self.zustimmen("qs-pruefer-1", antrag), "status_falsch")
        self.assertEqual((self.kriterium(story)["version"], self.zeile(antrag)["pruefzelle"], self.zeile(antrag)["status"]), (1, "", "offen"))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))  # Die gescheiterte Zustimmung sperrt die Außenprüfung nicht
        # Ersetzen: Gruender erteilt, als die Story schon geprüft ist; die Freigabe bleibt offen.
        story = self.story_bereit()
        antrag = self.ok(self.antrag(story, messbar="Ladezeit unter 2 s", pruefart="zahl"))["id"]
        kennung = self.ok(self.zustimmen("einheit-a-po", antrag))["freigabe"]
        in_die_pruefung(story)
        with self.als(None):
            self.nein(freigabe.erteilen(kennung, "gruender"), "status_falsch")
        self.assertEqual((self.kriterium(story)["version"], self.zeile(antrag)["status"]), (1, "offen"))
        self.assertEqual(next(z for z in self.ok(freigabe.liste_mensch())["freigaben"] if z["id"] == kennung)["status"], "offen")
        # Version geändert (etwa nach einem Impuls in Phase C, hier direkt): kriterium_geaendert, der Antrag bleibt offen.
        story = self.story_bereit()
        antrag = self.ok(self.antrag(story))["id"]
        self.ok(self.zustimmen("einheit-a-po", antrag))
        with kern.transaktion() as db:
            db.execute("INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, gesetzt_von, ts) VALUES (?, 's1', 2, 'Test grün, neu', 'urteil', 'a1-po', ?)",
                       (story, kern.jetzt_iso()))
        antwort = self.zustimmen("qs-pruefer-1", antrag)
        self.nein(antwort, "kriterium_geaendert")
        self.assertEqual((antwort["daten"]["version"], antwort["daten"]["version_alt"]), (2, 1))
        self.assertEqual((self.kriterium(story)["version"], self.zeile(antrag)["status"]), (2, "offen"))
        # Das Sparring lehnt ab, Gruender erteilt danach: Der Antrag gilt.
        self.zurueckziehen(antrag)
        antrag = self.ok(self.antrag(story, messbar="Ladezeit unter 2 s", pruefart="zahl"))["id"]
        kennung = self.ok(self.zustimmen("einheit-a-po", antrag))["freigabe"]
        with self.als(None):
            self.ok(freigabe.ablehnen(kennung, "sparring", "zu früh"))
            self.assertEqual(self.zeile(antrag)["status"], "abgelehnt")
            self.ok(freigabe.erteilen(kennung, "gruender"))
        z = self.zeile(antrag)
        self.assertEqual((z["status"], z["version_neu"], z["ablehnung"], self.kriterium(story)["messbar"]), ("angenommen", 3, "", "Ladezeit unter 2 s"))


class Messort(KriteriumTest):
    def test_ort_unpassend_t_po_im_bericht(self):
        story = self.story_entwurf()
        with self.als("a1-po"):
            antwort = backlog.kriterium_setzen(story, "s1", "Ladezeit < 2 s", "zahl", misst="T-PO", ort="bericht")
            self.nein(antwort, "ort_unpassend")
            self.assertEqual((antwort["daten"]["misst"], antwort["daten"]["ort"], antwort["daten"]["erlaubt"]), ("T-PO", "bericht", ["abnahmenotiz"]))
            self.nein(backlog.kriterium_setzen(story, "s1", "Ladezeit < 2 s", "zahl", misst="T-UT", ort="abnahmenotiz"), "ort_unpassend")
            self.nein(backlog.kriterium_setzen(story, "s1", "Ladezeit < 2 s", "zahl", misst="Kunde"), "misst_unbekannt")
            self.nein(backlog.kriterium_setzen(story, "s1", "Ladezeit < 2 s", "zahl", ort="bericht"), "misst_fehlt")
            self.nein(backlog.kriterium_setzen(story, "s1", "Ladezeit < 2 s", "zahl", misst="T-UT", ort="keller"), "ort_unbekannt")
            self.nein(backlog.kriterium_setzen(story, "s1", "Ladezeit < 2 s", "urteil", misst="Plattform"), "ort_unpassend")  # die Plattform misst nur mechanisch
            self.nein(backlog.kriterium_setzen(story, "s1", "Tests grün", "test", "unittest", misst="T-UT"), "ort_unpassend")
            self.assertEqual(self.ok(backlog.kriterium_setzen(story, "s1", "Ladezeit < 2 s", "zahl", misst="T-PO"))["version"], 1)
            self.ok(backlog.kriterium_setzen(story, "s2", "Lastprobe läuft", "zahl", misst="Gruender", ort="aussenschritt"))
        self.assertEqual((self.kriterium(story)["misst"], self.kriterium(story)["ort"]), ("T-PO", "abnahmenotiz"), "ohne ort der feste Ort der Rolle")
        self.assertEqual((self.kriterium(story, "s2")["misst"], self.kriterium(story, "s2")["ort"]), ("Gruender", "aussenschritt"))
        self.assertEqual(backlog.MESSORTE, {"T-UT": "bericht", "T-AM": "team_notiz", "Prüfzelle": "aussen_notiz", "T-PO": "abnahmenotiz",
                                            "Plattform": "prueflauf", "Gruender": "aussenschritt", "Architekt": "aussenschritt"})
        # Im Antrag ebenso
        gesperrt = self.story_bereit()
        self.nein(self.antrag(gesperrt, messbar="Test grün, gemessen vom T-PO", misst="T-PO", ort="bericht"), "ort_unpassend")
        self.nein(self.antrag(gesperrt, messbar="Test grün, unittest", pruefart="test", pruefung="unittest", misst="T-UT", ort="bericht"), "ort_unpassend")

    def test_wiederholung_s110_messung_des_t_po_im_bericht(self):
        """Vorfall 13.11.: Das Kriterium von S-110 verlangte, dass der T-PO misst und das Ergebnis „im Bericht“ steht. Den Bericht schreibt der T-UT; der T-PO
        hatte keinen Ort für seine Messung. Jetzt verweigert schon das Setzen; die passende Form ist misst T-PO, ort abnahmenotiz."""
        text = "Der T-PO misst die Antwortzeit der Startseite und trägt den Wert im Bericht ein"
        story = self.story_entwurf()
        with self.als("a1-po"):
            antwort = backlog.kriterium_setzen(story, "s1", text, "zahl", misst="T-PO", ort="bericht")
            self.nein(antwort, "ort_unpassend")
            self.assertEqual(antwort["daten"]["erlaubt"], ["abnahmenotiz"])
            self.ok(backlog.kriterium_setzen(story, "s1", text.replace("im Bericht", "in der Abnahmenotiz"), "zahl", misst="T-PO", ort="abnahmenotiz"))
        gesperrt = self.story_bereit()  # ebenso als Antrag auf ein gesperrtes Kriterium
        self.nein(self.antrag(gesperrt, messbar=f"Test grün. {text}", pruefart="zahl", misst="T-PO", ort="bericht"), "ort_unpassend")

    def test_abnahme_ohne_notiz_bei_ort_abnahmenotiz_verweigert(self):
        story = self.gesperrte_story([("s1", "Antwortzeit < 2 s, gemessen vom T-PO", "zahl", "", "T-PO", "abnahmenotiz")])
        self.bis_aussen(story)
        with self.als("a1-po"):
            antwort = backlog.abnehmen(story, messungen=self.abnahme_messungen(story))
            self.nein(antwort, "abnahmenotiz_fehlt")
            self.assertEqual(antwort["daten"]["kriterien"], ["s1"])
            self.nein(backlog.abnehmen(story, "  ", messungen=self.abnahme_messungen(story)), "abnahmenotiz_fehlt")
            self.assertEqual(self.ok(backlog.lesen(story))["status"], "geprueft_aussen")
            self.ok(backlog.abnehmen(story, "Antwortzeit 1,4 s, gemessen am 14.11.", messungen=self.abnahme_messungen(story)))
            pruefungen = self.ok(backlog.lesen_voll(story))["pruefungen"]
        self.assertEqual([(p["stufe"], p["agent"], p["notiz"]) for p in pruefungen if p["stufe"] == "abnahme"],
                         [("abnahme", "a1-po", "Antwortzeit 1,4 s, gemessen am 14.11.")])

    def test_kriterium_ohne_ort_bleibt_gueltig(self):
        story = self.story_bereit()  # s1 ohne misst und ort, wie im Bestand
        self.assertEqual((self.kriterium(story)["misst"], self.kriterium(story)["ort"]), ("", ""))
        daten = self.ok(self.antrag(story, messbar="Test grün, gemessen vom T-PO", misst="T-PO"))  # Messort neu dazu: schärfen
        self.assertEqual(daten["art"], "schaerfen")
        self.zurueckziehen(daten["id"])
        self.bis_aussen(story)
        with self.als("a1-po"):
            self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))
            self.assertEqual([p for p in self.ok(backlog.lesen_voll(story))["pruefungen"] if p["stufe"] == "abnahme"], [])


class Migration(FirmaTest):
    def test_migration_kriterien_spalten(self):
        """Schema 12 ohne Block 3 (Lücken d, h): `kriterien` ohne misst und ort, ohne `kriterium_antraege`. Der Sprung von 11 ergänzt beides; der Bestand
        bekommt leere Spalten und bleibt gültig."""
        from test_kern import ohne_block1
        pfad = kern.db_pfad()
        if pfad.exists():
            pfad.unlink()
        alt = sqlite3.connect(pfad)
        alt.executescript(kern.SCHEMA)
        ohne_block1(alt)
        self.assertNotIn("misst", [z[1] for z in alt.execute("PRAGMA table_info(kriterien)")])
        self.assertNotIn("kriterium_antraege", {z[0] for z in alt.execute("SELECT name FROM sqlite_master WHERE type='table'")})
        alt.execute("INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, gesetzt_von, ts, pruefung) VALUES ('S-1', 's1', 1, 'm', 'zahl', 'a1-po', 't', '')")
        alt.execute("PRAGMA user_version=11")
        alt.commit()
        alt.close()
        with kern.lesen() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 16)  # 0.14.0, Teil K2: Schema 13; 0.15.0: Schema 14; 0.16.3, Teil 2: Schema 15; 0.16.6, OPL-51: Schema 16
            bestand = dict(db.execute("SELECT * FROM kriterien").fetchone())
            spalten = [z["name"] for z in db.execute("PRAGMA table_info(kriterium_antraege)")]
            indizes = {z["name"]: [s["name"] for s in db.execute(f"PRAGMA index_info({z['name']})")]
                       for z in db.execute("SELECT name FROM sqlite_master WHERE type='index' AND tbl_name = 'kriterium_antraege' AND name NOT LIKE 'sqlite_autoindex_%'")}
        self.assertEqual((bestand["messbar"], bestand["misst"], bestand["ort"]), ("m", "", ""))
        self.assertEqual(spalten, ["id", "eintrag", "schluessel", "version_alt", "messbar", "pruefart", "pruefung", "misst", "ort", "grund", "art", "von",
                                   "e_po", "e_po_ts", "pruefzelle", "pruefzelle_ts", "freigabe", "status", "version_neu", "ablehnung", "entschieden", "ts", "stufe", "messung", "ausnahme",
                                   "messzeitpunkt", "werte_von"])  # 0.15.0: stufe, messung; S-521: ausnahme; S-498: messzeitpunkt; S-632: werte_von
        self.assertEqual(indizes, {"kriterium_antraege_eintrag": ["eintrag", "schluessel", "status"]})
