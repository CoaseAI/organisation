"""Z-39 B-k2: Kanten und Korrekturwege. Je Story eine Klasse, jede mit Negativfall: S-504 (ON-k3, R-13: Pflichtfeld eingang, story_schneiden), S-505 (G-3: die
späte Kante hält an), S-506 (H-6: aendert, braucht und erzeugt gegen den tatsächlichen Eingriff).
Die Messregel der Karten S-509 bis S-511 wählt diese Datei; sie lädt deren Testklassen, damit die Teilmessung sie ausführt."""
from datetime import timedelta
from unittest import mock

import test_einarbeiten  # als Modul, damit dessen Testklassen hier nicht noch einmal laufen
import test_fachreview
from hilfe import FirmaTest
from test_b_k2_impuls import ImpulsNachDemZiehen, ImpulsNachErteilungDurchGruender, ImpulsVorDemZiehen  # noqa: F401  S-509
from test_b_k2_neuschnitt import Schaetzung, Uebernahme  # noqa: F401  S-511
from test_b_k2_status_bereit import FelderBereit, FelderBereitPlanlinter, KriteriumOben  # noqa: F401  S-507, S-508
from test_b_k2_verwerfen import GezogenOhneVerworfene, Verwerfen  # noqa: F401  S-510
from test_launcher import LauferTest
from test_prueflauf import PRODUKT, PrueflaufTest

import ablaufgraph
import aussen
import backlog
import eingriff
import fachreview
import integration
import is_alive
import kern
import launcher
import mergequeue
import messlauf
import planung
import profile
import rahmen
import takt
import vergabe


class KantenTest(FirmaTest):
    def zeile(self, sid):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (sid,)).fetchone())

    def sql(self, befehl, *werte):
        with kern.transaktion() as db:
            db.execute(befehl, werte)

    def kanten(self, sid):
        with kern.lesen() as db:
            return planung._kanten(db, sid)

    def teilen(self, *paare, mit="a1-po"):
        """Kanten story → vorgaengerin."""
        with self.als(mit):
            for story, vor in paare:
                self.ok(planung.story_vorgaenger_setzen(story, vor))


def feature_kante(test, story):
    """Angenommene Abhängigkeit des Features der Story von einem neuen, offenen Feature; liefert dessen Kennung."""
    feature = test.zeile(story)["parent"]
    with kern.transaktion() as db:
        neu = kern.neue_id(db, "F")
        db.execute("INSERT INTO eintraege (id, ebene, parent, was, fuer_wen, wozu, konsequenz, qualitaet, status, einheit, etappe, ersteller, erstellt, geaendert) "
                   "VALUES (?, 'feature', ?, 'w', 'f', 'w', 'k', 'q', 'bereit', 'A', '1', 'x', ?, ?)", (neu, test.zeile(feature)["parent"], kern.jetzt_iso(), kern.jetzt_iso()))
        db.execute("INSERT INTO abhaengigkeiten (id, planung, von_feature, auf_feature, grund, status, angefragt_von, erstellt) "
                   "VALUES ('AB-T1', ?, ?, ?, 'x', 'angenommen', 'einheit-a-po', ?)", (planung.planung_von(db, story)["id"], feature, neu, kern.jetzt_iso()))
    return neu


# --- S-504: Pflichtfeld eingang --------------------------------------------------------

