"""S-1676 (V1): Der Planprüfer ist nur nach einem gebuchten, bestandenen Probelauf einschaltbar. Die Prüfzelle stellt Material und Fehler, die benannte Identität
des Planprüfers berichtet über `planpruefung_lesen` und `pruefung_abgeben`, der Architekt reicht die drei Rohberichte ein, die Plattform rechnet."""
import contextvars
import copy
import json
import os
import unittest
from unittest import mock

import test_planfreigabe as basis
from hilfe import FirmaTest, schreibe_json
from test_handlung_weg import architekt

import backlog
import detail
import guard
import kern
import planlinter
import planpruefer
import planpruefung

ECHT_EINGESCHALTET = planpruefung.eingeschaltet  # vor jedem Ersatz der Fixture gelesen
PRUEFER, WAEHLER, ARCHITEKT = "a1-autor-1", "qs-pruefer-1", "unternehmensarchitekt"
MODELL = "claude-sonnet-5-6"
FEHLER = [f"S-90{n}" for n in range(1, 6)]
PLAN_FEHLER = {"stories": [{"id": k, "was": "mit Fehler"} for k in FEHLER]}
PLAN_SAUBER = {"stories": [{"id": "S-950", "was": "sauber"}]}


def befund(kennung, schwere="hoch", regel="PF-1"):
    return {"regel": regel, "kennung": kennung, "text": "t", "schwere": schwere}


class Probe:
    """Die Schritte eines Probelaufs als Fixture, auch für die Tests zum Schalter."""

    def probe_vorbereiten(self):
        ersatz = mock.patch.object(planlinter, "schalter", lambda: "aus")  # H-5 ist nicht Gegenstand dieser Tests
        ersatz.start()
        self.addCleanup(ersatz.stop)
        with self.als(None):
            self.ok(planpruefung.werkzeug_einschalten_mensch("gruender", "Fixture"))

    def benennen(self, agent=PRUEFER):
        with kern.lesen() as db:
            da = db.execute("SELECT 1 FROM planpruefer_identitaeten WHERE agent = ?", (agent,)).fetchone()
        if not da:
            with self.als(None):
                self.ok(planpruefung.benennen_mensch("gruender", agent))

    def stellen(self, agent=WAEHLER, fehler=FEHLER, plan_fehler=PLAN_FEHLER, plan_sauber=PLAN_SAUBER):
        with self.als(agent):
            return backlog.probelauf_material(plan_fehler, list(fehler), plan_sauber)

    def pakete(self):
        """(Fehlerpaket, sauberes Paket) der jüngsten Probe."""
        with kern.lesen() as db:
            z = db.execute("SELECT paket_fehler, paket_sauber FROM planproben ORDER BY rowid DESC LIMIT 1").fetchone()
        return z["paket_fehler"], z["paket_sauber"]

    def im_lauf(self, lauf, agent=PRUEFER, modell=MODELL):
        schreibe_json(kern.laufzeit() / "laeufe" / lauf / "prozess.json", {"agent": agent, "modell": modell})
        return mock.patch.dict(os.environ, {"COASE_RUN": lauf})

    def bericht(self, paket, befunde=(), lauf="L-p1", agent=PRUEFER, modell=MODELL, urteil=None):
        with self.als(agent), self.im_lauf(lauf, agent, modell):
            gelesen = backlog.planpruefung_lesen(paket, 0)
            if gelesen["status"] != "DECIDED":
                return gelesen
            daten = gelesen["daten"]
            for seite in range(2, daten.get("seiten", 1) + 1):
                self.ok(backlog.planpruefung_lesen(paket, seite))
            urteil = urteil or planpruefer.urteil_rechnen(list(befunde))
            return backlog.pruefung_abgeben(paket, daten["eingabe_sha256"],
                                            {"planung": paket, "plan_hash": daten["plan_hash"], "urteil": urteil, "befunde": list(befunde)})

    def buchen(self, probe, berichte, agent=ARCHITEKT):
        with self.als(agent):
            return backlog.probelauf_buchen(probe, berichte)

    def berichte_abgeben(self, gefunden=(5, 4), falsche=1):
        fehlerplan, sauber = self.pakete()
        ids = [self.ok(self.bericht(fehlerplan, [befund(k) for k in FEHLER[:n]], lauf=f"L-{fehlerplan}-{i}"))["id"] for i, n in enumerate(gefunden)]
        ids.append(self.ok(self.bericht(sauber, [befund(f"S-95{n}") for n in range(falsche)], lauf=f"L-{sauber}"))["id"])
        return ids

    def durchlauf(self, gefunden=(5, 4), falsche=1):
        """Ein ganzer Probelauf bis zur Buchung."""
        self.benennen()
        probe = self.ok(self.stellen())["probe"]
        return self.ok(self.buchen(probe, self.berichte_abgeben(gefunden, falsche)))

    def einschalten(self, grund="Probelauf bestanden"):
        with self.als(None):
            return planpruefung.einschalten_mensch("gruender", grund)

    def an(self):
        with kern.lesen() as db:
            return ECHT_EINGESCHALTET(db)

    def hindernis(self):
        with kern.lesen() as db:
            return planpruefung.probelauf_hindernis(db)


