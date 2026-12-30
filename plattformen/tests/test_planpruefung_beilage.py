"""S-1677: die Beilage zum Eingabepaket des Planprüfers (`planpruefung.beilage`): Rechte, Testsuiten, Unterlagen und Außenschritte aus Modell und Datenbank,
neben dem Planinhalt, ohne Freitext, Geheimnisse, Konten und Kontaktdaten, über die Seiten aus S-1673. Je Satz der Kriterien ein Test mit Gegenfall."""
import hashlib
import json
import unittest
from unittest import mock

import test_planpruefung_seiten as seiten
import test_s485_rechte as r
import test_s691_kriterien_k6 as k6
from hilfe import schreibe_json

import kern
import planpruefer
import planpruefung
import planung

MARKE = "MARKIERUNG-S1677"
# zusammengesetzt: kein Secret und kein Konto im Quelltext
GEHEIM = "ghp_" + "a1B2c3D4e5" * 3
IBAN = "DE89" + "370400440532013000"
MAIL = "jemand" + "@" + "beispiel.invalid"


class Beilage(r.S485Test):
    def paket(self):
        with kern.lesen() as db:
            return planung.eingabepaket(db, self.p)

    def beilage(self):
        return self.paket()["beilage"]

    def luecken(self, angabe, grund=None, beilage=None):
        return [z for z in (beilage or self.beilage())["luecken"] if z["angabe"] == angabe and grund in (None, z["grund"])]

    def modell(self, aendern):
        pfad = self.home / "laufzeit" / "modell.json"
        daten = json.loads(pfad.read_text(encoding="utf-8"))
        aendern(daten)
        schreibe_json(pfad, daten)

    def agent(self, kennung, **felder):
        self.modell(lambda m: next(a for a in m["agents"] if a["id"] == kennung).update(felder))

    def kriterium(self, schluessel, pruefung, pruefart="test"):
        self.sql("INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, pruefung, stufe, gesetzt_von, ts) VALUES (?, ?, 1, ?, ?, ?, '', "
                 "'a1-po', ?)", self.story, schluessel, f"{MARKE} läuft", pruefart, pruefung, kern.jetzt_iso())

    def schritt_werkzeug(self):
        self.sql("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt) VALUES "
                 "('AS-900', 'werkzeug', ?, ?, ?, 'gruender', '', '[]', '', 'anfrage', 'a1-po', ?)", self.story, f"{MARKE} Zweck", f"{MARKE} Ergebnis",
                 kern.jetzt_iso())