class Eingang(KantenTest):
    def setUp(self):
        super().setUp()
        self.feature = self.feature_bereit()
        self.p = self.phase_teams(self.feature)
        self.vor = self.story_entwurf(self.feature)

    def anlegen(self, was="Story", wozu="Nutzen", agent="a1-autor-1", **felder):
        with self.als(agent):
            return backlog.eintrag_anlegen("story", was, "Nutzer", wozu, "Lücke", "hoch", parent=self.feature, **felder)

    def test_leer_und_keine_gehen_ohne_kennung_im_text(self):
        for felder in ({}, {"eingang": "keine"}, {"eingang": " "}):
            self.ok(self.anlegen(**felder))

    def test_negativ_kennung_im_text_ohne_eingang(self):
        for text in ({"was": f"baut auf {self.vor} auf"}, {"wozu": f"nach {self.vor}"}, {"was": f"baut auf {self.vor} auf", "eingang": "keine"}):
            with self.subTest(text=text):
                daten = self.nein(self.anlegen(**text), "pflichtfeld_leer:eingang")["daten"]
                self.assertEqual(daten["genannt"], [self.vor])
        with kern.lesen() as db:
            self.assertEqual(len(planung._stories(db, [self.feature])), 1, "die verweigerte Story entsteht nicht")

    def test_negativ_kennung_in_k1(self):
        self.nein(self.anlegen(agent="a1-po", k1=f"nach {self.vor}"), "pflichtfeld_leer:eingang")

    def test_kennung_mit_eingang(self):
        sid = self.ok(self.anlegen(was=f"baut auf {self.vor} auf", eingang=self.vor))["id"]
        self.assertEqual(self.zeile(sid)["eingang"], self.vor)
        with kern.lesen() as db:
            self.assertEqual(planung.eingang_knoten(self.zeile(sid)["eingang"]), [f"story:{self.vor}"])

    def test_eigene_kette_verlangt_nichts(self):
        self.ok(self.anlegen(was=f"Teil von {self.feature}"))

    def test_negativ_auch_eine_kennung_die_es_nicht_gibt(self):
        self.assertEqual(self.nein(self.anlegen(was="wie früher S-9999"), "pflichtfeld_leer:eingang")["daten"]["genannt"], ["S-9999"])

    def test_negativ_die_eigene_kette_ist_kein_eingang(self):
        ziel = self.zeile(self.feature)["parent"]
        for eingang in (self.feature, f"feature:{self.feature}", ziel, f"kriterium:{self.feature}:f1", f"planung:{self.p}"):
            with self.subTest(eingang=eingang):
                self.nein(self.anlegen(was=f"baut auf {self.vor} auf", eingang=eingang), "pflichtfeld_leer:eingang")
        sid = self.ok(self.anlegen(was=f"baut auf {self.vor} auf", eingang=f"{self.feature}; {self.vor}"))["id"]
        with self.als("a1-autor-1"):
            self.nein(backlog.eintrag_aendern(sid, eingang=sid), "pflichtfeld_leer:eingang")

    def test_negativ_eingang_ist_kein_knoten(self):
        for text in ("S-9999", "irgendein Text", "story:S-9999", f"{self.vor} {self.feature}"):
            with self.subTest(text=text):
                self.nein(self.anlegen(eingang=text), "eingang_unbekannt")

    def test_typisierter_knoten(self):
        self.ok(self.anlegen(eingang=f"story:{self.vor}; feature:{self.feature}"))

    def test_negativ_eingang_nur_an_stories(self):
        with self.als("einheit-a-po"):
            self.nein(backlog.eintrag_anlegen("feature", "F", "N", "N", "L", "h", parent="Z-1", etappe="1", teams=["A1"], eingang=self.vor), "story_feld_nur_story")

    def test_aendern_prueft_text_und_feld(self):
        sid = self.ok(self.anlegen())["id"]
        with self.als("a1-autor-1"):
            self.nein(backlog.eintrag_aendern(sid, was=f"nach {self.vor}"), "pflichtfeld_leer:eingang")
            self.ok(backlog.eintrag_aendern(sid, was=f"nach {self.vor}", eingang=self.vor))
            self.nein(backlog.eintrag_aendern(sid, eingang="keine"), "pflichtfeld_leer:eingang")

    def test_bereit_setzen_zaehlt_die_kriterien(self):
        sid = self.ok(self.anlegen())["id"]
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(sid, "s1", f"grün nach {self.vor}", "urteil"))
            self.nein(backlog.bereit_setzen(sid), "pflichtfeld_leer:eingang")
        with self.als("a1-autor-1"):
            self.ok(backlog.eintrag_aendern(sid, eingang=self.vor))
        with self.als("a1-po"):
            self.ok(backlog.bereit_setzen(sid))

    def test_kriterium_nach_bereit_haelt_team_fertig_und_laesst_sich_nachtragen(self):
        sid = self.ok(self.anlegen())["id"]
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(sid, "s1", "grün", "urteil"))
            self.ok(backlog.bereit_setzen(sid))
            self.ok(backlog.kriterium_setzen(sid, "s1", f"grün nach {self.vor}", "urteil"))
            self.assertIn(f"eingang_leer:{sid}", self.nein(planung.team_fertig(self.p), "team_nicht_fertig")["daten"]["luecken"])
        with self.als("a1-autor-1"):
            self.ok(backlog.eintrag_aendern(sid, eingang=self.vor))
        with self.als("a1-po"):
            self.assertNotIn(f"eingang_leer:{sid}", self.nein(planung.team_fertig(self.p), "team_nicht_fertig")["daten"]["luecken"])

    def test_bestand_laeuft_ohne_die_regel_weiter(self):
        self.sql("UPDATE planungen SET eingang = 'alt' WHERE id = ?", self.p)
        self.ok(self.anlegen(was=f"baut auf {self.vor} auf"))

    def test_schritt_nimmt_den_bestand_aus_und_ist_idempotent(self):
        schritt = next(s for n, s in kern.MIGRATIONEN if n.endswith("_eingang"))
        with kern.transaktion() as db:
            schritt(db, set())
            self.assertEqual(planung._planung(db, self.p)["eingang"], "pflicht", "zweimal ausgeführt ändert nichts")
            db.execute("ALTER TABLE planungen DROP COLUMN eingang")
            schritt(db, set())
            self.assertFalse(planung.regel_gilt(db, self.p, "eingang"))

    def test_im_planinhalt_nur_wenn_gesetzt(self):
        ohne, mit = self.ok(self.anlegen())["id"], self.ok(self.anlegen(eingang=self.vor))["id"]
        with kern.lesen() as db:
            stories = {s["id"]: s for s in planung.planinhalt(db, self.p)["stories"]}
        self.assertNotIn("eingang", stories[ohne])
        self.assertEqual(stories[mit]["eingang"], self.vor)


class AuftragNenntNurAngebotenes(FirmaTest):
    """S-504: Der Auftrag des T-PO nennt `story_schneiden` genau dann, wenn der Server es anbietet."""

    def setUp(self):
        super().setUp()
        self.p = self.phase_teams(self.feature_bereit())

    def auftrag(self):
        with kern.lesen() as db:
            return planung._auftrag_team(db, self.p, "A1")

    def test_ausgeliefert_folgt_der_auftrag_der_positivliste(self):
        angeboten = "story_schneiden" in [w.werkzeug["name"] for w in profile.werkzeuge_zugelassen("backlog", backlog.WERKZEUGE)]
        self.assertEqual("`story_schneiden`" in self.auftrag(), angeboten)

    def test_negativ_nicht_angeboten_oder_liste_unlesbar_nennt_es_nicht(self):
        auftrag = self.auftrag()
        with mock.patch.object(profile, "werkzeug_positivliste", return_value={"backlog": ["team_fertig"]}):
            self.assertNotIn("story_schneiden", self.auftrag())
        with mock.patch.object(profile, "werkzeug_positivliste", side_effect=kern.Verweigert("werkzeug_positivliste_ungueltig")):
            self.assertNotIn("story_schneiden", self.auftrag())
        self.assertIn("`eingang`", auftrag)

    def test_angeboten_nennt_es(self):
        """S-1670: angeboten heißt Liste und Schalter; mit der Liste allein nennt der Auftrag es nicht."""
        with mock.patch.object(profile, "werkzeug_positivliste", return_value={"backlog": ["story_schneiden"]}):
            self.assertNotIn("`story_schneiden`", self.auftrag())
            with mock.patch.object(planung, "neuschnitt_an", return_value=True):
                self.assertIn("`story_schneiden`", self.auftrag())


# --- S-504: story_schneiden ---------------------------------------------------------------