class Bedingung(Probe, FirmaTest):
    def setUp(self):
        super().setUp()
        self.probe_vorbereiten()

    def test_bestanden_und_die_grenzen(self):
        for gefunden, falsche, ergebnis in (((5, 4), 1, "bestanden"), ((3, 5), 0, "nicht_bestanden"), ((5, 5), 2, "nicht_bestanden"),
                                            ((4, 4), 0, "bestanden")):
            with self.subTest(gefunden=gefunden, falsche=falsche):
                antwort = self.durchlauf(gefunden, falsche)
                self.assertEqual((antwort["ergebnis"], antwort["gefunden"], antwort["falsche_sperren"]), (ergebnis, list(gefunden), falsche))
                self.assertEqual(self.hindernis() is None, ergebnis == "bestanden")

    def test_falsche_sperre_nur_mit_schwere_hoch_und_regel(self):
        bericht = {"befunde": [befund("x", "hoch", "urteil"), befund("y", "mittel", "PF-7"), befund("z")]}
        treffer = [{"befunde": [befund(k) for k in FEHLER]}] * 2
        self.assertEqual(planpruefer.probe_auswerten(FEHLER, treffer, bericht)["falsche_sperren"], 1)

    def test_gefunden_zaehlt_nur_das_feld_kennung(self):
        im_text = {"befunde": [{**befund("anders"), "text": " ".join(FEHLER)}]}
        self.assertEqual(planpruefer.probe_auswerten(FEHLER, [im_text, im_text], {"befunde": []})["gefunden"], [0, 0])

    def test_ungueltiger_bericht_wird_verweigert(self):
        self.benennen()
        self.ok(self.stellen())
        fehlerplan = self.pakete()[0]
        self.nein(self.bericht(fehlerplan, [befund("S-901")], urteil="bestanden"), "urteil_abweichend")
        with self.als(PRUEFER), self.im_lauf("L-x"):
            sha = self.ok(backlog.planpruefung_lesen(fehlerplan, 0))["eingabe_sha256"]
            self.nein(backlog.pruefung_abgeben(fehlerplan, sha, {"bestanden": True}))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM planprobe_berichte").fetchone()[0], 0)

    def test_ohne_die_drei_berichte_kein_ergebnis_und_keine_wiederholung(self):
        self.benennen()
        probe = self.ok(self.stellen())["probe"]
        fehlerplan, sauber = self.pakete()
        erster = self.ok(self.bericht(fehlerplan, lauf="L-1"))["id"]
        self.nein(self.bericht(fehlerplan, lauf="L-1"), "probelauf_bericht_bereits_da")  # zwei Läufe, nicht zweimal derselbe
        self.nein(self.buchen(probe, [erster]), "probelauf_berichte_unvollstaendig")
        zweiter = self.ok(self.bericht(fehlerplan, lauf="L-2"))["id"]
        self.nein(self.bericht(fehlerplan, lauf="L-3"), "probelauf_bericht_bereits_da")
        dritter = self.ok(self.bericht(sauber, lauf="L-4"))["id"]
        self.nein(self.buchen(probe, [erster, zweiter]), "probelauf_berichte_unvollstaendig")
        self.ok(self.buchen(probe, [erster, zweiter, dritter]))
        self.nein(self.buchen(probe, [erster, zweiter, dritter]), "probelauf_schon_gebucht")

    def test_fehlt_nicht_bestanden_veraltet(self):
        self.assertEqual(self.nein(self.einschalten(), "probelauf_fehlt")["grund"], "probelauf_fehlt")
        self.durchlauf((3, 3))
        self.nein(self.einschalten(), "probelauf_nicht_bestanden")
        self.durchlauf()
        self.ok(self.einschalten())
        self.assertTrue(self.an())
        liste = copy.deepcopy(planpruefer.checkliste())
        regeln = copy.deepcopy(liste)
        regeln["regeln"][0]["text"] += " neu"
        auftrag = {**liste, "auftrag": liste["auftrag"] + " neu"}
        for name, ersatz in (("checkliste", mock.patch.object(planpruefer, "checkliste", lambda daten=None: regeln)),
                             ("pruefauftrag", mock.patch.object(planpruefer, "checkliste", lambda daten=None: auftrag)),
                             ("pruefauftrag", mock.patch.object(planpruefung, "_auftrag_text", lambda k, h: "anderer Weckauftrag")),
                             ("modell", mock.patch.object(kern, "modell_von", lambda daten, m=None: "claude-opus-5-6"))):
            with self.subTest(geaendert=name), ersatz:
                self.assertFalse(self.an())
                self.assertEqual(self.nein(self.einschalten(), "probelauf_veraltet")["daten"]["geaendert"], [name])
                with kern.lesen() as db:
                    daten = planpruefung.ausgeschaltet(db).daten
                self.assertEqual((daten["ursache"], daten["geaendert"]), ("probelauf_veraltet", [name]))
        self.assertTrue(self.an())

    def test_nur_die_juengste_buchung_zaehlt(self):
        self.durchlauf()
        self.ok(self.einschalten())
        self.durchlauf((0, 0))
        self.assertFalse(self.an())

    def test_neue_buchung_schaltet_nie_wieder_ein(self):
        def widerrufen(probe):
            with self.als(None):
                self.ok(planpruefung.probelauf_widerrufen_mensch("gruender", probe, "Befund"))

        def fehlschlag(probe):
            self.durchlauf((0, 0))

        for name, stoeren in (("widerrufen", widerrufen), ("nicht bestanden", fehlschlag), ("nur neu gebucht", lambda probe: None)):
            with self.subTest(fall=name):
                probe = self.durchlauf()["probe"]
                self.ok(self.einschalten())
                self.assertTrue(self.an())
                stoeren(probe)
                self.durchlauf()
                self.assertIsNone(self.hindernis())
                self.assertFalse(self.an(), "der Architekt bucht, einschalten kann nur der Gründer")
                self.ok(self.einschalten())
                self.assertTrue(self.an())

    def test_kein_schalter_und_keine_konfiguration_ueberspringt(self):
        with kern.transaktion() as db:
            db.execute("INSERT INTO planpruefer_schalter (id, stand, grund, mensch, ts) VALUES ('PS-1', 'an', 'g', 'gruender', ?)", (kern.jetzt_iso(),))
        kern.konfiguration_setzen(planpruefer="an", probelauf="bestanden", planpruefer_probelauf=True)
        with mock.patch.dict(os.environ, {"COASE_MODELL_ERSATZ": MODELL, "COASE_PROBELAUF": "1"}):
            self.assertFalse(self.an())
        self.assertEqual(self.hindernis()[0], "probelauf_fehlt")

    def test_bericht_nur_mit_dem_modell_der_rolle(self):
        self.benennen()
        self.ok(self.stellen())
        self.nein(self.bericht(self.pakete()[0], modell="claude-opus-5-6"), "probelauf_modell_abweichend")

    def test_werkzeugschalter_aus_auch_fuer_probematerial(self):
        self.benennen()
        probe = self.ok(self.stellen())["probe"]
        fehlerplan = self.pakete()[0]
        with self.als(None):
            self.ok(planpruefung.werkzeug_ausschalten_mensch("gruender", "g"))
        self.nein(self.bericht(fehlerplan), "planpruefer_werkzeug_aus")
        with self.als(PRUEFER), self.im_lauf("L-aus"):
            self.nein(backlog.pruefung_abgeben(fehlerplan, "0" * 64, {}), "planpruefer_werkzeug_aus")
        self.nein(self.stellen(), "planpruefer_werkzeug_aus")
        self.nein(self.buchen(probe, []), "planpruefer_werkzeug_aus")