class Angaben(Beilage):
    def test_s1677_a_rechte_der_rollen_mit_arbeit(self):
        beilage = self.beilage()
        zeile = next(z for z in beilage["rechte"] if z["agent"] == "a1-autor-1")
        self.assertEqual((zeile["rolle"], zeile["team"], zeile["profil"]), ("T-UT", "A1", "umsetzung_text"))
        self.assertIn("delegate.task.claim", zeile["autonom"])
        self.assertEqual(zeile["tabu"], ["qa.holdout.read"])
        self.assertIn(self.story, zeile["bezug"])
        self.assertIn("umsetzung_text", [p["profil"] for p in beilage["werkzeugprofile"]])
        self.assertNotIn("q1-po", [z["agent"] for z in beilage["rechte"]], "ein Team ohne Arbeit im Plan fehlt")

    def test_s1677_a_gegenfall_fehlende_angabe_steht_als_luecke(self):
        self.assertEqual(self.luecken("rechte", "blueprint_fehlt"), [])
        self.agent("a1-autor-2", blueprint="gibt-es-nicht@1")
        luecke, = self.luecken("rechte", "blueprint_fehlt")
        self.assertEqual(luecke["agent"], "a1-autor-2")
        self.assertIn(self.story, luecke["bezug"])

    def zeile(self, beilage, agent="a1-autor-2"):
        return next(z for z in beilage["rechte"] if z["agent"] == agent)

    def rechte_luecken(self, beilage):
        return sorted(z["grund"] for z in self.luecken("rechte", beilage=beilage) if z.get("agent") == "a1-autor-2")

    def test_s1783_k1_ohne_blueprint_mit_profil_rechte_mit_herkunft(self):
        vorher = self.paket()
        self.agent("a1-autor-2", blueprint="", werkzeuge="umsetzung_code", rechte=["recht.eigen", GEHEIM])
        nachher = self.paket()
        beilage = nachher["beilage"]
        zeile = self.zeile(beilage)
        self.assertEqual((zeile["profil"], zeile["zusatzrechte"], zeile["tabu"]), ("umsetzung_code", ["recht.eigen"], ["qa.holdout.read"]))
        self.assertEqual((zeile["autonom"], zeile["freigabe"]), (None, None), "nicht festgelegt, nie geprüft leer")
        self.assertEqual(zeile["herkunft"], {"blueprint": "keiner_genannt", "profil": "agent.werkzeuge", "zusatzrechte": "agent.rechte",
                                             "tabu": "policies.unvereinbarkeiten über agent.chain_link"})
        self.assertEqual(self.rechte_luecken(beilage), [], "keine Lücke wegen des fehlenden Blueprints")
        luecke, = self.luecken("rechte", "wert_zurueckgehalten", beilage)  # nennt keinen Agenten, nur den Bezug
        self.assertIn(self.story, luecke["bezug"])
        self.assertIn("umsetzung_code",[p["profil"] for p in beilage["werkzeugprofile"]])
        self.assertNotIn(GEHEIM, json.dumps(beilage))
        self.assertEqual((nachher["planinhalt"], nachher["plan_hash"]), (vorher["planinhalt"], vorher["plan_hash"]))

    def test_s1783_k1_ohne_verbot_aus_den_unvereinbarkeiten_bleibt_tabu_offen(self):
        self.agent("a1-autor-2", blueprint="", werkzeuge="umsetzung_code", chain_link="K99")
        zeile = self.zeile(self.beilage())
        self.assertIsNone(zeile["tabu"])
        self.assertNotIn("tabu", zeile["herkunft"])

    def test_s1783_k1_gegenfall_ohne_blueprint_und_gueltiges_profil_ist_luecke(self):
        for profil in ("", "gibt-es-nicht"):
            with self.subTest(profil=profil):
                self.agent("a1-autor-2", blueprint="", werkzeuge=profil)
                beilage = self.beilage()
                self.assertEqual(self.rechte_luecken(beilage), ["blueprint_fehlt", "werkzeugprofil_fehlt"])
                zeile = self.zeile(beilage)
                self.assertNotIn("herkunft", zeile)
                self.assertEqual((zeile["autonom"], zeile["freigabe"], zeile["tabu"]), (None, None, None))

    def test_s1783_k2_genannter_fehlender_blueprint_bleibt_luecke_trotz_profil(self):
        self.agent("a1-autor-2", blueprint="gibt-es-nicht@1", werkzeuge="umsetzung_code")
        beilage = self.beilage()
        self.assertEqual(self.rechte_luecken(beilage), ["blueprint_fehlt"])
        zeile = self.zeile(beilage)
        self.assertNotIn("herkunft", zeile)
        self.assertEqual((zeile["autonom"], zeile["freigabe"], zeile["tabu"]), (None, None, None))

    def test_s1783_k2_gegenfall_vorhandener_blueprint_ohne_luecke(self):
        self.agent("a1-autor-2", werkzeuge="umsetzung_code")
        beilage = self.beilage()
        self.assertEqual(self.rechte_luecken(beilage), [])
        zeile = self.zeile(beilage)
        self.assertNotIn("herkunft", zeile)
        self.assertEqual(zeile["tabu"], ["qa.holdout.read"])

    def test_s1677_b_genannte_suite_ist_beschrieben(self):
        self.kriterium("t1", "unittest")
        suite, = [s for s in self.beilage()["testsuiten"] if s["suite"] == "unittest"]
        self.assertEqual(suite["befehl"][:3], ["python3", "-m", "unittest"])
        self.assertEqual(suite["art"], "test")
        self.assertIn(f"{self.story}:t1", suite["bezug"])
        self.assertEqual(self.luecken("testsuite", "suite_unbekannt"), [])

    def test_s1677_b_gegenfall_unbekannte_suite_ist_luecke(self):
        self.kriterium("t1", "gibt-es-nicht@tests/test_x.py")
        luecke, = self.luecken("testsuite", "suite_unbekannt")
        self.assertEqual((luecke["name"], luecke["bezug"]), ("gibt-es-nicht", [f"{self.story}:t1"]))
        self.assertNotIn("gibt-es-nicht", [s["suite"] for s in self.beilage()["testsuiten"]])

    def test_s1677_c_vorhandene_unterlagen_als_kennung_oder_pfad(self):
        (self.home / "docs").mkdir(exist_ok=True)
        (self.home / "docs" / "plan.md").write_text("x", encoding="utf-8")
        self.sql("UPDATE eintraege SET braucht = ? WHERE id = ?", f"{self.alt} und docs/plan.md.", self.story)
        werte = {z.get("pfad") or z.get("kennung"): z["bezug"] for z in self.beilage()["unterlagen"]}
        self.assertEqual((werte["docs/plan.md"], werte[self.alt]), ([self.story], [self.story]))
        self.assertEqual(self.luecken("unterlage", "nicht_vorhanden"), [])

    def test_s1677_c_gegenfall_nicht_vorhandene_ist_luecke(self):
        self.sql("UPDATE eintraege SET braucht = 'S-999 und docs/fehlt.md, ../aussen/x.md, /etc/passwd.md' WHERE id = ?", self.story)
        beilage = self.beilage()
        fehlt = {z.get("pfad") or z.get("kennung"): z["bezug"] for z in self.luecken("unterlage", "nicht_vorhanden", beilage)}
        self.assertEqual(fehlt, {"S-999": [self.story], "docs/fehlt.md": [self.story]})
        self.assertNotIn("passwd", json.dumps(beilage))
        self.assertNotIn("aussen/x.md", json.dumps(beilage))

    def blueprint(self, agent, aendern):
        """Ändert den Blueprint, den `agent` nutzt."""
        def im_modell(m):
            kennung = next(a for a in m["agents"] if a["id"] == agent)["blueprint"].split("@")[0]
            aendern(m["blueprints"][kennung] if isinstance(m["blueprints"], dict) else next(b for b in m["blueprints"] if b["id"] == kennung))
        self.modell(im_modell)

    def test_s1677_a_rechteklasse_freigabe_steht_in_der_beilage(self):
        self.blueprint("a1-autor-1", lambda b: b.update(freigabe=["merge.main.request"]))
        zeile = next(z for z in self.beilage()["rechte"] if z["agent"] == "a1-autor-1")
        self.assertEqual(zeile["freigabe"], ["merge.main.request"])
        self.assertEqual(self.luecken("rechte", "rechteklasse_fehlt"), [])

    def test_s1677_a_gegenfall_fehlende_rechteklasse_ist_luecke(self):
        self.blueprint("a1-autor-1", lambda b: b.pop("freigabe", None))
        luecken = self.luecken("rechte", "rechteklasse_fehlt")
        self.assertIn(("a1-autor-1", "freigabe"), [(z["agent"], z["klasse"]) for z in luecken])
        self.assertEqual({z["klasse"] for z in luecken}, {"freigabe"})

    def unterlagen(self, braucht):
        self.sql("UPDATE eintraege SET braucht = ? WHERE id = ?", braucht, self.story)
        return self.beilage()

    def test_s1677_c_dateiname_ohne_ordner_ist_unterlage_oder_luecke(self):
        (self.home / "README.md").write_text("x", encoding="utf-8")
        beilage = self.unterlagen("README.md und FEHLT.md, z.B. Stand 0.19.33.")
        self.assertIn("README.md", [z.get("pfad") for z in beilage["unterlagen"]])
        fehlt = self.luecken("unterlage", "ohne_ordner_nicht_gefunden", beilage)
        self.assertEqual([(z["pfad"], z["bezug"]) for z in fehlt], [("FEHLT.md", [self.story])])
        self.assertNotIn("0.19.33", json.dumps(beilage))

    def test_s1677_c_absoluter_pfad_ist_luecke_ohne_wert(self):
        for wert in ("/etc/hosts", "~/notizen/plan.md", "/geheimplan.md", "C:\\ablage\\plan.md"):
            with self.subTest(wert=wert):
                beilage = self.unterlagen(f"Liste ({wert})")
                luecke, = self.luecken("unterlage", "absoluter_pfad", beilage)
                self.assertEqual(luecke, {"angabe": "unterlage", "grund": "absoluter_pfad", "bezug": [self.story]})
                for teil in ("hosts", "notizen", "geheimplan", "ablage"):
                    self.assertNotIn(teil, json.dumps(beilage))
        self.assertEqual(self.luecken("unterlage", "absoluter_pfad", self.unterlagen("docs/plan.md und/oder https://beispiel.invalid/x")), [])

    def test_s1677_c_kennungen_anderer_art_aufgeloest_oder_luecke(self):
        self.sql("INSERT INTO befunde (id, eintrag, runde, art, kriterium, beleg, text, sicherheit, agent, ts) VALUES ('BF-342', ?, 1, 'meinung', '', '', ?, 0, "
                 "'a1-po', ?)", self.story, f"{MARKE} Befund", kern.jetzt_iso())
        beilage = self.unterlagen("BF-342, BF-999 und QQ-7")
        self.assertIn("BF-342", [z.get("kennung") for z in beilage["unterlagen"]])
        self.assertEqual([z["kennung"] for z in self.luecken("unterlage", "nicht_vorhanden", beilage)], ["BF-999"])
        self.assertEqual([z["praefix"] for z in self.luecken("unterlage", "art_nicht_aufgeloest", beilage)], ["QQ"])
        self.assertNotIn("QQ-7", json.dumps(beilage))
        self.assertNotIn(MARKE, json.dumps(beilage))

    def nicht_aufgeloest(self, beilage):
        return sorted((z["feld"], z["nr"], b) for z in self.luecken("unterlage", "angabe_nicht_aufgeloest", beilage) for b in z["bezug"])

    def test_s1677_c_jede_nicht_aufloesbare_angabe_ist_eine_luecke(self):
        beilage = self.unterlagen(f"Makefile, src/, Umsatz.xlsx, S-998/S-999, {MARKE} Prosa")
        self.assertEqual(self.nicht_aufgeloest(beilage), [("braucht", nr, self.story) for nr in range(1, 6)])
        for wert in ("Makefile", "src/", "Umsatz", "S-998", MARKE):
            self.assertNotIn(wert, json.dumps(beilage))
        self.sql("UPDATE eintraege SET braucht = 'keine', eingang = ? WHERE id = ?", f"{self.alt}; irgendwas", self.story)
        self.assertEqual(self.nicht_aufgeloest(self.beilage()), [("eingang", 2, self.story)])

    def test_s1677_c_gegenfall_vorhandene_angaben_ohne_luecke(self):
        (self.home / "src").mkdir()
        (self.home / "Makefile").write_text("x", encoding="utf-8")
        beilage = self.unterlagen(f"Makefile, src/, {self.alt}, docs/fehlt.md, tests/test_x.py::test_y")
        self.assertEqual(self.nicht_aufgeloest(beilage), [])
        werte = [z.get("pfad") for z in beilage["unterlagen"]]
        self.assertIn("Makefile", werte)
        self.assertIn("src/", werte)

    def test_s1677_c_pfad_mit_produktname_wird_im_produkt_gefunden(self):
        produkt = "beispielprodukt"
        self.modell(lambda m: next(t for t in m["teams"] if t["id"] == "A1").update(produkte=[produkt]))
        (self.home / "produkte" / produkt).mkdir(parents=True)
        (self.home / "produkte" / produkt / "README.md").write_text("x", encoding="utf-8")
        beilage = self.unterlagen(f"{produkt}/README.md, {produkt}/FEHLT.md")
        self.assertIn(f"{produkt}/README.md", [z.get("pfad") for z in beilage["unterlagen"]])
        self.assertEqual([z["pfad"] for z in self.luecken("unterlage", "nicht_vorhanden", beilage)], [f"{produkt}/FEHLT.md"])

    def test_s1677_c_adhoc_kennung_wird_in_ihrer_tabelle_gesucht(self):
        self.sql("INSERT INTO adhoc (id, erwartet, empfaenger, blockiert) VALUES ('AH-5', 'x', 'a1-po', ?)", self.story)
        beilage = self.unterlagen("AH-5 und AH-6")
        self.assertIn("AH-5", [z.get("kennung") for z in beilage["unterlagen"]])
        self.assertEqual([z["kennung"] for z in self.luecken("unterlage", "nicht_vorhanden", beilage)], ["AH-6"])

    def test_s1677_d_aussenschritt_ohne_freitext_mit_luecke(self):
        self.schritt_werkzeug()
        beilage = self.beilage()
        self.assertEqual(beilage["aussenschritte"], [{"id": "AS-900", "art": "werkzeug", "bezug": self.story, "bediener": "gruender"}])
        luecke, = self.luecken("aussenschritt_grund", "freitext_weggelassen", beilage)
        self.assertEqual((luecke["aussenschritt"], luecke["bezug"]), ("AS-900", [self.story]))
        self.assertNotIn(MARKE, json.dumps(beilage))

    def test_s1677_d_gegenfall_ohne_aussenschritt_nichts_weggelassen(self):
        beilage = self.beilage()
        self.assertEqual(beilage["aussenschritte"], [])
        self.assertEqual(self.luecken("aussenschritt_grund", "freitext_weggelassen", beilage), [])
        self.assertIn(self.story, self.luecken("aussenschritt_grund", "nichts_genannt", beilage)[0]["bezug"])