class Schneiden(KantenTest):
    """Der Ablauf S-318 bis S-321: Eine Story mit Kanten wird in zwei geteilt."""

    def setUp(self):
        super().setUp()
        self.feature = self.feature_bereit()
        self.p = self.phase_teams(self.feature)
        self.vor, self.alt, self.nach, self.t1, self.t2 = (self.story_entwurf(self.feature) for _ in range(5))
        with self.als("a1-autor-1"):
            self.ok(backlog.eintrag_aendern(self.alt, eingang=self.vor))
        self.teilen((self.alt, self.vor), (self.nach, self.alt))

    def schneiden(self, teile=None, agent="a1-po", story=None):
        with self.als(agent):
            return planung.story_schneiden(story or self.alt, [self.t1, self.t2] if teile is None else teile, "zu groß")

    def test_alle_kanten_gehen_ueber(self):
        self.ok(self.schneiden())
        self.assertEqual([self.kanten(t) for t in (self.t1, self.t2)], [[self.vor], [self.vor]])
        self.assertEqual(self.kanten(self.nach), sorted([self.alt, self.t1, self.t2]), "die alte Kante bleibt")
        self.assertEqual(self.kanten(self.alt), [self.vor])
        self.assertEqual([self.zeile(t)["eingang"] for t in (self.t1, self.t2)], [self.vor, self.vor])
        daten = self.letzter("planung.story_schneiden")["daten"]
        self.assertEqual((daten["story"], daten["teile"], len(daten["kanten"])), (self.alt, [self.t1, self.t2], 4))

    def test_negativ_ausdrueckliche_kante(self):
        """Wer sie setzen darf, ist nicht entschieden (S-495): Der Schnitt setzt keine und verweigert, in beiden Richtungen."""
        for von, nach in (("termin:2099-01-15", f"story:{self.alt}"), (f"story:{self.alt}", f"story:{self.nach}")):
            with self.subTest(von=von):
                with kern.transaktion() as db:
                    ablaufgraph.kante_setzen(db, von, nach, "test")
                self.assertEqual(self.nein(self.schneiden(), "ausdrueckliche_kante")["daten"]["kanten"], [[von, nach]])
                with kern.lesen() as db:
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM ablauf_kanten").fetchone()[0], 1)
                self.assertEqual(self.kanten(self.t1), [])
                self.sql("DELETE FROM ablauf_kanten")

    def test_erfuellte_ausdrueckliche_kante_haelt_den_schnitt_nicht_auf(self):
        with kern.transaktion() as db:
            ablaufgraph.kante_setzen(db, "termin:2020-01-15", f"story:{self.alt}", "test")
        self.ok(self.schneiden())

    def test_negativ_folge_eines_anderen_teams(self):
        self.sql("UPDATE eintraege SET team = 'Q1' WHERE id = ?", self.nach)
        daten = self.nein(self.schneiden(), "fremde_folge")["daten"]
        self.assertEqual((daten["story"], daten["team"]), (self.nach, "Q1"))
        self.assertEqual((self.kanten(self.t1), self.kanten(self.nach)), ([], [self.alt]), "nichts halb übertragen")
        self.teilen((self.nach, self.t1), (self.nach, self.t2), mit="q1-po")
        self.ok(self.schneiden())

    def test_eingang_der_teile_ist_nachvollziehbar(self):
        self.ok(self.schneiden())
        daten = self.letzter("planung.story_schneiden")["daten"]["aenderungen"]
        self.assertEqual([a["eintrag"] for a in daten], [self.t1, self.t2])
        for aenderung, teil in zip(daten, (self.t1, self.t2)):
            zeile = self.ok(backlog.lesen_voll(teil))["aenderungen"][-1]
            self.assertEqual((zeile["id"], zeile["feld"], zeile["vorher"], zeile["nachher"], zeile["von"]), (aenderung["id"], "eingang", "", self.vor, "a1-po"))
            self.assertEqual(aenderung["sha256"], {"vorher": backlog._sha256(""), "nachher": backlog._sha256(self.vor)})

    def test_nachweis_nennt_die_spaete_kante(self):
        self.ok(self.schneiden())
        self.assertNotIn("spaet", self.letzter("planung.story_schneiden")["daten"])
        self.sql("DELETE FROM story_vorgaenger WHERE vorgaengerin IN (?, ?)", self.t1, self.t2)
        self.sql("UPDATE eintraege SET status = 'gezogen' WHERE id = ?", self.nach)
        self.ok(self.schneiden())
        self.assertEqual(self.letzter("planung.story_schneiden")["daten"]["spaet"], [self.nach])

    def test_zweiter_aufruf_aendert_nichts(self):
        self.ok(self.schneiden())
        self.assertEqual(self.ok(self.schneiden())["kanten"], [])

    def test_kante_zwischen_den_teilen_bleibt(self):
        self.teilen((self.t2, self.t1))
        self.ok(self.schneiden())
        self.assertEqual(self.kanten(self.t2), sorted([self.vor, self.t1]))

    def test_negativ_rechte(self):
        for agent in ("a1-autor-1", "q1-po", "einheit-a-po"):
            with self.subTest(agent=agent):
                self.nein(self.schneiden(agent=agent), "nur_t_po_des_teams")

    def test_negativ_teile(self):
        for teile in ([], [self.alt], [self.t1, self.t1], [""], [1]):
            with self.subTest(teile=teile):
                self.nein(self.schneiden(teile), "teile_ungueltig")
        self.nein(self.schneiden(["S-9999"]), "unbekannt")
        self.nein(self.schneiden([self.feature]), "nur_stories")

    def test_negativ_teil_gezogen_oder_am_ende(self):
        for befehl in ("UPDATE eintraege SET fence = 1 WHERE id = ?", "UPDATE eintraege SET status = 'verworfen' WHERE id = ?"):
            self.sql(befehl, self.t2)
            self.nein(self.schneiden(), "status_falsch")
        self.assertEqual(self.kanten(self.t1), [], "nichts halb übertragen")

    def test_negativ_story_am_ende(self):
        self.sql("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", self.alt)
        self.nein(self.schneiden(), "status_falsch")

    def test_negativ_fremdes_feature(self):
        ziel = self.zeile(self.feature)["parent"]
        self.sql("UPDATE eintraege SET parent = ? WHERE id = ?", ziel, self.t2)
        self.nein(self.schneiden(), "ausserhalb")

    def test_negativ_kreis(self):
        self.teilen((self.vor, self.t1))
        self.nein(self.schneiden(), "kreis")
        self.assertEqual((self.kanten(self.t1), self.kanten(self.t2), self.kanten(self.nach)), ([], [], [self.alt]))

    def test_negativ_planung_eingefroren(self):
        self.sql("UPDATE planungen SET status = 'vorlage' WHERE id = ?", self.p)
        self.nein(self.schneiden(), "planung_eingefroren")

    def test_negativ_offener_aussenschritt(self):
        self.sql("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt) "
                 "VALUES ('AS-900', 'probe', ?, 'z', 'e', 'gruender', '', '[]', '', 'anfrage', 'a1-po', ?)", self.alt, kern.jetzt_iso())
        self.assertEqual(self.nein(self.schneiden(), "aussenschritt_offen")["daten"]["aussenschritt"], "AS-900")

    def test_muss_der_alten_story_braucht_ein_teil_als_traeger(self):
        with self.als("a1-po"):
            for sid in (self.alt, self.t1):
                self.ok(backlog.kriterium_setzen(sid, "s1", "grün", "urteil"))
        traeger = self.traeger_setzen(self.alt)
        self.assertEqual(self.nein(self.schneiden(), "traeger_fehlt")["daten"]["traeger"], sorted(traeger))
        self.assertEqual(self.kanten(self.t1), [])
        self.traeger_setzen(self.t1)
        self.ok(self.schneiden())


