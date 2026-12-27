"""S-434, G-2: Die Story-Vorlage der Planung hat die Pflichtfelder `aendert`, `braucht` und `erzeugt`; eine Vorlage ohne eines wird verweigert, an
`bereit_setzen` und am Planantrag. Felder und Kanten gehen in den Plan-Hash ein. Planungen aus dem Bestand laufen ohne die Felder weiter (Schritt 015)."""
import json
import shutil
import sqlite3
import unittest
from pathlib import Path

from hilfe import FirmaTest, schreibe_json

import backlog
import freigabe
import kern
import planung

TEXT = dict(was="Story", fuer_wen="Nutzer", wozu="Nutzen", konsequenz="Lücke", qualitaet="hoch")
FELDER = dict(aendert="plattformen/a.py", braucht="keine", erzeugt="plattformen/tests/test_a.py")
LEER = dict(aendert="", braucht="", erzeugt="")


class Pflichtfelder(FirmaTest):
    def setUp(self):
        super().setUp()
        self.feature = self.feature_bereit()
        self.p = self.phase_teams(self.feature)

    def story(self, **felder):
        """Story im Entwurf mit Kriterium und Träger, ohne die Füllung aus `hilfe`: genau die genannten Felder, dazu die Angaben aus S-464."""
        felder = {**dict.fromkeys(planung.STORY_ZUSATZFELDER, "keine"), **felder}
        with self.als("a1-autor-1"):
            sid = self.ok(backlog.eintrag_anlegen.__wrapped__("story", parent=self.feature, **TEXT, **felder))["id"]
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(sid, "s1", "Test grün", "urteil"))
            self.traeger_setzen(sid)
        return sid

    def bereit(self, sid):
        with self.als("a1-po"):
            return backlog.bereit_setzen(sid)

    def zeile(self, sid):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (sid,)).fetchone())

    def vorlage(self):
        with kern.lesen() as db:
            return planung.vorlage(db, self.p)

    def test_neue_planung_hat_den_modus_pflicht(self):
        self.assertEqual(self.planung_von(self.feature)["story_vorlage"], "pflicht")

    def hashwert(self):
        return self.vorlage()["plan_hash"]["sha256"]

    def test_je_pflichtfeld_wird_die_story_ohne_es_verweigert(self):
        for feld in ("aendert", "braucht", "erzeugt"):
            for wert in ("", "  \n "):
                with self.subTest(feld=feld, wert=wert):
                    sid = self.story(**{**FELDER, feld: wert})
                    antwort = self.nein(self.bereit(sid), f"pflichtfeld_leer:{feld}")
                    self.assertEqual(antwort["daten"]["felder"], [feld], antwort)
                    self.assertEqual(self.zeile(sid)["status"], "entwurf")

    def test_ohne_alle_felder_nennt_die_weigerung_jedes(self):
        antwort = self.nein(self.bereit(self.story()), "pflichtfeld_leer:aendert")
        self.assertEqual(antwort["daten"]["felder"], ["aendert", "braucht", "erzeugt"], antwort)

    def test_mit_allen_feldern_wird_die_story_bereit(self):
        sid = self.story(**{**FELDER, "aendert": "  plattformen/a.py  "})
        self.ok(self.bereit(sid))
        self.assertEqual({feld: self.zeile(sid)[feld] for feld in FELDER}, FELDER)

    def test_nachtragen_im_entwurf_mit_eintrag_aendern(self):
        sid = self.story()
        with self.als("a1-autor-1"):
            antwort = self.ok(backlog.eintrag_aendern(sid, **FELDER))
        self.assertEqual(antwort["felder"], ["aendert", "braucht", "erzeugt"])
        self.ok(self.bereit(sid))
        with kern.lesen() as db:
            alt = {a["feld"]: (a["vorher"], a["nachher"]) for a in backlog.aenderungen(db, sid)}
        self.assertEqual(alt, {feld: ("", wert) for feld, wert in FELDER.items()})

    def test_felder_gibt_es_nur_an_stories(self):
        ziel = self.zeile(self.feature)["parent"]
        for feld in FELDER:
            with self.subTest(feld=feld), self.als("einheit-a-po"):
                self.nein(backlog.eintrag_anlegen("feature", parent=ziel, etappe="1", teams=["A1"], **{**TEXT, feld: "x"}), "story_feld_nur_story")
        with self.als("a1-autor-1"):
            self.nein(backlog.eintrag_anlegen("story", parent=self.feature, **TEXT, aendert=["a.py"]), "story_feld_ungueltig")
        with self.als("stabs-agent"):
            entwurf = self.ok(backlog.eintrag_anlegen("ziel", **TEXT))["id"]
            for feld in FELDER:
                self.nein(backlog.eintrag_aendern(entwurf, **{feld: "x"}), "story_feld_nur_story")

    def test_felder_gehen_in_den_plan_hash_ein(self):
        sid = self.story(**FELDER)
        vorher = self.hashwert()
        self.assertRegex(vorher, r"\A[0-9a-f]{64}\Z")
        self.assertEqual(self.hashwert(), vorher)
        for feld in FELDER:
            with self.subTest(feld=feld):
                stand = self.hashwert()
                with self.als("a1-autor-1"):
                    # S-1163: `aendert` nennt einen Pfad, keinen Freitext
                    self.ok(backlog.eintrag_aendern(sid, **{feld: f"anders/{feld}.md" if feld == "aendert" else f"anders {feld}"}))
                self.assertNotEqual(self.hashwert(), stand)

    def test_geaenderte_kante_aendert_den_plan_hash(self):
        erste, zweite = self.story(**FELDER), self.story(**FELDER)
        ohne = self.hashwert()
        with self.als("a1-po"):
            self.ok(planung.story_vorgaenger_setzen(zweite, erste))
        mit = self.hashwert()
        self.assertNotEqual(mit, ohne)
        with self.als("a1-po"):
            self.ok(planung.story_vorgaenger_entfernen(zweite, erste))
        self.assertEqual(self.hashwert(), ohne)

    def test_vorlage_nennt_felder_und_kanten_je_story(self):
        erste, zweite = self.story(**FELDER), self.story(**FELDER)
        with self.als("a1-po"):
            sprint = self.ok(planung.sprint_anlegen(self.p, 1))["id"]
            for sid in (erste, zweite):
                self.ok(planung.story_einplanen(sid, sprint))
            self.ok(planung.story_vorgaenger_setzen(zweite, erste))
        stories = {s["id"]: s for sp in self.vorlage()["sprints"] for s in sp["stories"]}
        self.assertEqual({k: stories[zweite][k] for k in (*FELDER, "kanten")}, {**FELDER, "kanten": [erste]})
        self.assertEqual(stories[erste]["kanten"], [])


