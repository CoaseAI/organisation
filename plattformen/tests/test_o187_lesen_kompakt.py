"""O187 (OPL-187): `backlog.lesen` liefert kompakt, den Verlauf nur auf Anfrage und seitenweise, jede Antwort höchstens 40.000 Zeichen."""
import inspect
import json
import pathlib
import re

from hilfe import FirmaTest

import backlog
import kern
import planung
import takt

GRENZE = 40000
BAUM = pathlib.Path(__file__).resolve().parents[2]
KOPF_ZUSATZ = ("einwaende_offen", "meinungen", "teams", "invarianten", "verwerfung", "offen_nach_planung", "ausgang", "abschlusscode")
KOMPAKT_NEU = ("kriterien", "letzter_bericht", "einwaende", "letzte_rueckgabe", "aussenschritte_offen", "messlaeufe_offen", "abschnitte", "hinweis")
TEIL = re.compile(r"\[(\d+)\]|\.([^.\[#]+)|#text(\d+)")


def _setzen(wurzel, schritte, wert):
    """Setzt ein Teil {teil, wert} an seinen Pfad zurück (Umkehrung von `planung._zerlegen`)."""
    if not schritte:
        return wert
    nr, schluessel, text = schritte[0]
    if text is not None:
        return wert if text == "0" else wurzel + wert
    if nr is not None:
        liste, i = (wurzel if isinstance(wurzel, list) else []), int(nr)
        neu = _setzen(liste[i] if i < len(liste) else None, schritte[1:], wert)
        if i < len(liste):
            liste[i] = neu
        else:
            liste.append(neu)
        return liste
    d = wurzel if isinstance(wurzel, dict) else {}
    d[schluessel] = _setzen(d.get(schluessel), schritte[1:], wert)
    return d


def zusammensetzen(eintraege):
    liste = []
    for e in eintraege:
        if isinstance(e, dict) and set(e) == {"teil", "wert"}:
            liste = _setzen(liste, [m.groups() for m in TEIL.finditer(e["teil"])], e["wert"])
        else:
            liste.append(e)
    return liste


def laenge(antwort):
    return max(len(json.dumps(antwort)), len(json.dumps(antwort, ensure_ascii=False)))