# --- S-505 (G-3): die späte Kante ---------------------------------------------------------------

class SpaeteKante(LauferTest, KantenTest):
    def setUp(self):
        super().setUp()
        self.budget()
        rahmen.festlegen("mensch:gruender")
        feature = self.feature_bereit()
        self.vor, self.sid = self.story_bereit(feature), self.story_bereit(feature)
        _, self.fence = self.story_gezogen("a1-autor-1", self.sid)

    def kante(self):
        self.teilen((self.sid, self.vor))

    def status(self, wert, fertig=0):
        self.sql("UPDATE eintraege SET status = ?, bericht_fertig = ? WHERE id = ?", wert, fertig, self.sid)

    def lage(self):
        """(Weckarten an der Story, Gründe, aus denen der Takt sie auslässt)"""
        arbeit, uebersprungen = takt.faellige_arbeit()[:2]
        return [a["art"] for a in arbeit if a.get("story") == self.sid], [u["grund"] for u in uebersprungen if u["gegenstand"] == self.sid]

    def test_claim_inhaber_wird_nicht_geweckt(self):
        self.assertEqual(self.lage()[0], ["umsetzung"])
        self.kante()
        self.assertEqual(self.lage(), ([], ["vorgaenger_offen"]))

    def test_kante_auf_in_arbeit_null_laeufe(self):
        self.status("in_arbeit")
        self.kante()
        self.ok(takt.einmal())
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM laeufe WHERE story = ?", (self.sid,)).fetchone()[0], 0)

    def test_keine_pruefstufe_wird_geweckt(self):
        self.kante()
        for status in ("in_arbeit", "geprueft_team", "geprueft_aussen"):
            with self.subTest(status=status):
                self.status(status, 1)
                self.assertEqual(self.lage(), ([], ["vorgaenger_offen"]))

    def test_nach_der_vorgaengerin_geht_es_weiter(self):
        self.kante()
        for ende in ("abgenommen", "verworfen"):
            with self.subTest(ende=ende):
                self.sql("UPDATE eintraege SET status = ? WHERE id = ?", ende, self.vor)
                self.assertEqual(self.lage()[0], ["umsetzung"])

    def test_geloeste_kante_haelt_nicht(self):
        self.kante()
        with self.als("a1-po"):
            self.ok(planung.story_vorgaenger_entfernen(self.sid, self.vor))
        self.assertEqual(self.lage()[0], ["umsetzung"])

    def test_ausdrueckliche_kante_haelt(self):
        with kern.transaktion() as db:
            ablaufgraph.kante_setzen(db, "termin:2099-01-15", f"story:{self.sid}", "test")
        self.assertEqual(self.lage(), ([], ["vorgaenger_offen"]))

    def test_negativ_pruefungen_verweigern(self):
        self.status("in_arbeit", 1)
        self.kante()
        with self.als("a1-teamcoach"):
            self.assertEqual(self.nein(backlog.team_pruefung(self.sid), "vorgaenger_offen")["daten"]["vorgaengerinnen"], [self.vor])
        self.status("geprueft_team", 1)
        with self.als("qs-pruefer-1"):
            self.nein(backlog.aussen_pruefung(self.sid), "vorgaenger_offen")
        self.assertEqual(self.zeile(self.sid)["status"], "geprueft_team")

    def test_bericht_bleibt_moeglich(self):
        self.kante()
        with self.als("a1-autor-1"):
            self.ok(backlog.bericht_abgeben(self.sid, self.fence, "fertig", ["beleg.txt"]))
        self.assertEqual(self.lage(), ([], ["vorgaenger_offen"]))

    def test_retry_wartet(self):
        self.ok(launcher.lauf("a1-autor-1", "Erster Auftrag", story=self.sid))
        self.ok(rahmen.verb("retry", self.sid, "nochmal", kette="K-1"))
        self.assertIn("retry", self.lage()[0])
        self.kante()
        self.assertNotIn("retry", self.lage()[0])

    def test_is_alive_nennt_die_kante(self):
        self.kante()
        self.assertEqual(self.begruendung(), [("vorgaenger_offen", self.vor)])

    def begruendung(self):
        with kern.lesen() as db:
            story = db.execute("SELECT * FROM eintraege WHERE id = ?", (self.sid,)).fetchone()
            b = is_alive.pruefen(db, story)["begruendung"]
        return [(b["grund"], b["auf"])] if b else []

    def test_negativ_ohne_kante_nennt_is_alive_keine(self):
        self.assertNotIn("vorgaenger_offen", [g for g, _ in self.begruendung()])

    def test_nachweis_nennt_die_spaete_kante(self):
        self.kante()
        self.assertIs(self.letzter("planung.story_vorgaenger_setzen")["daten"]["spaet"], True)

    def test_negativ_vor_dem_ziehen_ist_die_kante_nicht_spaet(self):
        dritte = self.story_bereit(self.zeile(self.sid)["parent"])
        self.teilen((dritte, self.vor))
        self.assertNotIn("spaet", self.letzter("planung.story_vorgaenger_setzen")["daten"])
        with kern.lesen() as db:
            self.assertIsNone(planung.kante_haelt(db, self.zeile(dritte)), "vor dem Ziehen hält `ziehbar`")


    def vergeben(self):
        """{Story: T-UT}: wem der Takt jetzt eine Story zum Ziehen gibt."""
        return {a["story"]: a["agent"] for a in takt.faellige_arbeit()[0] if a["art"] == "umsetzung" and not str(a.get("zustand", "")).startswith("weiter|")}

    def test_der_halter_bekommt_und_zieht_die_vorgaengerin(self):
        """Der einzige freie T-UT des Teams hält die angehaltene Story: Ohne Ausnahme bliebe die Vorgängerin liegen."""
        with mock.patch.object(takt, "_aktiv", side_effect=lambda k, m, echt=takt._aktiv: k != "a1-autor-2" and echt(k, m)):
            self.assertNotIn(self.vor, self.vergeben())
            self.kante()
            self.assertEqual(self.vergeben().get(self.vor), "a1-autor-1")
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(self.vor))
        self.assertEqual(self.zeile(self.sid)["status"], "gezogen", "der angehaltene Claim bleibt")

    def test_negativ_der_halter_bekommt_keine_andere_story(self):
        dritte = self.story_bereit(self.zeile(self.sid)["parent"])
        with self.als("a1-autor-1"):
            self.assertEqual(self.nein(backlog.ziehen(self.vor), "ut_hat_claim")["daten"]["story"], self.sid, "ohne Kante bleibt es bei G-7")
            self.kante()
        with self.als("a1-autor-1"):
            self.assertEqual(self.nein(backlog.ziehen(dritte), "ut_hat_claim")["daten"]["story"], self.sid)
        with kern.lesen() as db:
            self.assertEqual((vergabe.halter(db, fuer=dritte), vergabe.halter(db, fuer=self.vor), vergabe.halter(db)), ({"a1-autor-1"}, set(), {"a1-autor-1"}))

    def test_negativ_zwei_vorgaengerinnen_nur_eine_zugleich(self):
        dritte = self.story_bereit(self.zeile(self.sid)["parent"])
        self.teilen((self.sid, self.vor), (self.sid, dritte))
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(self.vor))
            self.assertEqual(self.nein(backlog.ziehen(dritte), "ut_hat_claim")["daten"]["story"], self.vor)

    def test_nach_dem_warten_lebt_der_claim_der_vorgaengerin_auf(self):
        """Der angehaltene Claim, der auf sie wartet, zählt auch nach einem Außenschritt nicht; ohne die Kante zählt er (G-7)."""
        self.kante()
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(self.vor))
        self.sql("UPDATE eintraege SET claim_ablauf = ? WHERE id = ?", kern.in_minuten(-1), self.vor)
        self.sql("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt) "
                 "VALUES ('AS-900', 'werkzeug', ?, 'z', 'e', 'gruender', '', '[]', '', 'anfrage', 'a1-autor-1', ?)", self.vor, kern.in_minuten(-5))
        with kern.transaktion() as db:
            self.assertNotEqual(aussen._claim_nach_warten(db, aussen._laden(db, "AS-900")), "")
            db.execute("UPDATE eintraege SET claim_ablauf = ? WHERE id = ?", (kern.in_minuten(-1), self.vor))
            db.execute("DELETE FROM story_vorgaenger WHERE story = ?", (self.sid,))
            self.assertEqual(aussen._claim_nach_warten(db, aussen._laden(db, "AS-900")), "")

    def zwei_claims(self):
        """Der Halter zieht die Vorgängerin seiner angehaltenen Story; danach löst der T-PO die Kante."""
        self.kante()
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(self.vor))
        with self.als("a1-po"):
            self.ok(planung.story_vorgaenger_entfernen(self.sid, self.vor))

    def offene_claims(self):
        with kern.im_kontext(kern.plattform_kontext("takt")):
            vergabe.zweite_claims_beenden()
        return [s for s in (self.vor, self.sid) if kern.zeit_lesen(self.zeile(s)["claim_ablauf"]) > kern.jetzt()]

    def test_geloeste_kante_laesst_einen_claim(self):
        self.zwei_claims()
        self.ok(takt.einmal())
        self.assertEqual(self.letzter("vergabe.claim_beendet")["daten"], {"id": self.sid, "agent": "a1-autor-1", "neuer": self.vor})

    def test_der_aeltere_claim_endet_ohne_rueckgabe(self):
        self.zwei_claims()
        vorher = self.zeile(self.sid)
        self.assertEqual(self.offene_claims(), [self.vor])
        nachher = self.zeile(self.sid)
        self.assertEqual([nachher[f] for f in ("status", "runde", "fence", "auto_rueckgaben")], [vorher[f] for f in ("status", "runde", "fence", "auto_rueckgaben")])

    def test_negativ_solange_die_kante_haelt_bleiben_beide(self):
        self.kante()
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(self.vor))
        self.assertEqual(self.offene_claims(), [self.vor, self.sid])

    def test_negativ_laufende_arbeit_und_einzelner_claim_bleiben(self):
        self.assertEqual([s for s in (self.sid,) if kern.zeit_lesen(self.zeile(s)["claim_ablauf"]) > kern.jetzt()], [self.sid])
        self.zwei_claims()
        self.sql("INSERT INTO sperren (agent, gegenstand, run, ablauf) VALUES ('a1-autor-1', ?, 'L-900', ?)", self.sid, kern.in_minuten(5))
        self.assertEqual(self.offene_claims(), [self.vor, self.sid])
        self.sql("UPDATE sperren SET gegenstand = 'retry:V-900' WHERE run = 'L-900'")
        self.assertEqual(self.offene_claims(), [self.vor, self.sid])
        for gegenstand in ("eingang:a1-autor-1", "auftrag", "T-900"):
            self.sql("UPDATE sperren SET gegenstand = ? WHERE run = 'L-900'", gegenstand)
            self.assertEqual(self.offene_claims(), [self.vor, self.sid], gegenstand)
        self.sql("DELETE FROM sperren WHERE run = 'L-900'")
        self.sql("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert) "
                 "VALUES ('ML-900', 'p', ?, 1, 'a1', 'abc', 'x', 'angefordert', 'a1-autor-1', ?)", self.sid, kern.jetzt_iso())
        self.assertEqual(self.offene_claims(), [self.vor, self.sid], "ein offener Messlauf")
        self.sql("DELETE FROM messlaeufe WHERE id = 'ML-900'")
        self.assertEqual(self.offene_claims(), [self.vor])
        self.assertEqual(self.offene_claims(), [self.vor], "der einzige Claim bleibt")

    def test_ein_lauf_an_der_juengeren_story_haelt_die_aeltere_nicht(self):
        self.zwei_claims()
        self.sql("INSERT INTO sperren (agent, gegenstand, run, ablauf) VALUES ('a1-autor-1', ?, 'L-900', ?)", self.vor, kern.in_minuten(5))
        self.assertEqual(self.offene_claims(), [self.vor])

    def test_kette_geloest_laesst_einen_claim(self):
        """sid wartet auf vor, vor auf dritte; gelöst wird die Kante zur dritten: Auch sid wartet dann nicht mehr auf sie."""
        dritte = self.story_bereit(self.zeile(self.sid)["parent"])
        self.kante()
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(self.vor))
        self.teilen((self.vor, dritte))
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(dritte))
        alle = (self.sid, self.vor, dritte)

        def claims():
            self.offene_claims()
            return [s for s in alle if kern.zeit_lesen(self.zeile(s)["claim_ablauf"]) > kern.jetzt()]
        self.assertEqual(claims(), list(alle), "solange die Kette hält")
        with self.als("a1-po"):
            self.ok(planung.story_vorgaenger_entfernen(self.vor, dritte))
        self.assertEqual(claims(), [dritte])

    def test_auch_mittelbar_und_ueber_ausdrueckliche_kanten(self):
        dritte = self.story_bereit(self.zeile(self.sid)["parent"])
        self.teilen((self.vor, dritte))
        with kern.transaktion() as db:
            ablaufgraph.kante_setzen(db, f"story:{self.vor}", f"story:{self.sid}", "test")
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(dritte))

    def test_feature_abhaengigkeit_haelt(self):
        feature = feature_kante(self, self.sid)
        self.assertEqual(self.lage(), ([], ["abhaengigkeit_offen"]))
        self.assertEqual(self.begruendung(), [("abhaengigkeit_offen", feature)])
        self.status("in_arbeit", 1)
        with self.als("a1-teamcoach"):
            self.assertEqual(self.nein(backlog.team_pruefung(self.sid), "abhaengigkeit_offen")["daten"]["vorgaengerinnen"], [feature])
        self.status("gezogen")
        self.sql("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", feature)
        self.assertEqual(self.lage()[0], ["umsetzung"])