class Aussenschritt(Beilage):
    """S-1785: Fälligkeit und Bediener je Außenschritt."""

    def schritt(self, faellig="2027-01-15T12:00:00+00:00", bediener="gruender"):
        """AS-900 mit diesen Angaben; `faellig=None` heißt ohne Zeile in `aussenschritt_angaben` (Bestand vor S-496)."""
        self.sql("DELETE FROM aussenschritte WHERE id = 'AS-900'")
        self.sql("DELETE FROM aussenschritt_angaben WHERE aussenschritt = 'AS-900'")
        self.schritt_werkzeug()
        self.sql("UPDATE aussenschritte SET bediener = ? WHERE id = 'AS-900'", bediener)
        if faellig is not None:
            self.sql("INSERT INTO aussenschritt_angaben (aussenschritt, faellig, ablauf, rueckzug, ergebnis_typ) VALUES ('AS-900', ?, 'wecken', 'keiner', "
                     "'befund')", faellig)

    def ergebnis(self):
        beilage = self.beilage()
        schritt, = beilage["aussenschritte"]
        luecken = sorted((z["angabe"], z["grund"], z["aussenschritt"], tuple(z["bezug"])) for z in beilage["luecken"]
                         if z["angabe"] in ("aussenschritt_faellig", "aussenschritt_bediener"))
        return beilage, schritt, luecken

    def test_s1785_k1_faelligkeit_und_bediener_genau_wie_gespeichert(self):
        for faellig in ("2027-01-15", "2027-01-15T12:00:00+00:00", "2027-01-15T12:00:00.123456+01:00", "2027-01-15T12:00Z"):
            for bediener in ("gruender", "unternehmensarchitekt"):
                with self.subTest(faellig=faellig, bediener=bediener):
                    self.schritt(faellig, bediener)
                    _, schritt, luecken = self.ergebnis()
                    self.assertEqual((schritt["faellig"], schritt["bediener"]), (faellig, bediener))
                    self.assertEqual(luecken, [])

    def test_s1785_k1_gegenfall_fehlende_oder_ungueltige_angabe_ist_luecke(self):
        faelle = [("faellig", None, "fehlt"), ("faellig", "", "fehlt"), ("bediener", "", "fehlt")]
        faelle += [("faellig", w, "ungueltig") for w in (f"{MARKE} morgen", "PL-7/E1", "2027-02-30", "20270115", "2027-01-15 12:00",
                                                         f"2027-01-15 {MARKE}", "2027-01-15\n")]
        faelle += [("bediener", w, "ungueltig") for w in (f"{MARKE} jemand", "sparring", "a1-po", "Gruender")]
        for feld, wert, grund in faelle:
            with self.subTest(feld=feld, wert=wert):
                self.schritt(**{feld: wert})
                beilage, schritt, luecken = self.ergebnis()
                self.assertNotIn(feld, schritt, "kein leerer und kein übernommener Wert")
                self.assertEqual(luecken, [(f"aussenschritt_{feld}", grund, "AS-900", (self.story,))])
                self.assertIn("bediener" if feld == "faellig" else "faellig", schritt, "die andere Angabe bleibt")
                self.assertNotIn(MARKE, json.dumps(beilage))

    def test_s1785_k1_architekt_nur_bei_seinen_arten(self):
        for art, gueltig in (("werkzeug", True), ("review", True), ("probe", True), ("go", False), ("messung", False), ("sonstiges", False)):
            with self.subTest(art=art):
                self.schritt(bediener="unternehmensarchitekt")
                self.sql("UPDATE aussenschritte SET art = ? WHERE id = 'AS-900'", art)
                _, schritt, luecken = self.ergebnis()
                self.assertEqual(schritt.get("bediener"), "unternehmensarchitekt" if gueltig else None)
                self.assertEqual([z[:2] for z in luecken], [] if gueltig else [("aussenschritt_bediener", "ungueltig")])

    def test_s1785_k1_planmarke_am_schritt_ist_keine_faelligkeit(self):
        self.schritt(faellig=None)
        self.sql("UPDATE aussenschritte SET faellig = '2027-01-15' WHERE id = 'AS-900'")
        _, schritt, luecken = self.ergebnis()
        self.assertNotIn("faellig", schritt)
        self.assertEqual([z[:2] for z in luecken], [("aussenschritt_faellig", "fehlt")])

    def test_s1785_k2_freitext_bleibt_draussen(self):
        self.schritt()
        beilage, _, _ = self.ergebnis()
        self.assertNotIn(MARKE, json.dumps(self.paket()))
        luecke, = self.luecken("aussenschritt_grund", "freitext_weggelassen", beilage)
        self.assertEqual((luecke["aussenschritt"], luecke["bezug"]), ("AS-900", [self.story]))

    def test_s1785_k2_gegenfall_feste_angaben_desselben_schritts_stehen_im_paket(self):
        self.schritt()
        self.assertEqual(self.paket()["beilage"]["aussenschritte"], [{"id": "AS-900", "art": "werkzeug", "bezug": self.story,
                                                                       "faellig": "2027-01-15T12:00:00+00:00", "bediener": "gruender"}])

    def test_s1785_k3_checkliste_und_pruefauftrag_unveraendert(self):
        """Gegenfall: Jede Änderung an der Datei (Auftragstext und Checkliste) oder am Wecktext macht den Test rot."""
        self.assertEqual(hashlib.sha256(planpruefer.CHECKLISTE_DATEI.read_bytes()).hexdigest(),
                         "234f70800e8242f33002a5af34d29c07f419beca5fded470d345bd25c23513f0")
        self.assertEqual(
            planpruefung._auftrag_text("PL-1", "abc"),
            "Planung PL-1: Der Planantrag wartet auf deinen Bericht als Planprüfer (Prüfauftrag zum Plan-Hash abc). Lies Auftrag, Checkliste "
            "und Eingabepaket mit `planpruefung_lesen` (planung_id PL-1). Gib deinen Bericht mit `pruefung_abgeben` ab: planung_id, eingabe_sha256 aus "
            "`planpruefung_lesen` und ergebnis {planung, plan_hash, urteil, befunde}, je Befund regel, kennung, text, schwere und zitat aus dem Paket. Gibt das "
            "Paket eine Frage nicht her, trägt der Befund dazu das Feld nicht_pruefbar: true, nicht nur einen Freitext. Einmal je "
            "Plan-Hash und Eingabepaket; du lehnst nichts ab und erteilst nichts.")

    def test_s1785_k3_planinhalt_und_plan_hash_unveraendert(self):
        self.schritt()
        vorher = self.paket()
        self.schritt("2027-03-01", "unternehmensarchitekt")
        nachher = self.paket()
        self.assertNotEqual(nachher["beilage"], vorher["beilage"])
        self.assertEqual((nachher["planinhalt"], nachher["plan_hash"]), (vorher["planinhalt"], vorher["plan_hash"]))
        self.assertEqual(nachher["plan_hash"], planung._sha256_kanonisch(nachher["planinhalt"]))
        for wort in ("2027-03-01", "bediener"):
            self.assertNotIn(wort, json.dumps(nachher["planinhalt"]))

    def test_s1785_k3_gegenfall_geaenderter_plan_aendert_den_hash(self):
        vorher = self.paket()
        self.kriterium("t9", "unittest")
        nachher = self.paket()
        self.assertNotEqual(nachher["planinhalt"], vorher["planinhalt"])
        self.assertNotEqual(nachher["plan_hash"], vorher["plan_hash"])


