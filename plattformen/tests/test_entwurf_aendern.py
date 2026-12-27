"""Eintrag 049: Entwürfe ändern. Lehnt Gruender eine Zielfreigabe ab, ändert der Stab die Felder des Ziels mit `eintrag_aendern`, statt ein neues anzulegen.

Nur im Entwurf, nie bei offener Zielfreigabe, nur wer die Ebene anlegen darf. Die alten Texte stehen in `eintrag_aenderungen`, die Kette trägt nur Feldnamen
und sha256."""
import hashlib
import json

from hilfe import FirmaTest

import backlog
import cli
import freigabe
import kern


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Aendern(FirmaTest):
    def ziel_entwurf(self):
        with self.als("stabs-agent"):
            kennung = self.ok(backlog.eintrag_anlegen("ziel", "Webauftritt alt", "Kunden", "Sichtbarkeit", "keine Anfragen", "hoch"))["id"]
            self.ok(backlog.kriterium_setzen(kennung, "k1", "Seite live", "urteil"))
        return kennung

    def feature_entwurf(self):
        ziel = self.ziel_bereit()
        self.planung_offen()
        with self.als("einheit-a-po"):
            return self.ok(backlog.eintrag_anlegen("feature", "Feature", "Nutzer", "Nutzen", "Lücke", "hoch", parent=ziel, etappe="1", teams=["A1"]))["id"]

    def test_stab_aendert_ziel_im_entwurf(self):
        ziel = self.ziel_entwurf()
        with self.als("stabs-agent"):
            daten = self.ok(backlog.eintrag_aendern(ziel, was="Webauftritt neu", wozu="Anfragen"))
            gelesen = self.ok(backlog.lesen_voll(ziel))
        self.assertEqual((daten["felder"], daten["aenderungen"]), (["was", "wozu"], ["EA-1", "EA-2"]))
        self.assertEqual((gelesen["was"], gelesen["wozu"], gelesen["fuer_wen"]), ("Webauftritt neu", "Anfragen", "Kunden"))
        self.assertEqual([(a["id"], a["feld"], a["vorher"], a["nachher"], a["von"]) for a in gelesen["aenderungen"]],
                         [("EA-1", "was", "Webauftritt alt", "Webauftritt neu", "stabs-agent"), ("EA-2", "wozu", "Sichtbarkeit", "Anfragen", "stabs-agent")])
        nachweis = self.letzter("backlog.eintrag_aendern")
        roh = json.dumps(nachweis, ensure_ascii=False)
        for text in ("Webauftritt alt", "Webauftritt neu", "Sichtbarkeit", "Anfragen"):
            self.assertNotIn(text, roh, "Die Kette trägt keinen Freitext")
        self.assertEqual(nachweis["daten"]["felder"], ["was", "wozu"])
        self.assertEqual(nachweis["daten"]["sha256"]["was"], {"vorher": sha("Webauftritt alt"), "nachher": sha("Webauftritt neu")})

    def test_t_po_t_ut_und_e_po(self):
        feature = self.feature_entwurf()
        with self.als("einheit-a-po"):
            self.ok(backlog.eintrag_aendern(feature, qualitaet="sehr hoch"))
        with self.als("einheit-q-po"):
            self.nein(backlog.eintrag_aendern(feature, was="x"), "aendern_nur_wer_anlegt")
        story = self.story_entwurf(self.feature_bereit())
        with self.als("a1-po"):
            self.ok(backlog.eintrag_aendern(story, konsequenz="Lücke bleibt"))
        with self.als("a1-autor-2"):
            self.ok(backlog.eintrag_aendern(story, fuer_wen="Besucher"))
        for agent in ("q1-controller-1", "stabs-agent", "einheit-a-po", "a1-teamcoach"):
            with self.als(agent):
                self.nein(backlog.eintrag_aendern(story, was="x"), "aendern_nur_wer_anlegt")
        ziel = self.ziel_entwurf()
        with self.als("a1-po"):
            self.nein(backlog.eintrag_aendern(ziel, was="x"), "aendern_nur_wer_anlegt")
        with self.als(None):
            epic = self.ok(backlog.epic_anlegen_mensch("gruender", self.ziel_bereit(), "Epic", "w", "z", "k", "q", [{"schluessel": "e1", "messbar": "m", "pruefart": "urteil"}]))["id"]
        with self.als("stabs-agent"):
            self.nein(backlog.eintrag_aendern(epic, was="x"), "aendern_nur_wer_anlegt")

    def test_verweigerungen(self):
        ziel = self.ziel_entwurf()
        with self.als("stabs-agent"):
            self.nein(backlog.eintrag_aendern("Z-99", was="x"), "eintrag_unbekannt")
            self.nein(backlog.eintrag_aendern(ziel), "nichts_zu_aendern")
            self.nein(backlog.eintrag_aendern(ziel, was=" "), "pflichtfeld_leer:was")
            self.nein(backlog.eintrag_aendern(ziel, was="Webauftritt alt"), "keine_aenderung")
            self.ok(freigabe.freigabe_anfragen("ziel", "Ziel freigeben", "w", "r", "z", "n", {"eintrag": ziel}))
            self.nein(backlog.eintrag_aendern(ziel, was="neu"), "ziel_liegt_zur_freigabe")
        feature = self.feature_bereit()
        with self.als("einheit-a-po"):
            self.nein(backlog.eintrag_aendern(feature, was="neu"), "nur_im_entwurf")
        with kern.lesen() as db:
            eltern = db.execute("SELECT parent FROM eintraege WHERE id = ?", (feature,)).fetchone()["parent"]
        with self.als("einheit-a-po"):
            entwurf = self.ok(backlog.eintrag_anlegen("feature", "Zweites", "Nutzer", "Nutzen", "Lücke", "hoch", parent=eltern, etappe="1", teams=["A1"]))["id"]
        planung = self.planung_von(feature)["id"]
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET status = 'vorlage' WHERE id = ?", (planung,))
        with self.als("einheit-a-po"):
            self.nein(backlog.eintrag_aendern(entwurf, was="neu"), "planung_eingefroren")

    def test_nach_abgelehnter_zielfreigabe(self):
        ziel = self.ziel_entwurf()
        with self.als("stabs-agent"):
            antrag = self.ok(freigabe.freigabe_anfragen("ziel", "Ziel freigeben", "w", "r", "z", "n", {"eintrag": ziel}))["id"]
        with self.als(None):
            self.ok(freigabe.ablehnen(antrag, "gruender", "Das Was ist zu eng"))
        with self.als("stabs-agent"):
            self.ok(backlog.eintrag_aendern(ziel, was="Webauftritt neu"))
            self.ok(backlog.kriterium_setzen(ziel, "k1", "Seite live und belegt", "urteil"))
            neu = self.ok(freigabe.freigabe_anfragen("ziel", "Ziel freigeben", "w", "r", "z", "n", {"eintrag": ziel}))["id"]
        with self.als(None):
            zeile = self.ok(freigabe.liste_mensch())["freigaben"]
        text = cli._freigabe_zeile(next(z for z in zeile if z["id"] == neu))
        self.assertIn("was: Webauftritt neu", text)
        self.assertIn("Geändert nach dem Anlegen: was (EA-1)", text)

    def test_aenderung_laesst_die_fertig_marke_fallen(self):
        feature = self.feature_entwurf()
        with kern.transaktion() as db:
            planung = db.execute("SELECT planung FROM planung_ziele").fetchone()["planung"]
            db.execute("INSERT INTO planung_fertig (planung, ebene, bezug, von, ts) VALUES (?, 'einheit', 'A', 'einheit-a-po', 't')", (planung,))
        with self.als("einheit-a-po"):
            self.ok(backlog.eintrag_aendern(feature, wozu="mehr Nutzen"))
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM planung_fertig WHERE planung = ? AND ebene = 'einheit' AND bezug = 'A'", (planung,)).fetchone())