class SpaeteKanteMerge(test_einarbeiten.EinarbeitenTest, KantenTest):
    """S-505 in Merge-Queue, Einarbeiten und Abnahme."""
    FRIST = timedelta(seconds=14400)  # wie `hilfe.kleines_modell`, merge_queue.reservierung_frist_s

    def setUp(self):
        super().setUp()
        self.uhr = kern.jetzt()
        for ersatz in (mock.patch.object(kern, "jetzt", side_effect=lambda: self.uhr), mock.patch.object(messlauf, "_messpruefungen", return_value={PRODUKT: ["unittest"]})):
            ersatz.start()
            self.addCleanup(ersatz.stop)
        self.sid = self.story_bereit(freigeben=False, pruefung="unittest")
        self.vor = self.story_bereit(self.zeile(self.sid)["parent"], pruefung="unittest")

    def kante(self):
        self.teilen((self.sid, self.vor))

    def fortschreiben(self):
        with kern.transaktion() as db:
            return mergequeue.fortschreiben(db, kern.modell())["halter"]

    def release(self):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT * FROM merge_release WHERE story = ?", (self.sid,)))

    def test_angehaltene_story_reserviert_nicht_und_gibt_ihren_platz_frei(self):
        self.berichten(self.sid, {"a.txt": "A\n"})
        self.assertEqual(self.fortschreiben(), {PRODUKT: self.sid})
        self.kante()
        self.assertEqual(self.fortschreiben(), {})
        self.berichten(self.vor, {"b.txt": "B\n"}, agent="a1-autor-2")
        self.assertEqual(self.fortschreiben(), {PRODUKT: self.vor})
        self.sql("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", self.vor)
        self.assertEqual(self.fortschreiben(), {PRODUKT: self.sid})

    def test_die_release_frist_steht_im_halt_still(self):
        with self.als("a1-po"):
            self.ok(backlog.release_kennzeichnen(self.sid, True))
        self.berichten(self.sid, {"a.txt": "A\n"})
        vorher = self.release()[0]
        self.kante()
        self.assertEqual(self.fortschreiben(), {})
        self.uhr += 2 * self.FRIST
        self.fortschreiben()
        self.assertEqual(self.release()[0]["verfallen"], 0)
        self.sql("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", self.vor)
        self.assertEqual(self.fortschreiben(), {PRODUKT: self.sid})
        nachher = self.release()[0]
        self.assertEqual((nachher["beginn"], nachher["verfallen"]), (vorher["beginn"], 0))
        self.assertGreater(nachher["bis"], vorher["bis"])
        self.uhr += self.FRIST + timedelta(seconds=10)
        self.fortschreiben()
        self.assertEqual(self.release()[0]["verfallen"], 1, "danach läuft die Frist weiter")

    def test_negativ_im_halt_beginnt_keine_release_frist(self):
        with self.als("a1-po"):
            self.ok(backlog.release_kennzeichnen(self.sid, True))
        with mock.patch.object(planung, "kante_haelt", return_value=("vorgaenger_offen", [self.vor])):
            self.berichten(self.sid, {"a.txt": "A\n"})
            self.assertEqual((self.fortschreiben(), self.release()), ({}, []))
        self.assertEqual(self.fortschreiben(), {PRODUKT: self.sid})
        self.assertEqual(len(self.release()), 1)

    def test_negativ_offene_feature_abhaengigkeit_weder_abgenommen_noch_vorgespult(self):
        ordner = self.berichten(self.sid, {"a.txt": "A\n"})
        self.pruefen(self.sid)
        self.bis_aussen(self.sid)
        feature, main = feature_kante(self, self.sid), self.kopf(self.repo)
        with self.als("a1-po"):
            antwort = self.nein(backlog.abnehmen(self.sid, messungen=self.abnahme_messungen(self.sid)), "abhaengigkeit_offen")
        self.assertEqual(antwort["daten"]["vorgaengerinnen"], [feature])
        befunde = integration.objekte_vorab([PRODUKT])  # nie in einer offenen Transaktion
        with self.assertRaises(kern.Verweigert) as fehler:
            with kern.transaktion() as db:
                integration.vorspulen(self.sid, {PRODUKT: self.kopf(ordner)}, befunde, db=db)
        self.assertEqual((fehler.exception.grund, self.kopf(self.repo)), ("abhaengigkeit_offen", main))