class Trennung(Beilage):
    def test_s1677_k2_planinhalt_und_plan_hash_mit_und_ohne_beilage_gleich(self):
        mit = self.paket()
        with mock.patch.object(planpruefung, "beilage", lambda *a: {"version": 0}):
            ohne = self.paket()
        self.assertEqual((mit["planinhalt"], mit["plan_hash"]), (ohne["planinhalt"], ohne["plan_hash"]))
        self.assertEqual(mit["plan_hash"], planung._sha256_kanonisch(mit["planinhalt"]))
        self.assertNotIn("beilage", mit["planinhalt"])

    def test_s1677_k2_gegenfall_geaenderte_beilage_aendert_eingabe_und_der_alte_bericht_gilt_nicht(self):
        self.ein()
        plan_hash, alt = self.eingabe()
        self.assertEqual(self.eingabe(), (plan_hash, alt), "ohne Änderung derselbe Wert")
        self.agent("a1-autor-2", rechte=["neues.recht"])
        neu_hash, neu = self.eingabe()
        self.assertEqual(neu_hash, plan_hash)
        self.assertNotEqual(neu, alt)
        self.lesen_alles()
        self.nein(self.abgeben(eingabe=alt), "pruefung_eingabe_abweichend")
        self.assertEqual(self.berichte(), 0)
        self.ok(self.abgeben(eingabe=neu))


