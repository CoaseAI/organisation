"""Z-39 B-k2, Träger N-5: Änderungen im Status bereit. S-507: Antrag auf ein geändertes Kriterium an Ziel oder Feature, ohne dass die Planung zurückfällt.
S-508: `eintrag_aendern` an bereiten Features und Stories nach der Planfreigabe."""
from unittest import mock

from hilfe import FirmaTest
from test_b_k4_planlinter import SCHWERE, TorFall

import backlog
import cli
import freigabe
import kern
import planlinter
import planung
import takt


class StatusBereit(FirmaTest):
    def eintrag(self, kennung):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (kennung,)).fetchone())

    def aufbau(self):
        """Bereite Story in einer freigegebenen Planung, mit ihrem Feature und Ziel."""
        story = self.story_bereit()
        feature = self.eintrag(story)["parent"]
        return story, feature, self.eintrag(feature)["parent"]


class KriteriumOben(StatusBereit):
    NEU = {"feature": ("einheit-a-po", "f1", "Test grün, auch unter Last", "urteil"), "ziel": ("stabs-agent", "k1", "Umsatz > 0, je Monat", "zahl")}

    def antrag(self, kennung, wer=None, **anders):
        agent, schluessel, messbar, pruefart = self.NEU[self.eintrag(kennung)["ebene"]]
        werte = {"schluessel": schluessel, "messbar": messbar, "pruefart": pruefart, "grund": "Die Last fehlte", **anders}
        with self.als(wer or agent):
            return backlog.kriterium_aendern_beantragen(kennung, **werte)

    def erteilen(self, kennung):
        with self.als(None):
            return freigabe.erteilen(kennung, "gruender")

    def kriterium(self, kennung, schluessel):
        with kern.lesen() as db:
            return next(k for k in backlog._kriterien_aktuell(db, kennung) if k["schluessel"] == schluessel)

    def stand(self, *kennungen):
        """Was bei einem Rückfall der Planung kippte."""
        with kern.lesen() as db:
            return {"planung": [tuple(z) for z in db.execute("SELECT * FROM planungen ORDER BY id")],
                    "fertig": [tuple(z) for z in db.execute("SELECT * FROM planung_fertig ORDER BY planung, ebene, bezug")],
                    "impulse": db.execute("SELECT COUNT(*) FROM planung_impulse").fetchone()[0],
                    "traeger": [tuple(z) for z in db.execute("SELECT * FROM kriterium_traeger ORDER BY eintrag, schluessel, traeger")],
                    "status": [tuple(z) for z in db.execute("SELECT id, status, etappe, sprint FROM eintraege ORDER BY id")]}

    def test_ziel_und_feature_aendern_ohne_rueckfall(self):
        story, feature, ziel = self.aufbau()
        for kennung in (feature, ziel):
            with self.subTest(kennung=kennung):
                _, schluessel, messbar, _ = self.NEU[self.eintrag(kennung)["ebene"]]
                vorher = self.stand()
                daten = self.ok(self.antrag(kennung))
                self.assertEqual((daten["status"], daten["zustimmung"]), ("offen", ["gruender"]))
                self.assertEqual(self.kriterium(kennung, schluessel)["version"], 1, "vor Gruenders Entscheidung gilt die alte Fassung")
                self.ok(self.erteilen(daten["freigabe"]))
                self.assertEqual((self.kriterium(kennung, schluessel)["version"], self.kriterium(kennung, schluessel)["messbar"]), (2, messbar))
                self.assertEqual(self.stand(), vorher)
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(story))

    def test_ziel_in_phase_c_behaelt_die_fertig_marken(self):
        story = self.story_bereit(freigeben=False)
        ziel = self.eintrag(self.eintrag(story)["parent"])["parent"]
        vorher = self.stand()
        self.ok(self.erteilen(self.ok(self.antrag(ziel))["freigabe"]))
        self.assertEqual(self.stand(), vorher)
        self.assertTrue(vorher["fertig"])

    def test_feature_in_phase_c_setzt_der_e_po_selbst(self):
        feature = self.eintrag(self.story_bereit(freigeben=False))["parent"]
        self.nein(self.antrag(feature), "kriterien_offen")

    def test_ersetzen_behaelt_die_traeger(self):
        _, feature, _ = self.aufbau()
        vorher = self.stand()["traeger"]
        daten = self.ok(self.antrag(feature, messbar="Ladezeit gemessen"))
        self.assertEqual(daten["art"], "ersetzen")
        self.ok(self.erteilen(daten["freigabe"]))
        self.assertEqual(self.stand()["traeger"], vorher)

    def test_bezug_fremd_negativ(self):
        story, feature, ziel = self.aufbau()
        for kennung, wer in ((feature, "einheit-q-po"), (feature, "stabs-agent"), (ziel, "einheit-a-po"), (ziel, "einheit-q-po")):
            with self.subTest(kennung=kennung, wer=wer):
                self.nein(self.antrag(kennung, wer), "bezug_fremd")
        for wer in ("a1-po", "a1-autor-1", "a1-teamcoach", "qs-pruefer-1", "unternehmensarchitekt"):
            for kennung in (feature, ziel):
                self.nein(self.antrag(kennung, wer), "nur_story")
        with self.als("einheit-a-po"):
            self.nein(backlog.kriterium_aendern_beantragen(story, "s1", "x", "urteil", "g"), "nur_t_po")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM kriterium_antraege").fetchone()[0], 0)

    def test_epic_negativ(self):
        with self.als(None):
            epic = self.ok(backlog.epic_anlegen_mensch("gruender", self.ziel_bereit(), "Epic", "w", "z", "k", "q",
                                                       [{"schluessel": "e1", "messbar": "m", "pruefart": "urteil"}]))["id"]
        with self.als("stabs-agent"):
            self.nein(backlog.kriterium_aendern_beantragen(epic, "e1", "m, n", "urteil", "g"), "nur_story")

    def test_weigerungen(self):
        _, feature, ziel = self.aufbau()
        self.nein(self.antrag(feature, grund=" "), "pflichtfeld_leer:grund")
        self.nein(self.antrag(feature, schluessel="f9"), "kriterium_unbekannt")
        self.nein(self.antrag(feature, messbar="Test grün"), "kriterium_unveraendert")
        for kennung in (feature, ziel):
            self.nein(self.antrag(kennung, pruefart="test", pruefung="unittest"), "vererbte_pruefung_geaendert")
        self.ok(self.antrag(feature))
        self.nein(self.antrag(feature), "antrag_offen")

    def test_zitat_am_ziel_wie_bei_der_zielfreigabe(self):
        _, _, ziel = self.aufbau()
        with mock.patch.object(backlog.firmenwissen, "text_pruefen", side_effect=kern.Verweigert("quelle_nicht_gelesen")) as pruefen:
            self.nein(self.antrag(ziel, messbar="Umsatz > 0, siehe ziele:Z-9"), "quelle_nicht_gelesen")
            pruefen.assert_called_once()
            self.ok(self.antrag(ziel))

    def test_nur_gruender_im_eigenen_terminal(self):
        _, feature, ziel = self.aufbau()
        for kennung in (feature, ziel):
            daten = self.ok(self.antrag(kennung))
            with self.als(None):
                self.nein(freigabe.erteilen(daten["freigabe"], "sparring"), "nur_gruender")
                for weg in ("stab_sitzung", "chat", "dauerauftrag", "vollmacht"):
                    with self.subTest(kennung=kennung, weg=weg), mock.patch.object(kern, "entscheidungsweg", return_value=weg):
                        # OPL-214: Feature-Kriterium unter Vollmacht braucht die Zustimmung des E-PO
                        erwartet = "epo_zustimmung_fehlt" if (kennung == feature and weg == "vollmacht") else "nur_gruender_terminal"
                        self.nein(freigabe.erteilen(daten["freigabe"], "gruender"), erwartet)
            # OPL-214: Der E-PO der Einheit darf einem Feature-Kriterium zustimmen, nie einem Ziel-Kriterium
            fremde = ("einheit-q-po", "qs-pruefer-1") if kennung == feature else ("einheit-a-po", "einheit-q-po", "qs-pruefer-1")
            for wer in fremde:
                with self.als(wer):
                    antwort = backlog.kriterium_zustimmen(daten["id"])
                self.assertEqual(antwort["status"], "REFUSED", antwort)
        self.assertEqual((self.kriterium(feature, "f1")["version"], self.kriterium(ziel, "k1")["version"]), (1, 1))

    def test_eingefroren_in_vorlage_und_antrag(self):
        _, feature, ziel = self.aufbau()
        offen = self.ok(self.antrag(ziel))["freigabe"]
        for status in planung.EINGEFROREN:
            with kern.transaktion() as db:
                db.execute("UPDATE planungen SET status = ?", (status,))
            self.nein(self.antrag(feature), "planung_eingefroren")
            self.nein(self.antrag(ziel, messbar="Umsatz > 0, je Woche"), "planung_eingefroren")
            self.nein(self.erteilen(offen), "planung_eingefroren")

    def test_nur_im_status_bereit(self):
        _, feature, ziel = self.aufbau()
        offen = self.ok(self.antrag(feature))["freigabe"]
        for status in ("entwurf", "abgenommen", "verworfen"):
            with kern.transaktion() as db:
                db.execute("UPDATE eintraege SET status = ? WHERE id IN (?, ?)", (status, feature, ziel))
            for kennung in (feature, ziel):
                self.nein(self.antrag(kennung, messbar="anders"), "status_falsch")
            self.nein(self.erteilen(offen), "status_falsch")

    def test_ablehnen_nur_gruender_im_eigenen_terminal_negativ(self):
        _, feature, ziel = self.aufbau()
        for kennung in (feature, ziel):
            daten = self.ok(self.antrag(kennung))
            with self.als(None):
                self.nein(freigabe.ablehnen(daten["freigabe"], "sparring", "nein"), "nur_gruender")
                for weg in ("stab_sitzung", "chat", "dauerauftrag", "vollmacht"):
                    with self.subTest(kennung=kennung, weg=weg), mock.patch.object(kern, "entscheidungsweg", return_value=weg):
                        self.nein(freigabe.ablehnen(daten["freigabe"], "gruender", "nein"), "nur_gruender_terminal")
            with kern.lesen() as db:
                self.assertEqual(db.execute("SELECT status FROM kriterium_antraege WHERE id = ?", (daten["id"],)).fetchone()[0], "offen")
                self.assertEqual(db.execute("SELECT status FROM freigaben WHERE id = ?", (daten["freigabe"],)).fetchone()[0], "offen")

    def test_nach_einem_impuls_faellt_in_phase_b_die_marke_der_einheit(self):
        _, feature, ziel = self.aufbau()
        offen = {k: self.ok(self.antrag(k))["freigabe"] for k in (feature, ziel)}
        kennung = self.planung_von(feature)["id"]
        with kern.transaktion() as db:
            planung.impuls(db, kennung, "anders schneiden", "mensch:gruender", "schnitt")
            db.executemany("INSERT INTO planung_fertig (planung, ebene, bezug, von, ts) VALUES (?, 'einheit', ?, ?, ?)",
                           [(kennung, "A", "einheit-a-po", kern.jetzt_iso()), (kennung, "Q", "einheit-q-po", kern.jetzt_iso())])
        vorher = self.stand()
        self.ok(self.erteilen(offen[ziel]))
        self.assertEqual(self.stand(), vorher, "am Ziel bleibt jede Marke")
        self.ok(self.erteilen(offen[feature]))
        self.assertEqual(self.kriterium(feature, "f1")["version"], 2)
        with kern.lesen() as db:
            self.assertEqual([z[0] for z in db.execute("SELECT bezug FROM planung_fertig WHERE planung = ?", (kennung,))], ["Q"])
            text = db.execute("SELECT inhalt FROM nachrichten WHERE an = 'einheit-a-po' AND inhalt LIKE '%angenommen: Kriterium f1%'").fetchone()[0]
        self.assertIn("neu fertig", text)

    def test_verwerfen_nennt_die_ebene(self):
        _, feature, ziel = self.aufbau()
        offen = [(self.ok(self.antrag(k)), wort) for k, wort in ((feature, "Feature"), (ziel, "Ziel"))]
        with self.als(None):
            vw = self.ok(backlog.verwerfen_mensch("gruender", ziel, "überholt"))["id"]
        for daten, wort in offen:
            with self.subTest(wort=wort), kern.lesen() as db:
                erwartet = ("abgelehnt", f"{wort} verworfen ({vw})")
                self.assertEqual(tuple(db.execute("SELECT status, ablehnung FROM kriterium_antraege WHERE id = ?", (daten["id"],)).fetchone()), erwartet)
                self.assertEqual(tuple(db.execute("SELECT status, grund FROM freigaben WHERE id = ?", (daten["freigabe"],)).fetchone()), erwartet)

    def test_abgelehnt_bleibt_die_alte_fassung(self):
        _, feature, _ = self.aufbau()
        daten = self.ok(self.antrag(feature))
        with self.als(None):
            self.ok(freigabe.ablehnen(daten["freigabe"], "gruender", "nein"))
        self.assertEqual(self.kriterium(feature, "f1")["version"], 1)
        self.nein(self.erteilen(daten["freigabe"]), "bereits_entschieden")

    def test_offener_antrag_haelt_abnahme_und_takt(self):
        story, feature, ziel = self.aufbau()
        self.story_durch(story)
        daten = self.ok(self.antrag(feature))
        with self.als("einheit-a-po"):
            self.nein(backlog.abnehmen(feature, "Abnahme"), "kriterium_antrag_offen")
        _, uebersprungen = takt.faellige_arbeit(kern.modell())
        self.assertIn({"gegenstand": feature, "grund": "kriterium_antrag_offen", "antraege": [daten["id"]]}, uebersprungen)
        ziel_antrag = self.ok(self.antrag(ziel))
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (feature,))
        with self.als(None):
            self.nein(backlog.ziel_abnehmen_mensch("gruender", ziel), "kriterium_antrag_offen")
            self.ok(freigabe.ablehnen(ziel_antrag["freigabe"], "gruender", "nein"))
            antwort = backlog.ziel_abnehmen_mensch("gruender", ziel)
        self.assertNotEqual(antwort["grund"], "kriterium_antrag_offen")

    def test_gruender_sieht_die_ebene(self):
        _, feature, ziel = self.aufbau()
        for kennung, ort in ((feature, f"des Features {feature}"), (ziel, f"des Ziels {ziel}")):
            daten = self.ok(self.antrag(kennung))
            with self.als(None):
                zeile = next(z for z in self.ok(freigabe.liste_mensch())["freigaben"] if z["id"] == daten["freigabe"])
            text = cli._freigabe_zeile(zeile)
            self.assertIn(ort, text)
            self.assertNotIn("der Story", text)
            self.assertNotIn("Zustimmung des E-PO", zeile["nachweis"])