class SpaeteKanteFachreview(test_fachreview.FachreviewHilfe, KantenTest):
    def test_negativ_fachreview_ok_verweigert_einwand_bleibt(self):
        """S-468 (H-37, E1 des Gründers 03.12.): geänderte Testerwartung. Der Einwand bei offener Vorgängerin zählt jetzt als Runde (vorher `warte_rueckgaben` 1)."""
        sid, _ = self.berichtet()
        self.teilen((sid, self.story_bereit(self.zeile(sid)["parent"])))
        vorher = backlog.gezaehlte_runden(self.zeile(sid))
        with self.als("a1-autor-2"):
            self.nein(fachreview.fachreview_abgeben(sid, "security", "ok"), "vorgaenger_offen")
            self.assertEqual(self.zeile(sid)["status"], "in_arbeit")
            self.ok(fachreview.fachreview_abgeben(sid, "security", "einwand", "Medium: a.py:1 ungeprüft"))
        self.assertEqual((self.zeile(sid)["status"], self.zeile(sid)["warte_rueckgaben"]), ("zurueck", 0))
        self.assertEqual(backlog.gezaehlte_runden(self.zeile(sid)), vorher + 1)


    def test_feature_abhaengigkeit_bucht_keine_runde(self):
        """Wie bei der Vorgängerin. S-468 (H-37, E1 des Gründers 03.12.): geänderte Testerwartung, der Name bleibt für die Messung. Der Einwand, während die
        Story auf eine Feature-Abhängigkeit wartet, zählt jetzt gegen MAX_RUNDEN (vorher `warte_rueckgaben` 1)."""
        sid, _ = self.berichtet()
        feature = feature_kante(self, sid)
        with kern.lesen() as db:
            self.assertEqual(backlog.wartet(db, self.zeile(sid)), {"abhaengigkeiten": [feature]})
        vorher = backlog.gezaehlte_runden(self.zeile(sid))
        with self.als("a1-autor-2"):
            self.ok(fachreview.fachreview_abgeben(sid, "security", "einwand", "Medium: a.py:1 ungeprüft"))
        self.assertEqual((self.zeile(sid)["status"], self.zeile(sid)["warte_rueckgaben"]), ("zurueck", 0))
        self.assertEqual(backlog.gezaehlte_runden(self.zeile(sid)), vorher + 1)