class Planantrag(FirmaTest):
    def antrag(self, p):
        with self.als("stabs-agent"):
            return freigabe.freigabe_anfragen("planung", f"Planung {p}", "Probe", "keines", "ablehnen", "Vorlage", {"planung": p})

    def vorlage_fertig(self):
        """Eine Planung im Status vorlage mit einer bereiten Story."""
        sid = self.story_bereit(freigeben=False)
        p = self.planung_von(sid)["id"]
        self.teams_fertig(p)
        self.assertEqual(self.planung_von(sid)["status"], "vorlage")
        return sid, p

    def leeren(self, sid, **felder):
        """Ein Weg an den Verben vorbei, denn über sie kommt keine Story ohne Feld in die Vorlage."""
        with kern.transaktion() as db:
            for feld, wert in felder.items():
                db.execute(f"UPDATE eintraege SET {feld} = ? WHERE id = ?", (wert, sid))

    def test_je_pflichtfeld_wird_die_vorlage_ohne_es_verweigert(self):
        sid, p = self.vorlage_fertig()
        for feld in ("aendert", "braucht", "erzeugt"):
            with self.subTest(feld=feld):
                self.leeren(sid, **{feld: ""})
                antwort = self.nein(self.antrag(p), "vorlage_pflichtfeld_leer")
                self.assertEqual(antwort["daten"]["luecken"], [f"{sid}:{feld}"], antwort)
                self.assertEqual(self.planung_von(sid)["status"], "vorlage")
                self.leeren(sid, **{feld: "keine"})
        self.ok(self.antrag(p))

    def test_bestand_braucht_die_felder_nicht(self):
        sid, p = self.vorlage_fertig()
        self.leeren(sid, **LEER)
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET story_vorlage = 'alt' WHERE id = ?", (p,))
        self.ok(self.antrag(p))