class FelderBereit(StatusBereit):
    def aendern(self, kennung, wer, **werte):
        with self.als(wer):
            return backlog.eintrag_aendern(kennung, **werte)

    def test_feature_und_story_nach_der_planfreigabe(self):
        story, feature, _ = self.aufbau()
        for kennung, wer in ((feature, "einheit-a-po"), (story, "a1-po")):
            with self.subTest(kennung=kennung):
                vorher = {f: self.eintrag(kennung)[f] for f in ("status", "etappe", "sprint", "runde")}
                for feld in backlog.FELDER:
                    self.ok(self.aendern(kennung, wer, **{feld: f"neu {feld}"}))
                    self.assertEqual(self.eintrag(kennung)[feld], f"neu {feld}")
                self.assertEqual({f: self.eintrag(kennung)[f] for f in vorher}, vorher)
                with self.als(wer):
                    self.assertEqual([a["feld"] for a in self.ok(backlog.lesen_voll(kennung))["aenderungen"]], list(backlog.FELDER))
        self.assertEqual(self.planung_von(story)["status"], "freigegeben")
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(story))

    def test_story_felder_und_plan_hash(self):
        story, _, _ = self.aufbau()
        kennung = self.planung_von(story)["id"]
        with kern.lesen() as db:
            vorher = planung.plan_hash(db, kennung)["sha256"]
        self.ok(self.aendern(story, "a1-po", braucht="Doku", erzeugt="Bericht"))
        self.assertEqual((self.eintrag(story)["braucht"], self.eintrag(story)["erzeugt"]), ("Doku", "Bericht"))
        with kern.lesen() as db:
            self.assertNotEqual(planung.plan_hash(db, kennung)["sha256"], vorher)
            self.assertIs(planung._plan_hash_der_vorlage(db, kennung)["wie_beantragt"], False)

    def test_nur_der_zustaendige_po_negativ(self):
        story, feature, _ = self.aufbau()
        self.nein(self.aendern(story, "a1-autor-1", was="x"), "bereit_nur_po")
        for kennung, agenten in ((story, ("q1-po", "einheit-a-po", "a1-teamcoach", "stabs-agent")), (feature, ("einheit-q-po", "a1-po", "stabs-agent"))):
            for wer in agenten:
                with self.subTest(kennung=kennung, wer=wer):
                    self.nein(self.aendern(kennung, wer, was="x"), "aendern_nur_wer_anlegt")

    def test_ziel_bleibt_gesperrt_negativ(self):
        _, _, ziel = self.aufbau()
        self.nein(self.aendern(ziel, "stabs-agent", was="x"), "nur_im_entwurf")

    def test_story_feld_am_feature_negativ(self):
        _, feature, _ = self.aufbau()
        self.nein(self.aendern(feature, "einheit-a-po", aendert="a.py"), "story_feld_nur_story")

    def test_gezogen_und_am_ende_negativ(self):
        story, feature, _ = self.aufbau()
        for status in ("gezogen", "in_arbeit", "zurueck", "geprueft_team", "geprueft_aussen", "abgenommen", "verworfen"):
            with kern.transaktion() as db:
                db.execute("UPDATE eintraege SET status = ? WHERE id IN (?, ?)", (status, story, feature))
            with self.subTest(status=status):
                self.nein(self.aendern(story, "a1-po", was="x"), "nur_im_entwurf")
                self.nein(self.aendern(feature, "einheit-a-po", was="x"), "nur_im_entwurf")

    def test_ausserhalb_der_planfreigabe_negativ(self):
        story, feature, _ = self.aufbau()
        for status in ("einheiten", "teams", "vorlage", "beantragt", "impuls", "abgeschlossen"):
            with kern.transaktion() as db:
                db.execute("UPDATE planungen SET status = ?", (status,))
            with self.subTest(status=status):
                self.nein(self.aendern(story, "a1-po", was="x"), "nur_im_entwurf")
                self.nein(self.aendern(feature, "einheit-a-po", was="x"), "nur_im_entwurf")

    def test_ohne_inhalt_negativ(self):
        story, _, _ = self.aufbau()
        self.nein(self.aendern(story, "a1-po"), "nichts_zu_aendern")
        self.nein(self.aendern(story, "a1-po", was=" "), "pflichtfeld_leer:was")
        self.nein(self.aendern(story, "a1-po", was=self.eintrag(story)["was"]), "keine_aenderung")

    def test_ausfuehrbarkeit_gilt_weiter_negativ(self):
        story, _, _ = self.aufbau()
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET ausfuehrbarkeit = 'pflicht'")
        antwort = self.nein(self.aendern(story, "a1-po", faehigkeiten="terminal_mensch", voraussetzungen="freier Text"), "voraussetzung_ungueltig")
        self.assertIn("nach der Planfreigabe dort nur der T-PO", antwort["daten"]["ersatz"])
        self.nein(self.aendern(story, "a1-po", faehigkeiten="terminal_mensch", voraussetzungen="konfiguration:probe"), "voraussetzung_offen")
        # S-1163: `aendert` ändert in bereit nur der E-PO, und ein absoluter Pfad ist kein Pfad; das Recht fehlt dem Umsetzer bei einem Pfad im Git-Ordner
        self.nein(self.aendern(story, "a1-po", aendert=".git/hooks/x"), "aendert_nur_mit_zustimmung")
        self.nein(self.aendern(story, "einheit-a-po", aendert=".git/hooks/x"), "voraussetzung_offen")
        zeile = self.eintrag(story)
        self.assertEqual((zeile["faehigkeiten"], zeile["voraussetzungen"], zeile["aendert"]), ("keine", "keine", "keine"), "die Weigerung rollt zurück")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM eintrag_aenderungen WHERE eintrag = ?", (story,)).fetchone()[0], 0)