# --- S-506 (H-6): aendert, braucht, erzeugt gegen den tatsächlichen Eingriff ---------------------

class EingriffRechnen(FirmaTest):
    HAUPT = ["README.md", "src/alt.py", "src/b.py"]

    def befunde(self, dateien, aendert="keine", braucht="keine", erzeugt="keine", pflicht=True):
        eingriff_ = {"p": (dateien, None if dateien is None else self.HAUPT)}
        gefunden = eingriff.abgleichen({"aendert": aendert, "braucht": braucht, "erzeugt": erzeugt}, eingriff_, pflicht)
        return [(b["feld"], b["grund"], b["wert"]) for b in gefunden]

    def test_deckungsgleich_ohne_befund(self):
        for aendert in ("src/alt.py", "p/src/alt.py", "src/", "src", "src/*.py", "p", "./src/alt.py", "src/alt.py::test_x"):
            with self.subTest(aendert=aendert):
                self.assertEqual(self.befunde(["src/alt.py"], aendert), [])
        self.assertEqual(self.befunde(["src/neu.py"], erzeugt="src/neu.py", braucht="src/b.py; S-1"), [])

    def test_negativ_nicht_angekuendigte_datei(self):
        self.assertEqual(self.befunde(["src/alt.py", "src/b.py"], "src/alt.py"), [("aendert", "nicht_angekuendigt", "p/src/b.py")])
        self.assertEqual(self.befunde(["src/alt.py"]), [("aendert", "nicht_angekuendigt", "p/src/alt.py")])
        self.assertIn(("aendert", "nicht_angekuendigt", "p/src/altes.py"), self.befunde(["src/altes.py"], "src/alt"))

    def test_negativ_angekuendigt_und_nicht_geaendert(self):
        self.assertEqual(self.befunde(["src/alt.py"], "src/alt.py; src/b.py"), [("aendert", "nicht_geaendert", "src/b.py")])

    def test_negativ_erzeugt_fehlt_oder_gab_es_schon(self):
        self.assertEqual(self.befunde([], erzeugt="src/neu.py"), [("erzeugt", "nicht_erzeugt", "src/neu.py")])
        self.assertEqual(self.befunde(["src/alt.py"], erzeugt="src/alt.py"), [("erzeugt", "nicht_erzeugt", "src/alt.py")])

    def test_negativ_braucht_fehlt_im_hauptzweig(self):
        self.assertEqual(self.befunde([], braucht="src/fehlt.py"), [("braucht", "braucht_fehlt", "src/fehlt.py")])
        self.assertEqual(self.befunde(["src/neu.py"], erzeugt="src/neu.py", braucht="src/neu.py"), [("braucht", "braucht_fehlt", "src/neu.py")])

    def test_negativ_prosa_und_leer(self):
        self.assertEqual(self.befunde([], "die Oberfläche etwas"), [("aendert", "unklar", "die Oberfläche etwas")])
        self.assertEqual(self.befunde([], braucht=""), [("braucht", "leer", "")])
        self.assertEqual(self.befunde(["src/alt.py"], "", "", "", pflicht=False), [], "Bestand ohne Felder")

    def test_negativ_einzelnes_wort_ohne_datei_ist_unklar(self):
        for wort in ("Makefile", "Oberfläche", "src_neu", "freigabe.py", "backlog.ziehen", "test_foo", "::TestX"):
            with self.subTest(wort=wort):
                self.assertEqual(self.befunde([], wort), [("aendert", "unklar", wort)])
                self.assertEqual(self.befunde([], erzeugt=wort), [("erzeugt", "unklar", wort)])
                self.assertEqual(self.befunde([], braucht=wort), [("braucht", "unklar", wort)])

    def test_einzelnes_wort_mit_datei_ist_gedeckt(self):
        self.assertEqual(self.befunde(["test_daten/a.json"], "test_daten"), [], "auch ein Ordner, der wie ein Test heißt")
        for wort in ("Makefile", "src_neu", "freigabe.py", "test_daten"):
            with self.subTest(wort=wort):
                self.assertEqual(self.befunde([wort], wort), [])
                self.assertEqual(self.befunde([wort], erzeugt=wort), [])
        self.assertEqual(self.befunde([], braucht="src"), [])

    def test_negativ_git_ohne_auskunft_ist_kein_gruen(self):
        self.assertEqual(self.befunde(None, "src/alt.py"), [("alle", "unlesbar", "p")])