class LesenKompakt(FirmaTest):
    def lesen(self, kennung, **kw):
        with self.als("a1-po"):
            return backlog.lesen(kennung, **kw)

    def voll(self, kennung):
        with self.als("a1-po"):
            return self.ok(backlog.lesen_voll(kennung))

    def alle_seiten(self, kennung, abschnitt):
        seiten, nr = [], 1
        while nr:
            seite = self.ok(self.lesen(kennung, abschnitt=abschnitt, seite=nr))
            seiten.append(seite)
            nr = seite["naechste_seite"]
        return seiten

    def gross(self):
        """Eine synthetische Story mit einem Verlauf weit über 50 KB: viele lange Berichte, zuletzt einer, der allein über eine Seite käme."""
        story = self.story_berichtet()
        with kern.transaktion() as db:
            runde = db.execute("SELECT runde FROM eintraege WHERE id = ?", (story,)).fetchone()["runde"]
            for n in range(20):
                db.execute("INSERT INTO berichte VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                           (kern.neue_id(db, "R"), story, runde, "a1-autor-1", "", 1, f"Bericht {n}: " + "ä" * 2600, json.dumps([f"beleg-{n}.txt"]), 0,
                            f"2998-01-01T00:00:{n:02d}+00:00"))
            db.execute("INSERT INTO berichte VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (kern.neue_id(db, "R"), story, runde, "a1-autor-1", "", 1, "Riesig: " + "ü" * 9000, "[]", 0, "2999-01-01T00:00:00+00:00"))
            db.execute("INSERT INTO befunde (id, eintrag, runde, art, kriterium, beleg, text, sicherheit, agent, ts) VALUES (?, ?, ?, 'einwand', 's1', 'b', 't', 0, "
                       "'a1-teamcoach', ?)", (kern.neue_id(db, "BF"), story, runde, kern.jetzt_iso()))
            db.execute("INSERT INTO befunde (id, eintrag, runde, art, kriterium, beleg, text, sicherheit, agent, ts) VALUES (?, ?, ?, 'meinung', '', '', 'm', 0, "
                       "'a1-teamcoach', ?)", (kern.neue_id(db, "BF"), story, runde, kern.jetzt_iso()))
        return story

    # --- k1: kompakte Sicht ---

    def test_s187_k1_kompakte_felder_vorhanden(self):
        story = self.story_berichtet()
        voll, kompakt = self.voll(story), self.ok(self.lesen(story))
        spalten = [k for k in voll if k not in backlog.ABSCHNITTE and k not in KOPF_ZUSATZ and k not in ("kriterien", "vererbte_pruefungen", "nacharbeit")]
        self.assertIn("was", spalten)
        for feld in (*spalten, *KOPF_ZUSATZ):
            self.assertEqual(kompakt[feld], voll[feld], feld)
        for feld in KOMPAKT_NEU:
            self.assertIn(feld, kompakt)
        self.assertEqual(kompakt["kriterien"], voll["kriterien"])
        self.assertEqual(kompakt["letzter_bericht"], voll["berichte"][-1])
        self.assertIsNone(kompakt["letzte_rueckgabe"])
        self.assertEqual(kompakt["hinweis"], backlog.LESEN_HINWEIS)
        self.assertIn("nur auf Anfrage", kompakt["hinweis"])

    def test_s187_k1_verlauf_nicht_in_kompakt(self):
        kompakt = self.ok(self.lesen(self.story_berichtet()))
        self.assertFalse(set(backlog.ABSCHNITTE) & set(kompakt))

    def test_s187_k1_abschnitte_zaehlt_richtig(self):
        story = self.gross()
        voll, kompakt = self.voll(story), self.ok(self.lesen(story))
        self.assertEqual(list(kompakt["abschnitte"]), list(backlog.ABSCHNITTE))
        self.assertEqual(kompakt["abschnitte"], {name: len(voll[name]) for name in backlog.ABSCHNITTE})
        self.assertEqual((kompakt["abschnitte"]["berichte"], kompakt["abschnitte"]["befunde"]), (22, 2))

    def test_s187_k1_offene_einwaende_und_letzte_rueckgabe(self):
        story = self.gross()
        kompakt = self.ok(self.lesen(story))
        self.assertEqual((kompakt["einwaende_offen"], [b["art"] for b in kompakt["einwaende"]], kompakt["meinungen"]), (1, ["einwand"], 1))
        with self.als("a1-po"):
            self.ok(backlog.zurueckgeben(story, "Grund", ursache="bau"))
        voll, kompakt = self.voll(story), self.ok(self.lesen(story))
        self.assertEqual(kompakt["letzte_rueckgabe"], voll["rueckgaben"][-1])
        self.assertEqual(kompakt["letzte_rueckgabe"]["ursache"], "bau")
        self.assertEqual(kompakt["einwaende"], [], "nach der Rückgabe gehört der Einwand zur beendeten Runde")

    def test_s187_k1_aussenschritte_und_messlaeufe_nur_als_zahl_je_zustand(self):
        voll = self.voll(self.story_berichtet())
        voll["aussenschritte"] = [{"id": f"AS-{n}", "status": s} for n, s in enumerate(("anfrage", "abgeschlossen", "anfrage", "in_arbeit", "abgelehnt"))]
        voll["messlaeufe"] = [{"id": f"ML-{n}", "zustand": z} for n, z in enumerate(("gruen", "laeuft", "angefordert", "laeuft"))]
        kompakt = backlog._kompakt(voll)
        self.assertEqual(kompakt["aussenschritte_offen"], {"anfrage": 2, "in_arbeit": 1})
        self.assertEqual(kompakt["messlaeufe_offen"], {"angefordert": 1, "laeuft": 2})
        self.assertEqual((kompakt["abschnitte"]["aussenschritte"], kompakt["abschnitte"]["messlaeufe"]), (5, 4))

    def test_s187_k1_ziel_feature_und_story(self):
        story = self.story_berichtet()
        with self.als("a1-po"):
            feature = self.ok(backlog.lesen(story))["parent"]
            ziel = self.ok(backlog.lesen(feature))["parent"]
        for kennung, ebene in ((ziel, "ziel"), (feature, "feature"), (story, "story")):
            kompakt = self.ok(self.lesen(kennung))
            self.assertEqual(kompakt["ebene"], ebene)
            self.assertLessEqual(laenge(kompakt), GRENZE)
            self.assertFalse(set(backlog.ABSCHNITTE) & set(kompakt), ebene)
            self.assertEqual(set(kompakt["abschnitte"]), set(backlog.ABSCHNITTE), ebene)
        self.assertEqual(self.ok(self.lesen(feature))["abschnitte"]["kinder"], 1)
        self.assertIn("nacharbeit", self.ok(self.lesen(feature)))
        self.assertEqual(self.ok(self.lesen(ziel))["abschnitte"]["kinder"], 1)

    # --- k2: Verlaufsabschnitte ---

    def test_s187_k2_jeder_abschnitt_wie_lesen_voll_genau_eine_seite(self):
        story = self.story_berichtet()
        voll = self.voll(story)
        for name in backlog.ABSCHNITTE:
            seite = self.ok(self.lesen(story, abschnitt=name))
            self.assertEqual({k: seite[k] for k in ("eintrag_id", "abschnitt", "seite", "seiten", "naechste_seite")}, {
                "eintrag_id": story, "abschnitt": name, "seite": 1, "seiten": 1, "naechste_seite": None}, name)
            self.assertEqual(seite["eintraege"], voll[name], name)
        self.assertEqual(len(self.ok(self.lesen(story, abschnitt="berichte", seite=1))["eintraege"]), 1)

    def test_s187_k2_leerer_abschnitt(self):
        story = self.story_bereit()
        seite = self.ok(self.lesen(story, abschnitt="fortsetzungen"))
        self.assertEqual((seite["eintraege"], seite["seite"], seite["seiten"], seite["naechste_seite"]), ([], 1, 1, None))
        self.nein(self.lesen(story, abschnitt="fortsetzungen", seite=2), "seite_ausserhalb")

    def test_s187_k2_weigerung_abschnitt_unbekannt(self):
        story = self.story_bereit()
        antwort = self.nein(self.lesen(story, abschnitt="verlauf"), "abschnitt_unbekannt")
        self.assertEqual(antwort["daten"]["erlaubt"], list(backlog.ABSCHNITTE))
        self.nein(self.lesen(story, abschnitt="kriterien"), "abschnitt_unbekannt")  # kompakt, kein Verlaufsabschnitt
        self.nein(self.lesen(story, abschnitt=["berichte"]), "abschnitt_unbekannt")

    def test_s187_k2_weigerung_seite_ungueltig(self):
        story = self.story_bereit()
        for seite in (-1, True, "2", 1.0):
            self.nein(self.lesen(story, abschnitt="berichte", seite=seite), "seite_ungueltig")
        self.nein(self.lesen(story, seite=1), "seite_ungueltig")  # seite nur mit abschnitt

    def test_s187_k2_weigerung_seite_ausserhalb(self):
        story = self.gross()
        seiten = self.ok(self.lesen(story, abschnitt="berichte"))["seiten"]
        antwort = self.nein(self.lesen(story, abschnitt="berichte", seite=seiten + 1), "seite_ausserhalb")
        self.assertEqual(antwort["daten"]["seiten"], seiten)

    def test_s187_k2_weigerung_eintrag_unbekannt(self):
        self.nein(self.lesen("S-999"), "eintrag_unbekannt")
        self.nein(self.lesen("S-999", abschnitt="berichte"), "eintrag_unbekannt")

    # --- k3: Grenze 40.000 Zeichen ---

    def test_s187_k3_grosse_story_jede_seite_unter_der_grenze_und_vollstaendig(self):
        story = self.gross()
        voll = self.voll(story)
        self.assertGreater(len(json.dumps(voll)), 50000)
        self.assertGreater(len(json.dumps(voll["berichte"], ensure_ascii=False)), 50000)
        seiten = self.alle_seiten(story, "berichte")
        self.assertGreater(len(seiten), 2)
        for seite in seiten:
            self.assertLessEqual(laenge(seite), GRENZE)
        eintraege = [e for s in seiten for e in s["eintraege"]]
        self.assertEqual(zusammensetzen(eintraege), voll["berichte"])
        teile = [e["teil"] for e in eintraege if isinstance(e, dict) and set(e) == {"teil", "wert"}]
        self.assertTrue(teile, "der Bericht über einer Seite kommt in Teilen")
        self.assertTrue(all(t.startswith(f"[{len(voll['berichte']) - 1}].") for t in teile), teile)
        self.assertIn("teil", seiten[0]["hinweis"])

    def test_s187_k3_kompakt_unter_der_grenze_mit_marke(self):
        story = self.gross()
        voll, kompakt = self.voll(story), self.ok(self.lesen(story))
        self.assertLessEqual(laenge(kompakt), GRENZE)
        marke = kompakt["letzter_bericht"]
        self.assertTrue(marke["gekuerzt"])
        self.assertEqual((marke["feld"], marke["abschnitt"]), ("letzter_bericht", "berichte"))
        self.assertEqual(marke["zeichen"], len(json.dumps(voll["berichte"][-1], ensure_ascii=False)))
        self.assertIn("GEKÜRZT", marke["hinweis"])
        self.assertIn("abschnitt berichte", marke["hinweis"])
        self.assertTrue(marke["auszug"].startswith('{"id": '))
        self.assertEqual(kompakt["kriterien"], voll["kriterien"], "nur das zu große Feld wird gekürzt")

    def test_s187_k3_viele_kriterien_gekuerzt_mit_verweis(self):
        story = self.story_bereit()
        with kern.transaktion() as db:
            for n in range(40):
                db.execute("INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, gesetzt_von, ts, pruefung, misst, ort, stufe, messung, "
                           "messzeitpunkt) VALUES (?, ?, 1, ?, 'urteil', 'a1-po', ?, '', '', '', '', '', '')",
                           (story, f"z{n:02d}", "Muss: " + "ß" * 300, kern.jetzt_iso()))
        voll, kompakt = self.voll(story), self.ok(self.lesen(story))
        self.assertGreater(len(json.dumps(voll["kriterien"])), GRENZE)
        self.assertLessEqual(laenge(kompakt), GRENZE)
        self.assertEqual((kompakt["kriterien"]["gekuerzt"], kompakt["kriterien"]["abschnitt"]), (True, "kriterien_historie"))
        self.assertEqual(kompakt["abschnitte"]["kriterien_historie"], 41)
        seiten = self.alle_seiten(story, "kriterien_historie")
        self.assertEqual(zusammensetzen([e for s in seiten for e in s["eintraege"]]), voll["kriterien_historie"])
        self.assertTrue(all(laenge(s) <= GRENZE for s in seiten))

    def test_s187_k3_kleine_story_ungekuerzt(self):
        kompakt = self.ok(self.lesen(self.story_berichtet()))
        self.assertEqual(kompakt["hinweis"], backlog.LESEN_HINWEIS)
        self.assertFalse(any(isinstance(w, dict) and w.get("gekuerzt") is True for w in kompakt.values()))

    # --- k4: lesen_voll ---

    def test_s187_k4_lesen_voll_liefert_den_ganzen_eintrag_ohne_werkzeug(self):
        story = self.story_berichtet()
        voll = self.voll(story)
        self.assertTrue(set(backlog.ABSCHNITTE) <= set(voll))
        self.assertTrue({*KOPF_ZUSATZ, "kriterien", "vererbte_pruefungen"} <= set(voll))
        self.assertFalse(set(KOMPAKT_NEU[1:]) & set(voll), "lesen_voll bleibt das Ergebnis von lesen vor O187")
        self.assertFalse(hasattr(backlog.lesen_voll, "werkzeug"))
        self.assertTrue(hasattr(backlog.lesen, "werkzeug"))
        self.assertNotIn(backlog.lesen_voll, backlog.WERKZEUGE)
        with self.als("a1-po"):
            self.nein(backlog.lesen_voll("S-999"), "eintrag_unbekannt")

    # --- k5: Prompts und Werkzeugtexte ---

    def test_s187_k5_prompts_nennen_den_abschnitt(self):
        alt = re.compile(r"`lesen` unter (" + "|".join(backlog.ABSCHNITTE) + r")\b|\(`lesen`, prueflaeufe\)|\(\{eintrag_id\}, kriterium_antraege\)|liest sie in `lesen`\.")
        for datei in sorted((BAUM / "plattformen").glob("*.py")):
            for nr, zeile in enumerate(datei.read_text(encoding="utf-8").splitlines(), 1):
                self.assertIsNone(alt.search(zeile), f"{datei.name}:{nr}")
        self.assertIn("`lesen` mit abschnitt prueflaeufe", takt._auftrag_am("S-1"))
        self.assertIn("abschnitt prueflaeufe, fachreviews und befunde", takt._auftrag_ut("S-1"))
        norm = (BAUM / "model" / "norms" / "iso27001-2022.yaml").read_text(encoding="utf-8")
        self.assertNotIn("(Felder pruefungen, fachreviews, prueflaeufe)", norm)
        self.assertIn("mit abschnitt pruefungen, fachreviews und prueflaeufe", norm)

    # --- k6: Werkzeugbeschreibung ---

    def test_s187_k6_beschreibung_nennt_abschnitt_seite_und_nur_auf_anfrage(self):
        beschreibung = backlog.lesen.werkzeug["description"]
        for wort in ("`abschnitt`", "`seite`", "nur auf Anfrage", "40.000 Zeichen", *backlog.ABSCHNITTE):
            self.assertIn(wort, beschreibung)
        schema = backlog.lesen.werkzeug["inputSchema"]
        self.assertEqual((schema["properties"]["abschnitt"], schema["properties"]["seite"], schema["required"]),
                         ({"type": "string"}, {"type": "integer"}, ["eintrag_id"]))
        self.assertTrue(backlog.lesen.werkzeug["liest"])

    def test_s187_k3_gleiche_hilfsfunktionen_wie_planung_lesen(self):
        self.assertEqual(planung.ANTWORT_MAX_ZEICHEN, GRENZE)
        self.assertFalse(hasattr(backlog, "_zerlegen") or hasattr(backlog, "_in_seiten"), "nicht kopiert")
        quelle = inspect.getsource(backlog._abschnitt_seite)
        for name in ("planung._zerlegen", "planung._in_seiten", "planung.SEITE_NUTZ_ZEICHEN"):
            self.assertIn(name, quelle)
        self.assertIn("planung._laenge", inspect.getsource(backlog._kompakt))

    # --- k8: Doku ---

    def test_s187_k8_schnittstellen(self):
        """CHANGELOG und OFFEN zu O187 prüft der private Teil dieser Datei."""
        ordner = BAUM / "plattformen"
        schnitt = (ordner / "SCHNITTSTELLEN.md").read_text(encoding="utf-8")
        abschnitt = schnitt[schnitt.index("## O187 "):]
        abschnitt = abschnitt[:abschnitt.index("\n## ", 1)]
        for teil in ("backlog.lesen(eintrag_id, abschnitt=\"\", seite=0)", "lesen_voll", "abschnitt_unbekannt", "seite_ungueltig", "seite_ausserhalb",
                     "letzter_bericht", "letzte_rueckgabe", "abschnitte", "gekuerzt", *backlog.ABSCHNITTE):
            self.assertIn(teil, abschnitt)
        self.assertNotIn("`backlog.lesen` liefert `aussenschritte`", schnitt)
        self.assertNotIn("`backlog.lesen` liefert `messlaeufe`", schnitt)