def teile(n):
    """k1-Text mit n Teilkriterien."""
    return "\n".join(f"- ({chr(97 + i)}) Fall {i}" for i in range(n))


class Zaehlung(unittest.TestCase):
    """S-656 (E7-c, k1 b): was als Teilkriterium zählt."""

    def zaehlt(self, text, erwartet):
        self.assertEqual(backlog.teilkriterien_anzahl(text), erwartet, text)

    def test_listenzeichen_plus_marke(self):
        self.zaehlt(teile(6), 6)

    def test_listenpunkte_ohne_marke(self):
        self.zaehlt("- a\n* b\n1. c\n2. d\n10. e\n99. f", 6)

    def test_zweite_marke_direkt_nach_strichpunkt(self):
        self.zaehlt("(a) erster Fall; (b) zweiter Fall", 2)
        self.zaehlt("- (a) erster Fall;(b) zweiter Fall", 2)

    def test_klammerverweis_und_marke_mitten_im_satz(self):
        self.zaehlt("Es gilt wie oben (a).\nDer Fall (b) bleibt, siehe (c)", 0)

    def test_einrueckung(self):
        self.zaehlt("  (a) x\n\t- (b) y\n   1. (c) z", 3)
        self.zaehlt("  - ohne Marke\n\t* ohne Marke\n  1. ohne Marke", 0)

    def test_kein_listenzeichen(self):
        self.zaehlt("1.5 Sekunden\n100. x\n-5 Grad\n**fett**\n(A) groß\n(ab) zwei", 0)