class Kriterienantrag(k6.Aufbau):
    def test_s1677_k2_beim_kriterienantrag_gilt_der_alte_wert_nicht(self):
        self.einschalten()
        antrag = self.beantragt()["id"]
        paket = self.stand(antrag)["paket"]
        self.assertIn("beilage", paket)
        alt = planpruefer.eingabe_sha256(paket)
        ergebnis = {"planung": self.p, "plan_hash": paket["plan_hash"], "urteil": "bestanden", "befunde": []}
        with mock.patch.object(planpruefung, "beilage", lambda *a: {"version": 0}):
            with self.als(r.PRUEFER):
                self.nein(planpruefung.pruefung_kriterium_abgeben(antrag, alt, ergebnis), "pruefung_eingabe_abweichend")
        with self.als(r.PRUEFER):
            self.ok(planpruefung.pruefung_kriterium_abgeben(antrag, alt, ergebnis))


class OhneFreitext(Beilage):
    def test_s1677_k3_kein_teamtext(self):
        self.kriterium("t1", "unittest")
        self.schritt_werkzeug()
        self.sql("UPDATE eintraege SET was = ?, braucht = ?, erzeugt = ?, voraussetzungen = ? WHERE id = ?", f"{MARKE} was",
                 f"{MARKE} braucht {self.alt}", f"{MARKE} erzeugt", f"{MARKE} Voraussetzung", self.story)
        beilage = self.beilage()
        self.assertNotIn(MARKE, json.dumps(beilage))
        self.assertIn(self.alt, [z.get("kennung") for z in beilage["unterlagen"]], "die übrigen Angaben erscheinen")
        self.assertIn("unittest", [s["suite"] for s in beilage["testsuiten"]])
        self.assertIn("AS-900", [s["id"] for s in beilage["aussenschritte"]])

    def test_s1677_k3_keine_geheimnisse_konten_und_mailadressen(self):
        self.agent("a1-autor-2", rechte=[GEHEIM, IBAN, MAIL, "bleibt.da"])

        def befehl(m):
            next(e for e in m["platforms"]["pruefungen"] if e["id"] == "unittest")["befehl"] = ["python3", "-m", "unittest", MAIL, GEHEIM, IBAN]
        self.modell(befehl)
        self.kriterium("t1", "unittest")
        self.kriterium("t2", GEHEIM)
        self.sql("UPDATE eintraege SET braucht = ? WHERE id = ?", f"konten/{IBAN}.md docs/{GEHEIM}.md {MAIL}", self.story)
        beilage = self.beilage()
        text = json.dumps(beilage)
        for wert in (GEHEIM, IBAN, MAIL, "beispiel.invalid"):
            self.assertNotIn(wert, text)
        self.assertIn("bleibt.da", next(z for z in beilage["rechte"] if z["agent"] == "a1-autor-2")["zusatzrechte"])
        self.assertTrue(self.luecken("rechte", "wert_zurueckgehalten", beilage))
        self.assertTrue(self.luecken("testsuite", "wert_zurueckgehalten", beilage))
        self.assertTrue(self.luecken("unterlage", "wert_zurueckgehalten", beilage))