class FelderBereitPlanlinter(StatusBereit, TorFall):
    """S-508 am zweiten Tor der Planfreigabe (S-518). Tor und Schwere sind Testwerte."""
    def aendern(self, kennung, wer, **werte):
        with self.als(wer):
            return backlog.eintrag_aendern(kennung, **werte)

    def test_neuer_einwand_wird_verweigert_und_rollt_zurueck_negativ(self):
        self.mit("L2")
        story, _, _ = self.aufbau()
        braucht = self.eintrag(story)["braucht"]
        daten = self.nein(self.aendern(story, "a1-po", braucht="Ergebnis von S-999"), "planlinter_verstoss")["daten"]
        self.assertEqual((daten["regel"], daten["schwere"], daten["zeitpunkt"]), ("L2", SCHWERE, "eintrag_aendern"))
        self.assertEqual([(e["code"], e["kennung"]) for e in daten["einwaende"]], [("eingang_ohne_kante", story)])
        anderes = self.ziel_bereit()  # S-504: wer im Text eine Kennung nennt, trägt einen echten Knoten als `eingang` ein
        self.nein(self.aendern(story, "a1-po", was=f"baut auf {anderes} auf", eingang=anderes), "planlinter_verstoss")
        self.assertEqual(self.eintrag(story)["braucht"], braucht)
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM eintrag_aenderungen WHERE eintrag = ?", (story,)).fetchone()[0], 0)

    def test_aendert_ohne_pfad_der_fachregel_negativ(self):
        """L7 über die echte Regel: am Plan aus der Datenbank, hier mit einem vererbten Fachreview von Hand."""
        self.mit("L7")
        story, _, _ = self.aufbau()
        lesen = planlinter.plan_lesen

        def mit_fachreview(*args, **kwargs):
            plan = lesen(*args, **kwargs)
            vorlage = next(k for k in plan["kriterien"] if k["eintrag"] == story)
            plan["kriterien"].append({**vorlage, "schluessel": "v1", "pruefart": "fachreview", "pruefung": "security"})
            plan["fachregeln"] = {"security": ["plattformen/*"]}
            for s in plan["stories"]:
                s["fachreviewer"] = ["security"]
            return plan
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET aendert = 'plattformen/a.py' WHERE id = ?", (story,))
        with mock.patch.object(planlinter, "plan_lesen", mit_fachreview), mock.patch.object(backlog.ausfuehrbarkeit, "aenderung_pruefen"):
            daten = self.nein(self.aendern(story, "einheit-a-po", aendert="doku/a.md"), "planlinter_verstoss")["daten"]  # S-1163: `aendert` ändert in bereit der E-PO
            self.assertEqual((daten["regel"], daten["einwaende"][0]["code"]), ("L7", "pfad_ohne_regel"))
            self.ok(self.aendern(story, "einheit-a-po", aendert="plattformen/b.py"))

    def test_ein_alter_einwand_haelt_nichts_auf(self):
        self.mit("L1")
        story, feature, _ = self.aufbau()
        with kern.transaktion() as db:
            db.execute("INSERT INTO story_vorgaenger (story, vorgaengerin, von, ts) VALUES (?, ?, 'a1-po', 't')", (story, story))
        self.ok(self.aendern(story, "a1-po", was="Story, lesbarer"))
        self.ok(self.aendern(feature, "einheit-a-po", was="Feature, lesbarer"))

    def test_am_feature_gilt_dasselbe_negativ(self):
        self.mit("L1")
        _, feature, _ = self.aufbau()
        einwand = {"regel": "L1", "version": 1, "schwere": SCHWERE, "code": "kreis", "kennung": feature, "text": "t"}
        with mock.patch.object(planlinter, "pruefen", side_effect=[[], [einwand]]):
            self.nein(self.aendern(feature, "einheit-a-po", was="neu"), "planlinter_verstoss")
        self.assertNotEqual(self.eintrag(feature)["was"], "neu")

    def test_story_schneiden_geht_nicht_am_tor_vorbei_negativ(self):
        """S-504: Der Schnitt schreibt `eingang` und Kanten an bereiten Teilen selbst; ein neuer Einwand wird verweigert und rollt zurück."""
        self.mit("L2")
        story, feature, _ = self.aufbau()
        teil, vor = self.story_bereit(feature), self.story_bereit(feature)
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET eingang = ? WHERE id = ?", (vor, story))
        einwand = {"regel": "L2", "version": 1, "schwere": SCHWERE, "code": "eingang_ohne_kante", "kennung": teil, "text": "t"}

        def schneiden():
            with self.als("a1-po"):
                return planung.story_schneiden(story, [teil], "zu groß")
        with mock.patch.object(planung, "_schnitt_muss_ohne_traeger", return_value=[]):
            with mock.patch.object(planlinter, "pruefen", side_effect=[[], [einwand]]):
                daten = self.nein(schneiden(), "planlinter_verstoss")["daten"]
            self.assertEqual((daten["regel"], daten["zeitpunkt"]), ("L2", "story_schneiden"))
            self.assertEqual(self.eintrag(teil)["eingang"], "", "die Weigerung rollt zurück")
            with mock.patch.object(planlinter, "pruefen", return_value=[einwand]):
                self.ok(schneiden())
        self.assertEqual(self.eintrag(teil)["eingang"], vor)

    def test_ausgeschaltet_prueft_nichts(self):
        self.mit("L2", tor="aus")
        story, _, _ = self.aufbau()
        self.ok(self.aendern(story, "a1-po", braucht="Ergebnis von S-999"))