class Obergrenze(FirmaTest):
    """S-656 (E7-c, k1 a, c, d): Obergrenze für Teilkriterien im k1 einer Story."""

    def setUp(self):
        super().setUp()
        self.feature = self.feature_bereit()
        self.phase_teams(self.feature)

    def grenze(self, wert):
        pfad = self.home / "laufzeit" / "modell.json"
        modell = json.loads(pfad.read_text(encoding="utf-8"))
        modell["platforms"]["story_max_teilkriterien"] = wert
        schreibe_json(pfad, modell)

    def anlegen(self, k1, agent="a1-po"):
        with self.als(agent):
            return backlog.eintrag_anlegen("story", parent=self.feature, k1=k1, **TEXT)

    def setzen(self, sid, k1, schluessel="k1"):
        with self.als("a1-po"):
            return backlog.kriterium_setzen(sid, schluessel, k1, "urteil")

    def stories(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM eintraege WHERE ebene = 'story'").fetchone()[0]

    def fassungen(self, sid):
        with kern.lesen() as db:
            return [(k["version"], k["messbar"]) for k in db.execute("SELECT * FROM kriterien WHERE eintrag = ? AND schluessel = 'k1' ORDER BY version", (sid,))]

    def test_anlegen_mit_sechs_wird_verweigert_und_es_entsteht_keine_story(self):
        vorher, kette = self.stories(), len(self.kette())
        antwort = self.nein(self.anlegen(teile(6)), "story_zu_gross")
        self.assertEqual((antwort["daten"]["anzahl"], antwort["daten"]["erlaubt"]), (6, 5), antwort)
        self.assertEqual(self.stories(), vorher)
        # Die Weigerung steht selbst unter dieser Art in der Kette, ein Anlegen (DECIDED) nicht.
        self.assertEqual([e["ergebnis"] for e in self.kette()[kette:] if e["art"] == "backlog.eintrag_anlegen"], ["REFUSED"])

    def test_anlegen_mit_fuenf(self):
        sid = self.ok(self.anlegen(teile(5)))["id"]
        self.assertEqual(self.fassungen(sid), [(1, teile(5))])

    def test_k1_pruefart_beim_anlegen(self):
        vorher = self.stories()
        with self.als("a1-po"):
            self.nein(backlog.eintrag_anlegen("story", parent=self.feature, k1="m", k1_pruefart="meinung", **TEXT), "pruefart_ungueltig")
            self.assertEqual(self.stories(), vorher)
            self.ok(backlog.eintrag_anlegen("story", parent=self.feature, k1="m", k1_pruefart="zahl", **TEXT))

    def test_k1_beim_anlegen_nur_t_po_und_nur_story(self):
        vorher = self.stories()
        self.nein(self.anlegen(teile(1), agent="a1-autor-1"), "kriterien_nur_po")
        self.assertEqual(self.stories(), vorher)
        with self.als("einheit-a-po"):
            self.nein(backlog.eintrag_anlegen("feature", parent="Z-1", etappe="1", teams=["A1"], k1="x", **TEXT), "k1_nur_story")

    def test_erste_fassung_ueber_kriterium_setzen(self):
        sid = self.ok(self.anlegen(""))["id"]
        self.nein(self.setzen(sid, teile(6)), "story_zu_gross")
        self.assertEqual(self.fassungen(sid), [])
        self.ok(self.setzen(sid, teile(5)))

    def test_nur_k1_einer_story(self):
        sid = self.ok(self.anlegen(""))["id"]
        self.ok(self.setzen(sid, teile(6), schluessel="s1"))
        with self.als("einheit-a-po"):
            self.ok(backlog.kriterium_setzen(self.feature, "k1", teile(6), "urteil"))

    def test_neue_fassung_von_fuenf_auf_sechs_wird_verweigert(self):
        sid = self.ok(self.anlegen(teile(5)))["id"]
        self.nein(self.setzen(sid, teile(6)), "story_zu_gross")
        self.assertEqual(self.fassungen(sid), [(1, teile(5))])

    def bestand_mit_sieben(self):
        self.grenze(7)
        sid = self.ok(self.anlegen(teile(7)))["id"]
        self.grenze(5)
        return sid

    def test_bestand_mit_sieben_darf_gleich_bleiben_oder_sinken(self):
        sid = self.bestand_mit_sieben()
        self.ok(self.setzen(sid, teile(7) + " neu"))
        self.ok(self.setzen(sid, teile(6)))
        self.nein(self.setzen(sid, teile(7)), "story_zu_gross")  # gemessen an der gültigen Fassung (6), nicht an der ersten
        self.assertEqual(self.fassungen(sid)[-1], (3, teile(6)))

    def gesperrt(self, k1):
        sid = self.story_entwurf(self.feature)
        self.ok(self.setzen(sid, k1))
        with self.als("a1-po"):
            self.traeger_setzen(sid)
            self.ok(backlog.bereit_setzen(sid))
        p = self.planung_von(sid)["id"]
        self.teams_fertig(p)
        self.planung_freigeben(p)
        return sid

    def antrag(self, sid, k1):
        with self.als("a1-po"):
            return backlog.kriterium_aendern_beantragen(sid, "k1", k1, "urteil", "Grund")

    def test_antrag_von_fuenf_auf_sechs_wird_verweigert(self):
        sid = self.gesperrt(teile(5))
        self.nein(self.antrag(sid, teile(6)), "story_zu_gross")
        self.assertEqual(self.fassungen(sid), [(1, teile(5))])
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM kriterium_antraege").fetchone()[0], 0)

    def test_antrag_am_bestand_mit_sieben_wird_nicht_wegen_der_groesse_verweigert(self):
        self.grenze(7)
        sid = self.gesperrt(teile(7))
        self.grenze(5)
        self.ok(self.antrag(sid, teile(7) + " neu"))

    def test_grenze_aus_den_daten(self):
        self.grenze(3)
        vorher = self.stories()
        self.nein(self.anlegen(teile(4)), "story_zu_gross")
        self.assertEqual(self.stories(), vorher)
        self.ok(self.anlegen(teile(3)))
        self.assertEqual(self.stories(), vorher + 1)

    def test_ungueltige_grenze_wird_verweigert(self):
        for wert in (0, -1, "5", 2.5, True, None):
            with self.subTest(wert=wert):
                self.grenze(wert)
                self.nein(self.anlegen(teile(1)), "konfiguration_ungueltig")


class Migration(FirmaTest):
    def test_bestand_bekommt_alt_und_ein_zweiter_lauf_stellt_nichts_um(self):
        p = self.planung_von(self.feature_bereit())["id"]
        with kern.transaktion() as db:
            db.execute("ALTER TABLE planungen DROP COLUMN story_vorlage")
            db.execute("DELETE FROM migrationen WHERE name = '015_story_vorlage'")
            kern._migrieren(db)
            self.assertEqual(db.execute("SELECT story_vorlage FROM planungen WHERE id = ?", (p,)).fetchone()[0], "alt")
            db.execute("UPDATE planungen SET story_vorlage = 'pflicht' WHERE id = ?", (p,))
            db.execute("DELETE FROM migrationen")
            kern._migrieren(db)
            self.assertEqual(db.execute("SELECT story_vorlage FROM planungen WHERE id = ?", (p,)).fetchone()[0], "pflicht")


class EinschubTest(FirmaTest):
    """S-657 (E7-d): gemeinsame Abkürzungen. Angelegt wird als T-PO über das Werkzeug, die Pflichtfelder füllt `hilfe` wie bei jeder Story."""

    def anlegen(self, etappe="3", agent="a1-po"):
        with self.als(agent):
            return backlog.eintrag_anlegen("story", etappe=etappe, **TEXT)

    def einschuebe(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute(
                "SELECT e.id, e.was, e.etappe, e.einheit, e.status, e.parent, e.ersteller, x.planung, x.etappe AS x_etappe "
                "FROM einschub_features x JOIN eintraege e ON e.id = x.feature ORDER BY x.rowid")]

    def zaehlen(self):
        with kern.lesen() as db:
            return {ebene: db.execute("SELECT COUNT(*) FROM eintraege WHERE ebene = ?", (ebene,)).fetchone()[0] for ebene in ("feature", "story")}

    def nichts_entstanden(self, vorher, kette):
        """Keine Story, kein Feature, kein Kennzeichen; in der Kette nur die Weigerung."""
        self.assertEqual(self.zaehlen(), vorher)
        self.assertEqual(self.einschuebe(), [])
        self.assertEqual({e["ergebnis"] for e in self.kette()[kette:] if e["art"] == "backlog.eintrag_anlegen"}, {"REFUSED"})


class Einschuebe(EinschubTest):
    """S-657 (E7-d, k1 a bis c): Die Planung ist freigegeben, ihre laufende Etappe ist 3 (gesetzt, damit nicht zwei Etappen erst durchlaufen müssen)."""

    def setUp(self):
        super().setUp()
        self.feature = self.feature_bereit(etappen=3)
        self.story_bereit(self.feature)  # Planung freigegeben, Etappe 1 aktiv
        self.p = self.planung_von(self.feature)["id"]
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET aktive_etappe = 3 WHERE id = ?", (self.p,))

    def test_s657_a_zwei_stories_ohne_feature_liegen_unter_genau_einem_einschuebe_feature(self):
        vorher = self.zaehlen()
        erste = self.ok(self.anlegen())
        zweite = self.ok(self.anlegen())
        features = self.einschuebe()
        self.assertEqual(len(features), 1, features)
        f = features[0]
        ziel = self.zeile(self.feature)["parent"]
        self.assertEqual({k: f[k] for k in ("was", "etappe", "x_etappe", "einheit", "status", "planung", "parent", "ersteller")},
                         {"was": "Einschübe Etappe 3", "etappe": "3", "x_etappe": 3, "einheit": "A", "status": "bereit", "planung": self.p, "parent": ziel,
                          "ersteller": "plattform"})
        self.assertEqual((erste["einschub"], zweite["einschub"]), (f["id"], f["id"]))
        for story in (erste["id"], zweite["id"]):
            zeile = self.zeile(story)
            self.assertEqual((zeile["parent"], zeile["etappe"], zeile["team"], zeile["nachgeplant"], zeile["status"]), (f["id"], "3", "A1", 1, "entwurf"))
        self.assertEqual(self.zaehlen(), {"feature": vorher["feature"] + 1, "story": vorher["story"] + 2})
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM eintraege WHERE ebene = 'feature' AND was = 'Einschübe Etappe 3'").fetchone()[0], 1)
            self.assertEqual(planung._feature_teams(db, f["id"]), ["A1"])
            self.assertTrue(backlog.ist_einschub(db, f["id"]))
            self.assertFalse(backlog.ist_einschub(db, self.feature))
        angelegt = [(e.get("daten") or {})["einschub"] for e in self.kette()
                    if e["art"] == "backlog.eintrag_anlegen" and "einschub" in (e.get("daten") or {})]
        self.assertEqual(angelegt, [{"feature": f["id"], "neu": True}, {"feature": f["id"], "neu": False}])

    def zeile(self, kennung):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (kennung,)).fetchone())

    def test_s657_a_ohne_feature_nur_der_t_po_der_t_ut_bekommt_weiter_parent_fehlt(self):
        vorher, kette = self.zaehlen(), len(self.kette())
        self.nein(self.anlegen(agent="a1-autor-1"), "parent_fehlt")
        self.nichts_entstanden(vorher, kette)
        self.ok(self.anlegen())
        self.assertEqual(len(self.einschuebe()), 1)

    def test_s657_b_einschuebe_feature_hat_null_kriterien_und_verweigert_jedes(self):
        sid = self.ok(self.anlegen())["id"]
        f = self.einschuebe()[0]["id"]
        with kern.lesen() as db:
            self.assertEqual(backlog._kriterien_aktuell(db, f), [])
        for pruefart in ("urteil", "zahl"):
            with self.subTest(pruefart=pruefart), self.als("einheit-a-po"):
                self.nein(backlog.kriterium_setzen(f, "f1", "Muss: geprüft", pruefart), "einschub_ohne_kriterien")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM kriterien WHERE eintrag = ?", (f,)).fetchone()[0], 0)
        with self.als("a1-po"):  # die Story darunter trägt ihre Kriterien
            self.ok(backlog.kriterium_setzen(sid, "s1", "Test grün", "urteil"))

    def test_s657_b_negativ_auch_der_innere_weg_verweigert(self):
        """Jeder Weg zu einem Kriterium geht durch `_kriterium_einfuegen`, auch ein angenommener Antrag."""
        self.ok(self.anlegen())
        f = self.einschuebe()[0]["id"]
        with self.assertRaises(kern.Verweigert) as fall:
            with kern.transaktion() as db:
                backlog._kriterium_einfuegen(db, f, "f1", "Muss: geprüft", "urteil", "einheit-a-po", "feature")
        self.assertEqual(fall.exception.grund, "einschub_ohne_kriterien")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM kriterien WHERE eintrag = ?", (f,)).fetchone()[0], 0)

    def test_s657_c_etappe_die_nicht_laeuft_verweigert_ohne_story_und_feature(self):
        vorher, kette = self.zaehlen(), len(self.kette())
        for etappe in ("1", "2", "4"):
            with self.subTest(etappe=etappe):
                antwort = self.nein(self.anlegen(etappe=etappe), "etappe_nicht_laufend")
                self.assertEqual(antwort["grund"], "etappe_nicht_laufend")
        self.nichts_entstanden(vorher, kette)
        self.ok(self.anlegen("3"))  # Gegenprobe: die laufende Etappe

    def test_s657_c_negativ_etappe_ungueltig(self):
        vorher, kette = self.zaehlen(), len(self.kette())
        for etappe in ("drei", "3a", "-3"):
            with self.subTest(etappe=etappe):
                self.nein(self.anlegen(etappe=etappe), "etappe_ungueltig")
        self.nichts_entstanden(vorher, kette)

    def test_s657_c_negativ_zwei_planungen_mit_derselben_laufenden_etappe(self):
        ts = kern.jetzt_iso()
        with kern.transaktion() as db:
            db.execute("INSERT INTO planungen (id, status, etappen, aktive_etappe, gestartet_von, erstellt, geaendert) "
                       "VALUES ('PL-99', 'freigegeben', 3, 3, 'gruender', ?, ?)", (ts, ts))
        vorher, kette = self.zaehlen(), len(self.kette())
        antwort = self.nein(self.anlegen(), "planung_mehrdeutig")
        self.assertEqual(sorted(antwort["daten"]["planungen"]), sorted([self.p, "PL-99"]))
        self.nichts_entstanden(vorher, kette)