class Buchung(Probe, FirmaTest):
    """k2: wer wählt, wer einreicht, wer nie bucht, wer einschaltet, Kette und Widerruf."""

    def setUp(self):
        super().setUp()
        self.probe_vorbereiten()

    def test_nur_die_pruefzelle_waehlt(self):
        for agent in (ARCHITEKT, PRUEFER, "a1-po"):
            with self.subTest(agent=agent):
                self.nein(self.stellen(agent=agent), "nur_pruefzelle")
        self.ok(self.stellen())

    BETEILIGT = {
        "bericht": "INSERT INTO berichte (id, eintrag, runde, agent, fence, zusammenfassung, belege, fertig, ts) VALUES ('R-9', :s, 1, :a, 1, 'z', '[]', 1, :t)",
        "pruefung": "INSERT INTO pruefungen VALUES ('P-9', :s, 1, 'aussen', :a, '', :t)",
        "fachreview": "INSERT INTO fachreviews (id, story, runde, review, produkt, commit_hash, agent, ergebnis, befunde, ts, auftrag) "
                      "VALUES ('FR-9', :s, 1, 'security-org', 'organisation', 'c', :a, 'ok', '', :t, '')",
        "rueckgabe": "INSERT INTO rueckgaben (id, eintrag, runde, art, grund, von, ts) VALUES ('RK-9', :s, 1, 'team', 'g', :a, :t)"}

    def beteiligen(self, weg, story=planpruefung.V3_STORY):
        with kern.transaktion() as db:
            db.execute(self.BETEILIGT[weg], {"s": story, "a": WAEHLER, "t": kern.jetzt_iso()})

    def test_waehler_nicht_an_v3_beteiligt(self):
        for weg, tabelle in (("bericht", "berichte"), ("pruefung", "pruefungen"), ("fachreview", "fachreviews"), ("rueckgabe", "rueckgaben")):
            with self.subTest(weg=weg):
                self.beteiligen(weg)
                self.nein(self.stellen(), "waehler_an_v3_beteiligt")
                with kern.transaktion() as db:
                    db.execute(f"DELETE FROM {tabelle}")
        self.ok(self.stellen())

    def test_waehler_nicht_ueber_ein_buendel_beteiligt(self):
        """V3 kam mit dem Schritt eines Bündels in den Hauptzweig: Wer das Bündel geprüft hat, wählt nicht. Ohne auffindbaren Schritt wählt niemand."""
        with kern.lesen() as db:
            spalten = [z["name"] for z in db.execute("PRAGMA table_info(eintraege)") if z["notnull"] and z["dflt_value"] is None]
        werte = {"id": planpruefung.V3_STORY, "ebene": "story", "status": "abgenommen", "runde": 1}
        with kern.transaktion() as db:
            namen = sorted(set(spalten) | set(werte))
            db.execute(f"INSERT INTO eintraege ({', '.join(namen)}) VALUES ({', '.join('?' * len(namen))})", [werte.get(n, "x") for n in namen])
        self.nein(self.stellen(), "v3_beteiligte_unklar")  # abgenommen ohne Stand und ohne Bündel, etwa von außen
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET runde = 2 WHERE id = ?", (planpruefung.V3_STORY,))  # der Stand einer früheren Runde zählt weiter
            db.execute("INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) VALUES (?, 1, 'organisation', 'v3', 'R-1', ?)",
                       (planpruefung.V3_STORY, kern.jetzt_iso()))
        self.nein(self.stellen(), "v3_beteiligte_unklar")
        folge = ["a", "v3", "b", "c"]
        kette = [{"ergebnis": "DECIDED", "art": "backlog.abnehmen", "daten": {"id": story, "hauptzweig": [{"produkt": "organisation", "alt": alt, "neu": neu}]}}
                 for story, alt, neu in (("S-800", "a", "b"), ("S-801", "b", "c"))]
        with mock.patch.object(kern, "nachweise_lesen", return_value=kette), \
                mock.patch.object(backlog, "_buendel_vorfahr", lambda produkt, x, y: folge.index(x) <= folge.index(y)):
            self.beteiligen("pruefung", "S-801")  # ein späteres Bündel macht nicht befangen
            self.ok(self.stellen())
            self.beteiligen("fachreview", "S-800")
            self.nein(self.stellen(), "waehler_an_v3_beteiligt")

    def test_waehler_nach_dem_material_an_v3_beteiligt(self):
        self.benennen()
        probe = self.ok(self.stellen())["probe"]
        ids = self.berichte_abgeben()
        self.beteiligen("pruefung")
        self.nein(self.buchen(probe, ids), "waehler_an_v3_beteiligt")

    def test_ein_lauf_liest_nur_ein_paket(self):
        self.benennen()
        self.ok(self.stellen())
        fehlerplan, sauber = self.pakete()
        for erst, dann, lauf in ((fehlerplan, sauber, "L-x"), (sauber, fehlerplan, "L-y")):
            with self.subTest(erst=erst), self.als(PRUEFER), self.im_lauf(lauf):
                self.ok(backlog.planpruefung_lesen(erst, 0))
                self.nein(backlog.planpruefung_lesen(dann, 0), "probelauf_ein_paket_je_lauf")
                self.ok(backlog.planpruefung_lesen(erst, 0))
        self.nein(self.bericht(sauber, lauf="L-x"), "probelauf_ein_paket_je_lauf")
        self.ok(self.bericht(sauber, lauf="L-z"))

    def test_waehler_nicht_als_planpruefer_vorgesehen(self):
        self.benennen(WAEHLER)
        self.nein(self.stellen(), "waehler_als_planpruefer_vorgesehen")

    def test_material_braucht_fuenf_fehler_im_fehlerplan(self):
        for falsch in (FEHLER[:4], FEHLER[:4] + FEHLER[:1], FEHLER[:4] + ["S-999"]):
            with self.subTest(fehler=falsch):
                self.nein(self.stellen(fehler=falsch), "probelauf_material_ungueltig")
        self.nein(self.stellen(plan_sauber=PLAN_FEHLER), "probelauf_material_ungueltig")

    def test_der_architekt_reicht_ein_und_der_gepruefte_bucht_nie(self):
        self.benennen()
        probe = self.ok(self.stellen())["probe"]
        ids = self.berichte_abgeben()
        for agent in (PRUEFER, WAEHLER, "a1-po"):
            with self.subTest(agent=agent):
                self.nein(self.buchen(probe, ids, agent=agent), "nur_architekt")
        self.ok(self.buchen(probe, ids))

    def test_waehler_berichtet_nicht(self):
        probe = self.ok(self.stellen())
        self.benennen(WAEHLER)
        self.nein(self.bericht(probe["pakete"][0], agent=WAEHLER), "pruefer_nicht_unabhaengig")

    def test_waehler_nach_dem_material_benannt(self):
        self.benennen()
        probe = self.ok(self.stellen())["probe"]
        ids = self.berichte_abgeben()
        self.benennen(WAEHLER)
        self.nein(self.buchen(probe, ids), "waehler_als_planpruefer_vorgesehen")

    def test_loesung_nur_verdeckt(self):
        """Datenbank, Kette und Detailprotokoll tragen die eingebauten Fehler nicht als Lösung; die Datei liest kein Agent, die Buchung rechnet daraus."""
        self.benennen()
        probe = self.ok(self.stellen())["probe"]
        with kern.lesen() as db:
            zeile = dict(db.execute("SELECT * FROM planproben WHERE id = ?", (probe,)).fetchone())
        self.assertFalse([k for k, wert in zeile.items() if "S-90" in str(wert)])
        self.assertEqual(self.letzter("planung.probelauf_material")["daten"]["loesung_sha256"], zeile["loesung_sha256"])
        self.assertNotEqual(zeile["loesung_sha256"], planpruefer._sha(sorted(FEHLER)), "ohne Salz zu erraten")
        self.assertTrue(detail.nur_summe("mcp__backlog__probelauf_material"))
        self.assertNotIn("S-90", json.dumps(detail.eingabe_als_summe({"planinhalt_fehler": PLAN_FEHLER, "fehler": FEHLER})))
        pfad = planpruefung._loesung_pfad(probe)
        self.assertEqual(json.loads(pfad.read_text(encoding="utf-8"))["fehler"], FEHLER)
        for agent, werkzeug, feld in ((PRUEFER, "Read", "file_path"), (WAEHLER, "Grep", "path")):
            with self.subTest(werkzeug=werkzeug), self.als(agent):
                roh = {"tool_name": werkzeug, "tool_input": {feld: str(pfad), "pattern": "S-9"}, "cwd": str(self.home), "tool_use_id": "toolu_1"}
                code, _, fehler = contextvars.copy_context().run(guard.ausfuehren, json.dumps(roh))
                self.assertNotEqual(code, 0)
                self.assertIn("probelauf_verdeckt", fehler)

    def test_loesung_fehlt_oder_geaendert(self):
        self.benennen()
        probe = self.ok(self.stellen())["probe"]
        ids = self.berichte_abgeben((0, 0), 0)
        pfad = planpruefung._loesung_pfad(probe)
        daten = json.loads(pfad.read_text(encoding="utf-8"))
        schreibe_json(pfad, {**daten, "fehler": []})
        self.nein(self.buchen(probe, ids), "probelauf_loesung_fehlt")
        pfad.unlink()
        self.nein(self.buchen(probe, ids), "probelauf_loesung_fehlt")
        schreibe_json(pfad, daten)
        self.assertEqual(self.ok(self.buchen(probe, ids))["ergebnis"], "nicht_bestanden")

    def test_beide_bestaetigungen_in_der_kette_von_verschiedenen(self):
        self.durchlauf()
        material, buchung = self.letzter("planung.probelauf_material"), self.letzter("planpruefer.probelauf_gebucht")
        self.assertEqual((material["daten"]["waehler"], material["daten"]["bestaetigt"]), (WAEHLER, True))
        self.assertEqual((buchung["daten"]["waehler"], buchung["daten"]["einreicher"], buchung["daten"]["agent"]), (WAEHLER, ARCHITEKT, PRUEFER))
        self.assertNotIn("S-901", str(material["daten"]) + str(buchung["daten"]))

    def test_einschalten_nur_der_gruender(self):
        self.durchlauf()
        for agent in (ARCHITEKT, WAEHLER, PRUEFER):
            with self.als(agent):
                self.nein(planpruefung.einschalten_mensch("gruender", "g"), "nur_gruender_terminal")
        with kern.im_kontext(architekt("vollmacht")):
            self.nein(planpruefung.einschalten_mensch("gruender", "g"), "nur_gruender_terminal")
        self.assertFalse(self.an(), "der gebuchte Probelauf allein schaltet nicht ein")
        self.ok(self.einschalten())

    def test_widerruf_nur_der_gruender_und_steht_in_der_kette(self):
        probe = self.durchlauf()["probe"]
        self.ok(self.einschalten())
        for agent in (ARCHITEKT, PRUEFER):
            with self.als(agent):
                self.nein(planpruefung.probelauf_widerrufen_mensch("gruender", probe, "g"), "nur_gruender_terminal")
        self.assertTrue(self.an())
        with self.als(None):
            self.ok(planpruefung.probelauf_widerrufen_mensch("gruender", probe, "Befund"))
            self.nein(planpruefung.probelauf_widerrufen_mensch("gruender", probe, "Befund"), "probelauf_unbekannt")
        self.assertFalse(self.an())
        self.assertEqual(self.hindernis()[0], "probelauf_fehlt")
        self.assertEqual(self.letzter("planpruefer.probelauf_widerrufen")["daten"]["probe"], probe)
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT widerruf_grund FROM planprobe_buchungen WHERE probe = ?", (probe,)).fetchone()[0], "Befund")