class EingriffAmBericht(PrueflaufTest, KantenTest):
    def bericht(self, dateien, **felder):
        self.produkt()
        sid = self.story_bereit()
        for feld, wert in felder.items():
            self.sql(f"UPDATE eintraege SET {feld} = ? WHERE id = ?", wert, sid)
        self.berichten(sid, dateien)
        return sid, [(b["feld"], b["grund"]) for b in self.ok(backlog.lesen_voll(sid))["eingriff_abgleich"][0]["befunde"]]

    def test_passender_bericht_ohne_abweichung(self):
        _, befunde = self.bericht({"a.txt": "A\n", "README.md": "neu\n"}, aendert=f"{PRODUKT}/README.md", erzeugt="a.txt", braucht="README.md")
        self.assertEqual(befunde, [])
        self.assertIsNone(self.letzter("eingriff.abweichung"))

    def test_negativ_abweichung_steht_am_bericht_und_in_der_kette(self):
        sid, befunde = self.bericht({"a.txt": "A\n"}, aendert="README.md", erzeugt="keine", braucht="fehlt.py")
        self.assertEqual(befunde, [("aendert", "nicht_angekuendigt"), ("aendert", "nicht_geaendert"), ("braucht", "braucht_fehlt")])
        daten = self.letzter("eingriff.abweichung")["daten"]
        self.assertEqual((daten["id"], daten["runde"], daten["anzahl"]), (sid, 1, 3))

    def test_negativ_ohne_git_auskunft(self):
        with mock.patch.object(integration, "geaenderte_dateien", return_value=None):
            _, befunde = self.bericht({"a.txt": "A\n"}, aendert="a.txt", erzeugt="keine", braucht="keine")
        self.assertEqual(befunde, [("alle", "unlesbar")])

    def test_pfad_mit_sonderzeichen(self):
        _, befunde = self.bericht({"doku/Maße.md": "x\n"}, aendert="keine", erzeugt="doku/Maße.md", braucht="README.md")
        self.assertEqual(befunde, [])

    def test_negativ_pfad_mit_sonderzeichen_im_hauptzweig(self):
        self.produkt({"Maße.md": "x\n"})
        sid = self.story_bereit()
        self.sql("UPDATE eintraege SET aendert = 'README.md', erzeugt = 'Maße.md', braucht = 'Maße.md' WHERE id = ?", sid)
        self.berichten(sid, {"README.md": "neu\n"})
        befunde = self.ok(backlog.lesen_voll(sid))["eingriff_abgleich"][0]["befunde"]
        self.assertEqual([(b["feld"], b["grund"]) for b in befunde], [("erzeugt", "nicht_erzeugt")])

    def test_negativ_abgleich_auch_beim_bericht_nach_der_vollmessung(self):
        """Der vorgemerkte Bericht, den die Plattform selbst annimmt: hier ohne Pflicht-Suiten, also mit leerem Plan."""
        self.produkt()
        sid = self.story_bereit()
        self.sql("UPDATE eintraege SET aendert = 'README.md', erzeugt = 'keine', braucht = 'keine' WHERE id = ?", sid)
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(sid))["fence"]
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(sid, fence, PRODUKT))["ordner"]
        (ordner / "a.txt").write_text("A\n", encoding="utf-8")
        self.git(ordner, "add", "-A")
        self.git(ordner, "-c", "user.name=P", "-c", "user.email=p@example.invalid", "commit", "--quiet", "-m", "Story")
        with kern.transaktion() as db:
            messlauf.bericht_vormerken(db, db.execute("SELECT * FROM eintraege WHERE id = ?", (sid,)).fetchone(), "a1-autor-1", fence, "fertig", ["commit"], [], [])
        self.assertIn("bericht", messlauf.bericht_nach_vollmessung(sid))
        befunde = self.ok(backlog.lesen_voll(sid))["eingriff_abgleich"][0]["befunde"]
        self.assertEqual([(b["feld"], b["grund"]) for b in befunde], [("aendert", "nicht_angekuendigt"), ("aendert", "nicht_geaendert")])
        self.assertEqual(self.letzter("eingriff.abweichung")["agent"], "takt")

    def test_ohne_arbeitsbaum_kein_abgleich(self):
        sid = self.story_berichtet()
        self.assertEqual(self.ok(backlog.lesen_voll(sid))["eingriff_abgleich"], [])