class EinschubOhneLauf(EinschubTest):
    """S-657 (E7-d, k1 c): Die Planung ist in Phase C, keine Etappe läuft."""

    def test_s657_c_planung_nicht_freigegeben_verweigert_ohne_story_und_feature(self):
        sid = self.story_bereit(freigeben=False)
        self.assertEqual(self.planung_von(sid)["status"], "teams")
        vorher, kette = self.zaehlen(), len(self.kette())
        for etappe in ("1", "2"):
            with self.subTest(etappe=etappe):
                self.nein(self.anlegen(etappe=etappe), "etappe_nicht_laufend")
        self.nichts_entstanden(vorher, kette)


class EinschubMigration(EinschubTest):
    """S-657 (E7-d, k1 d): Ein Bestandsabbild vor Schritt 074 (ohne Tabelle `einschub_features`) mit einer Story unter einem Abschluss-Feature, also dem
    Feature, unter dem die als Release gekennzeichnete Story liegt. Migriert wird eine Kopie der Datei, geöffnet über den normalen Weg."""

    TABELLEN = ("eintraege", "feature_teams", "kriterien", "kriterium_traeger", "release_kennzeichen", "sprints", "planungen")

    def bestandsabbild(self):
        story = self.story_bereit()
        with self.als("a1-po"):
            self.ok(backlog.release_kennzeichnen(story, True))
        abbild = self.home / "bestand.db"
        quelle = kern.verbinden()
        ziel = sqlite3.connect(abbild)
        try:
            quelle.backup(ziel)
            ziel.execute("DROP TABLE einschub_features")
            ziel.execute("DELETE FROM migrationen WHERE name = '074_einschub_features'")
            ziel.commit()
        finally:
            quelle.close()
            ziel.close()
        return abbild, story

    def test_s657_d_migration_laesst_features_und_stories_unveraendert(self):
        abbild, story = self.bestandsabbild()
        alt = sqlite3.connect(abbild)
        try:
            self.assertIsNone(alt.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'einschub_features'").fetchone())
            vorher = {t: [tuple(z) for z in alt.execute(f"SELECT * FROM {t} ORDER BY rowid")] for t in self.TABELLEN}
            feature = alt.execute("SELECT parent FROM eintraege WHERE id = ?", (story,)).fetchone()[0]
        finally:
            alt.close()
        self.assertEqual([z[0] for z in vorher["release_kennzeichen"]], [story])  # die Story liegt unter einem Abschluss-Feature
        self.assertTrue(feature)
        pfad = kern.db_pfad()
        for rest in (pfad, Path(f"{pfad}-wal"), Path(f"{pfad}-shm")):
            rest.unlink(missing_ok=True)
        shutil.copyfile(abbild, pfad)
        with kern.lesen() as db:
            nachher = {t: [tuple(z) for z in db.execute(f"SELECT * FROM {t} ORDER BY rowid")] for t in self.TABELLEN}
            self.assertIsNotNone(db.execute("SELECT 1 FROM migrationen WHERE name = '074_einschub_features'").fetchone())
            self.assertEqual(db.execute("SELECT COUNT(*) FROM einschub_features").fetchone()[0], 0)
            self.assertFalse(backlog.ist_einschub(db, feature))
        self.assertEqual(nachher, vorher)
        self.assertEqual(self.einschuebe(), [])