class EchtePlanung(Probe, basis.MitAntrag):
    """Der Probelauf läuft bei ausgeschaltetem Prüfer und wirkt auf keine echte Planung."""

    def setUp(self):
        super().setUp()
        ersatz = mock.patch.object(planpruefung, "eingeschaltet", ECHT_EINGESCHALTET)
        ersatz.start()
        self.addCleanup(ersatz.stop)
        self.probe_vorbereiten()

    def stand(self):
        with kern.lesen() as db:
            return (dict(db.execute("SELECT * FROM planungen WHERE id = ?", (self.p,)).fetchone()),
                    db.execute("SELECT COUNT(*) FROM planpruefungen").fetchone()[0])

    def test_probe_laeuft_echte_planung_bleibt_verweigert(self):
        vorher = self.stand()
        self.assertFalse(self.an())
        self.durchlauf()
        self.assertEqual(self.stand(), vorher)
        antwort = self.nein(self.bericht(self.p, lauf="L-echt"), "planpruefer_ausgeschaltet")
        self.assertNotIn("ursache", antwort.get("daten") or {}, "der Probelauf ist bestanden, nur der Gründer hat nicht eingeschaltet")

    def test_eingeschaltet_nur_mit_dem_geprueften_modell(self):
        """k1 c an einer echten Planung mit echtem Schalter: Lesen und Bericht nur mit dem Modell des Probelaufs, im Lauf und in der Rolle."""
        self.durchlauf()
        self.ok(self.einschalten())
        antwort = self.nein(self.bericht(self.p, lauf="L-wunsch", modell="claude-opus-5-6"), "probelauf_veraltet")
        self.assertEqual(antwort["daten"]["geaendert"], ["modell"])
        self.benennen("a1-autor-2")
        echt = planpruefung._agent_modell
        with mock.patch.object(planpruefung, "_agent_modell", lambda agent: "claude-opus-5-6" if agent == "a1-autor-2" else echt(agent)):
            self.nein(self.bericht(self.p, lauf="L-zweite", agent="a1-autor-2"), "probelauf_veraltet")
        self.ok(self.bericht(self.p, lauf="L-geprueft"))
        self.assertEqual(self.stand()[1], 1)

    def test_ursache_an_der_echten_planung(self):
        antwort = self.nein(self.bericht(self.p, lauf="L-echt"), "planpruefer_ausgeschaltet")
        self.assertEqual(antwort["daten"]["ursache"], "probelauf_fehlt")


if __name__ == "__main__":
    unittest.main()