class KontoNachUnterstrich(Beilage):
    def test_s1677_k3_konto_und_rufnummer_nach_unterstrich(self):
        rufnummer = "0171" + " 1234567"
        werte = [f"konto_{IBAN}", f"{IBAN}_alt", f"tel_{rufnummer}"]
        for wert in werte:
            with self.subTest(wert=wert):
                self.assertFalse(planpruefung._klar(wert))
        self.assertTrue(planpruefung._klar("stand_2026"), "Gegenfall: ein Unterstrich allein hält nichts zurück")
        self.sql("UPDATE eintraege SET braucht = ? WHERE id = ?", f"docs/konto_{IBAN}.md und auszug_{IBAN}.md", self.story)
        beilage = self.beilage()
        self.assertNotIn(IBAN, json.dumps(beilage))
        self.assertTrue(self.luecken("unterlage", "wert_zurueckgehalten", beilage))

    def test_s1677_k3_kleine_iban_rufnummer_am_stueck_und_lange_kennung(self):
        konto = "532013" + "000"
        klein, nummer = IBAN.lower(), "0171" + "1234567"
        for wert in (klein, f"konto_{klein}.md", nummer, f"tel_{nummer}"):
            with self.subTest(wert=wert):
                self.assertFalse(planpruefung._klar(wert))
        for wert in ("stand_20260101", "version 0.19.33", "docs/plan.md"):
            with self.subTest(gegenfall=wert):
                self.assertTrue(planpruefung._klar(wert))
        self.sql("UPDATE eintraege SET braucht = ?, voraussetzungen = ? WHERE id = ?", f"KTO-{konto}, docs/{klein}.md", f"S-{konto}, {nummer}", self.story)
        beilage = self.beilage()
        text = json.dumps(beilage)
        for wert in (konto, klein, nummer):
            self.assertNotIn(wert, text)
        self.assertEqual(sorted(z["praefix"] for z in self.luecken("unterlage", "art_nicht_aufgeloest", beilage)), ["KTO", "S"])


class UeberSeiten(Beilage):
    def setUp(self):
        super().setUp()
        self.ein()

    def test_s1677_lesen_widerruf(self):
        """Widerrufstest (k11-widerruf, S-1677): Nach dem Ausschalten durch den Gründer gibt das Lesen keine Beilage mehr aus."""
        self.assertIn("beilage", self.ok(self.lesen())["paket"])
        self.aus()
        antwort = self.lesen(lauf="L-danach")
        self.nein(antwort, planpruefung.WERKZEUG_AUS)
        text = kern.antwort_text(antwort)
        for wort in ("beilage", "werkzeugprofile", "testsuiten"):
            self.assertNotIn(wort, text)

    def gross(self):
        self.agent("a1-autor-2", rechte=[f"recht.nummer.{n:05d}" for n in range(6000)])

    def test_s1677_k4_alle_seiten_ergeben_paket_und_beilage(self):
        self.gross()
        erste = self.lesen()
        self.ok(erste)
        anzahl = erste["daten"]["seiten"]
        self.assertGreater(anzahl, 2)
        antworten = [erste] + [self.lesen(seite=n) for n in range(2, anzahl + 1)]
        for antwort in antworten:
            self.assertLessEqual(len(kern.antwort_text(antwort)), seiten.GRENZE)
        ganz = seiten.zusammensetzen([t for a in antworten for t in a["daten"]["teile"]])
        self.assertEqual(ganz["paket"], self.paket())
        self.assertIn("recht.nummer.05999", json.dumps(ganz["paket"]["beilage"]))

    def test_s1677_k4_gegenfall_abgeben_erst_nach_allen_seiten(self):
        self.gross()
        anzahl = self.ok(self.lesen())["seiten"]
        antwort = self.abgeben()
        self.nein(antwort, "seiten_ungelesen")
        self.assertEqual(antwort["daten"]["fehlende_seiten"], list(range(2, anzahl + 1)))
        self.lesen_alles()
        self.ok(self.abgeben())

    def fehlend(self, paket):
        """Die (Angabe, Bezug) des Plans, zu denen das Gelesene weder die Angabe noch eine Lücke hat."""
        beilage = paket["beilage"]
        inhalt = paket["planinhalt"]
        plan = {z["id"] for z in (*inhalt["features"], *inhalt["stories"])} | {z["eintrag"] for z in inhalt["kriterien"]}
        daten = {"rechte": beilage["rechte"], "testsuite": beilage["testsuiten"], "unterlage": beilage["unterlagen"], "aussenschritt_grund": []}
        offen = []
        for angabe in planpruefung.ANGABEN:
            belegt = {b.partition(":")[0] for z in (*daten[angabe], *(l for l in beilage["luecken"] if l["angabe"] == angabe)) for b in z["bezug"]}
            offen += [(angabe, b) for b in sorted(plan - belegt)]
        return offen

    def test_s1677_k4_je_bezug_angabe_oder_luecke(self):
        paket = self.ok(self.lesen())["paket"]
        self.assertEqual(self.fehlend(paket), [])
        paket["beilage"]["luecken"] = []
        self.assertTrue(self.fehlend(paket), "Gegenfall: ohne die Lücken fehlte je Bezug etwas")


if __name__ == "__main__":
    unittest.main()
