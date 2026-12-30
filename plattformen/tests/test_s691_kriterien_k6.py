"""S-691 (Z-38 A-k6, Feature F-178, k1; Träger SV-16, H-40, Z36-k6): Kriterienänderung 2, Ersetzen und Schärfen mit Prüfbericht und Fortschreibung der
Planfreigabe.

Nach der Planfreigabe erteilt der Architekt auf seinem Weg (Freigabe der Art kriterium, `freigabe.erteilen`) Ersetzen und Schärfen eines Story- oder
Feature-Kriteriums mit Zustimmung des E-PO, wenn der sha256 über die Zielkriterien gleich bleibt, jedes Zielkriterium ein tragendes Kriterium behält und ein
bestandener Bericht des Planprüfers (`planung.pruefung`) zum Plan-Hash nach der Änderung vorliegt (`planpruefung.k6_erteilung_pruefen`). Danach schreibt die
Plattform die Planfreigabe fort (`planung.freigabe_fortgeschrieben`). `traegt` ändert sich dann nur über einen solchen Antrag (`traegt_nur_ueber_k6`).
Grundlage ist R-35, ein eigener Schalter des Gründers (`kriterien_k6_schalter`, Migration `101_kriterienaenderung`), ausgeliefert aus; eingeschaltet wird nur in
der Fixture über den Weg des Gründers. Der Planprüfer gilt in der Fixture wie in den Tests seiner Vorgänger (`test_planpruefung.Aufbau`)."""
import contextlib
import contextvars
import io
import json
import os
import unittest
from unittest import mock

import test_planpruefung as basis
from test_handlung_weg import architekt

import backlog
import bus
import cli
import freigabe
import handlung_weg
import kern
import planpruefer
import planpruefung
import planung
import profile
import server

PRUEFER = basis.PRUEFER
GRUND = "Mandatsfreigabe R-35"
SCHAERFEN = "Test grün, auch unter Last"
K6_ARTEN = ("planung.pruefung", "backlog.kriterium_zustimmen", "freigabe.erteilen", "planung.freigabe_fortgeschrieben")


class Aufbau(basis.Aufbau):
    """Freigegebene Planung, Planprüfer gilt (Fixture der Vorgänger), Prüfer mit Identität. Der Schalter k6 bleibt aus, bis ein Test ihn über den Weg des
    Gründers einschaltet."""

    def setUp(self):
        super().setUp()
        self.planfreigabe = self.ok(self.beantragen())["id"]
        self.ok(self.erteilen(self.planfreigabe))
        self.sql("INSERT INTO planpruefer_identitaeten (agent, erteilt) VALUES (?, ?)", PRUEFER, kern.jetzt_iso())
        with kern.lesen() as db:
            self.ziel = planung._ziele(db, self.p)[0]
            self.f1 = db.execute("SELECT schluessel FROM kriterien WHERE eintrag = ?", (self.feature,)).fetchone()[0]
        self.assertEqual(self.planung_von(self.story)["status"], "freigegeben")

    def einschalten(self):
        with self.als(None):
            return self.ok(planpruefung.k6_einschalten_mensch("gruender", GRUND))["id"]

    def schalter(self):
        with kern.lesen() as db:
            return planpruefung.k6_schalter(db)

    def beantragt(self, eintrag=None, schluessel="s1", messbar=SCHAERFEN, pruefart="urteil", wer="a1-po"):
        with self.als(wer):
            return self.ok(backlog.kriterium_aendern_beantragen(eintrag or self.alt, schluessel, messbar, pruefart, "Die Messung fehlte"))

    def zustimmen(self, antrag, wer="einheit-a-po"):
        with self.als(wer):
            return backlog.kriterium_zustimmen(antrag)

    def traegt(self, eintrag, schluessel, traeger, entfernen=False, wer="a1-po"):
        with self.als(wer):
            return backlog.kriterium_traegt(eintrag, schluessel, traeger, entfernen)

    def stand(self, antrag):
        with kern.transaktion() as db:
            return planpruefung.stand_nach_aenderung(db, backlog._antrag(db, antrag))

    def bericht(self, antrag, urteil="bestanden", befunde=()):
        paket = self.stand(antrag)["paket"]
        with self.als(PRUEFER):
            return planpruefung.pruefung_kriterium_abgeben(antrag, planpruefer.eingabe_sha256(paket),
                                                           {"planung": self.p, "plan_hash": paket["plan_hash"], "urteil": urteil, "befunde": list(befunde)})

    def architekt_erteilt(self, kennung, art="chat"):
        with kern.im_kontext(architekt(art)):
            return freigabe.erteilen(kennung, "gruender")

    def version(self, eintrag, schluessel="s1"):
        with kern.lesen() as db:
            return db.execute("SELECT MAX(version) FROM kriterien WHERE eintrag = ? AND schluessel = ?", (eintrag, schluessel)).fetchone()[0]

    def plan_hash(self):
        with kern.lesen() as db:
            return planung.plan_hash(db, self.p)["sha256"]

    def traeger(self, eintrag, schluessel):
        with kern.lesen() as db:
            return [tuple(z) for z in db.execute("SELECT traeger, version FROM kriterium_traeger WHERE eintrag = ? AND schluessel = ? ORDER BY traeger",
                                                 (eintrag, schluessel))]

    def fortschreibungen(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT * FROM planfreigabe_fortschreibungen ORDER BY rowid")]

    def k6_kette(self, antrag, kennung):
        """Die Ketteneinträge der Erteilung nach k6: Prüfung, Zustimmung des E-PO, Erteilung des Architekten, Fortschreibung."""
        return [e for e in self.kette() if e["ergebnis"] == "DECIDED" and e["art"] in K6_ARTEN and (
            e["daten"].get("antrag") == antrag or (e["art"] == "backlog.kriterium_zustimmen" and e["daten"].get("id") == antrag and e["daten"].get("k6"))
            or (e["art"] == "freigabe.erteilen" and e["daten"].get("id") == kennung))]

    def bereit_zur_erteilung(self, **antrag):
        """Schalter an, Antrag gestellt, E-PO stimmt zu. Liefert (Antrag, Freigabe der Art kriterium)."""
        self.einschalten()
        kennung = self.beantragt(**antrag)["id"]
        return kennung, self.ok(self.zustimmen(kennung))["freigabe"]

    def nicht_erteilt(self, kennung, code, eintrag=None, schluessel="s1"):
        """Der Architekt erteilt nicht (`code`): keine neue Fassung, keine Fortschreibung, die Freigabe bleibt offen."""
        eintrag = eintrag or self.alt
        vorher = self.version(eintrag, schluessel)
        antwort = self.nein(self.architekt_erteilt(kennung), code)
        self.assertEqual(self.version(eintrag, schluessel), vorher)
        self.assertEqual(self.fortschreibungen(), [])
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT status FROM freigaben WHERE id = ?", (kennung,)).fetchone()["status"], "offen")
        return antwort


class S1675Buendelhinweis(Aufbau):
    def hinweise(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT id, an, status, inhalt FROM nachrichten WHERE von = 'planung' AND inhalt LIKE 'Bündelvorschlag%' ORDER BY an")]

    def test_s1739_hinweis_zum_kriterienantrag_ist_gekuerzt(self):
        self.einschalten()
        antrag = self.beantragt()["id"]
        vorschlag = {"regel": "PF-16", "kennung": "M-1", "text": "x" * 5000, "schwere": "mittel", "zitat": ""}
        kennung = self.ok(self.bericht(antrag, "bestanden", [vorschlag]))["id"]
        inhalt = self.hinweise()[0]["inhalt"]
        self.assertLessEqual(len(inhalt), 2000)
        self.assertIn(f"(Bericht {kennung})", inhalt)
        self.assertIn("[gekürzt]", inhalt)

    def test_bericht_zum_kriterienantrag_gibt_den_hinweis_ohne_wecken(self):
        self.einschalten()
        antrag = self.beantragt()["id"]
        vorschlag = {"regel": "PF-16", "kennung": "M-1", "text": "A und B gemeinsam testen, C nicht", "schwere": "mittel", "zitat": ""}
        self.nein(self.bericht(antrag, "nicht_bestanden", [vorschlag]), "urteil_abweichend")
        self.assertEqual(self.hinweise(), [], "Gegenfall: verweigerter Bericht")
        self.ok(self.bericht(antrag, "bestanden", [vorschlag]))
        hinweise = self.hinweise()
        self.assertEqual([(h["an"], h["status"]) for h in hinweise], [("stabs-agent", "offen"), ("unternehmensarchitekt", "offen")])
        self.assertIn("A und B gemeinsam testen, C nicht", hinweise[0]["inhalt"])
        with kern.lesen() as db:
            self.assertEqual(bus.weckende(db, [h["id"] for h in hinweise]), [])


class S691Schalter(Aufbau):
    def test_s691_aus_bleibt_aus(self):
        """Ausgeliefert (keine Zeile im Schalter) ist die neue Befugnis nicht erreichbar: Ein Feature-Kriterium erteilt der Architekt nicht
        (`nur_gruender_terminal`), der Bericht zu einem Kriterienantrag verweigert `k6_aus`, Schärfen läuft wie bisher mit E-PO und Prüfzelle, `kriterium_traegt`
        geht nach der Planfreigabe weiter (Entscheidung E1), es entsteht keine Fortschreibung."""
        self.assertIsNone(self.schalter())
        with self.als("einheit-a-po"):
            oben = self.ok(backlog.kriterium_aendern_beantragen(self.feature, self.f1, SCHAERFEN, "urteil", "schärfer"))
        self.assertEqual(self.nein(self.architekt_erteilt(oben["freigabe"]), "nur_gruender_terminal")["daten"]["ebene"], "feature")
        zustimmung = self.ok(self.zustimmen(oben["id"]))  # OPL-214 (S-1170): der E-PO stimmt einem Feature-Kriterium seiner Einheit zu (früher liegt_bei_gruender)
        self.assertEqual((zustimmung["wartet_auf"], zustimmung["freigabe"]), (["erteilung"], oben["freigabe"]))
        self.assertEqual(self.version(self.feature, self.f1), 1, "die Zustimmung allein fügt nichts ein")
        kennung = self.beantragt()["id"]
        self.nein(self.bericht(kennung), "k6_aus")
        self.ok(self.zustimmen(kennung))
        self.assertEqual(self.ok(self.zustimmen(kennung, "qs-pruefer-1"))["status"], "angenommen")
        self.assertEqual(self.version(self.alt), 2)
        self.sql("INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, gesetzt_von, ts) VALUES (?, 'f2', 1, 'Doku vorhanden', 'urteil', "
                 "'einheit-a-po', ?)", self.feature, kern.jetzt_iso())
        self.ok(self.traegt(self.story, "s1", f"{self.feature}:f2"))
        self.assertIn((f"{self.feature}:f2", 1), self.traeger(self.story, "s1"))
        self.assertEqual(self.fortschreibungen(), [])
        self.assertEqual([e for e in self.kette() if e["art"] == "planung.freigabe_fortgeschrieben"], [])

    def test_s691_kein_agentenweg_setzt_den_schalter(self):
        """Weder der Weg des Architekten (Chat, Dauerauftrag, Vollmacht) noch die Stab-Sitzung, ein Agent der Firma, das Sparring oder ein Wert in der
        Konfiguration schalten k6 ein oder aus."""
        for aufruf in (planpruefung.k6_einschalten_mensch, planpruefung.k6_ausschalten_mensch):
            for art in ("chat", "dauerauftrag", "vollmacht"):
                with self.subTest(aufruf=aufruf.__name__, art=art), kern.im_kontext(architekt(art)):
                    self.nein(aufruf("gruender", GRUND), "nur_gruender_terminal")
            for agent in ("stabs-agent", "unternehmensarchitekt", "einheit-a-po", PRUEFER):
                with self.subTest(aufruf=aufruf.__name__, agent=agent), self.als(agent):
                    self.nein(aufruf("gruender", GRUND), "nur_gruender_terminal")
            with self.als_sitzung("stabs-agent"), mock.patch.dict(os.environ, {"COASE_SITZUNG": "s-1"}):
                self.nein(aufruf("gruender", GRUND), "nur_gruender_terminal")
            with self.als(None):
                self.nein(aufruf("sparring", GRUND), "nur_gruender_terminal")
        kern.konfiguration_setzen(k6="an", kriterien_k6="an", kriterien_k6_schalter="an")
        self.assertIsNone(self.schalter())
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM kriterien_k6_schalter").fetchone()[0], 0)
        self.assertEqual([e for e in self.kette() if e["art"] == "planpruefer.k6_einschalten" and e["ergebnis"] == "DECIDED"], [])

    def test_s691_gruender_schaltet_ein_und_aus(self):
        """Nur der Gründer im eigenen Terminal schaltet, mit Grund; der Grund steht nicht in der Kette. Ausgeschaltet gilt wieder der bisherige Weg. Ein Stand,
        der nicht genau `an` ist, gilt als aus."""
        kennung = self.einschalten()
        self.assertEqual(self.schalter(), kennung)
        eintrag = self.letzter("planpruefer.k6_einschalten")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["id"], eintrag["daten"]["stand"]), ("mensch:gruender", kennung, "an"))
        self.assertNotIn(GRUND, json.dumps(eintrag["daten"], ensure_ascii=False))
        self.nein(self.traegt(self.alt, "s1", f"{self.feature}:{self.f1}", entfernen=True), "traegt_nur_ueber_k6")
        with self.als(None):
            self.ok(planpruefung.k6_ausschalten_mensch("gruender", "Befund"))
        self.assertIsNone(self.schalter())
        self.assertEqual(self.letzter("planpruefer.k6_ausschalten")["agent"], "mensch:gruender")
        self.nein(self.traegt(self.alt, "s1", f"{self.feature}:{self.f1}", entfernen=True), "traeger_gesperrt")
        for grund in ("", "  ", None):
            with self.subTest(grund=grund), self.als(None):
                self.nein(planpruefung.k6_einschalten_mensch("gruender", grund), "pflichtfeld_leer:grund")
        for stand in ("AN", "an ", "ein", ""):
            with self.subTest(stand=stand):
                self.sql("INSERT INTO kriterien_k6_schalter (id, stand, grund, mensch, ts) VALUES (?, ?, 'g', 'gruender', ?)", f"K6S-9{len(stand)}{stand.strip()}",
                         stand, kern.jetzt_iso())
                self.assertIsNone(self.schalter())

    def test_s691_ohne_planpruefer_bleibt_es_beim_bisherigen_weg(self):
        """Schalter an, aber der Planprüfer gilt nicht: kein Bericht (`planpruefer_ausgeschaltet`), am Feature weiter `nur_gruender_terminal`, `traegt` wie bisher."""
        self.einschalten()
        kennung = self.beantragt()["id"]
        with self.als("einheit-a-po"):
            oben = self.ok(backlog.kriterium_aendern_beantragen(self.feature, self.f1, SCHAERFEN, "urteil", "schärfer"))
        with mock.patch.object(planpruefung, "eingeschaltet", lambda db: False):
            self.nein(self.bericht(kennung), "planpruefer_ausgeschaltet")
            self.nein(self.architekt_erteilt(oben["freigabe"]), "nur_gruender_terminal")
            self.nein(self.traegt(self.alt, "s1", f"{self.feature}:{self.f1}", entfernen=True), "traeger_gesperrt")
        self.assertEqual(self.fortschreibungen(), [])


class S691Erteilung(Aufbau):
    def test_s691_schaerfen_durch_den_architekten_mit_pruefbericht(self):
        """k1: Schärfen eines Story-Kriteriums nach Z36-k6. Die Zustimmung des E-PO übernimmt nicht mehr (auch nicht mit der Prüfzelle), sie legt die Freigabe
        der Art kriterium an. Der Planprüfer berichtet zum Plan-Hash nach der Änderung, der Architekt erteilt, die Plattform schreibt die Planfreigabe fort.
        Genau vier Ketteneinträge, jeder mit Plan-Hash vorher und nachher."""
        self.einschalten()
        vorher = self.plan_hash()
        kennung = self.beantragt()["id"]
        zustimmung = self.ok(self.zustimmen(kennung))
        freigabe_id = zustimmung["freigabe"]
        self.assertEqual((zustimmung["status"], zustimmung["wartet_auf"], self.version(self.alt)), ("offen", ["architekt"], 1))
        self.nein(self.zustimmen(kennung, "qs-pruefer-1"), "liegt_bei_gruender")
        stand = self.stand(kennung)
        self.assertEqual((stand["vorher"], stand["planung"]), (vorher, self.p))
        self.assertNotEqual(stand["nachher"], vorher)
        self.assertEqual(self.plan_hash(), vorher, "die Vorschau ändert nichts")
        bericht = self.ok(self.bericht(kennung))
        self.assertEqual((bericht["urteil"], bericht["plan_hash"]), ("bestanden", stand["nachher"]))
        self.ok(self.architekt_erteilt(freigabe_id))
        self.assertEqual(self.version(self.alt), 2)
        self.assertEqual(self.plan_hash(), stand["nachher"], "derselbe Plan-Hash wie im Bericht")
        self.assertEqual(self.traeger(self.alt, "s1"), [(f"{self.feature}:{self.f1}", 2)])
        zeile = self.fortschreibungen()
        with kern.lesen() as db:
            beantragt = json.loads(db.execute("SELECT gegenstand FROM freigaben WHERE id = ?", (self.planfreigabe,)).fetchone()["gegenstand"])["plan_hash"]
            self.assertEqual(planpruefung.freigegebener_plan_hash(db, self.p), stand["nachher"])
            self.assertEqual(db.execute("SELECT status FROM kriterium_antraege WHERE id = ?", (kennung,)).fetchone()["status"], "angenommen")
        self.assertEqual(len(zeile), 1)
        self.assertEqual((zeile[0]["planung"], zeile[0]["planfreigabe"], zeile[0]["antrag"], zeile[0]["freigabe"], zeile[0]["pruefung"]),
                         (self.p, self.planfreigabe, kennung, freigabe_id, bericht["id"]))
        self.assertEqual((zeile[0]["plan_hash_alt"], zeile[0]["plan_hash_neu"]), (beantragt, stand["nachher"]))
        kette = self.k6_kette(kennung, freigabe_id)
        self.assertEqual(sorted(e["art"] for e in kette), sorted(K6_ARTEN))
        for e in kette:
            with self.subTest(art=e["art"]):
                self.assertEqual((e["daten"]["plan_hash_vorher"], e["daten"]["plan_hash_nachher"]), (vorher, stand["nachher"]))
        je_art = {e["art"]: e for e in kette}
        self.assertEqual(je_art["backlog.kriterium_zustimmen"]["agent"], "einheit-a-po")
        self.assertEqual(je_art["planung.pruefung"]["daten"]["id"], bericht["id"])
        erteilung = je_art["freigabe.erteilen"]
        self.assertEqual((erteilung["agent"], erteilung["fuer"], erteilung["daten"]["grundlage"], erteilung["daten"]["pruefung"]),
                         ("unternehmensarchitekt", "mensch:gruender", "k6", bericht["id"]))
        fortschreibung = je_art["planung.freigabe_fortgeschrieben"]
        self.assertEqual((fortschreibung["agent"], fortschreibung["art_akteur"]), ("planung", "plattform"))
        self.assertEqual((fortschreibung["daten"]["plan_hash_alt"], fortschreibung["daten"]["plan_hash_neu"], fortschreibung["daten"]["pruefung"]),
                         (beantragt, stand["nachher"], bericht["id"]))

    def test_s691_ersetzen_traegt_nur_ueber_k6_und_freigabe_erledigt(self):
        """k1: Ersetzen eines Story-Kriteriums nach Z36-k6. Die Träger nennt der T-PO als Teil des offenen Antrags; sie gehen in den Plan-Hash nach der Änderung
        ein und wirken erst mit der Erteilung. Die Freigabe der Art kriterium, die bei Gruender offen war, ist mit der Erteilung des Architekten erledigt und
        nicht doppelt da."""
        self.einschalten()
        self.sql("INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, gesetzt_von, ts) VALUES (?, 'f2', 1, 'Doku vorhanden', 'urteil', "
                 "'einheit-a-po', ?)", self.feature, kern.jetzt_iso())
        kennung = self.beantragt(messbar="Ladezeit unter 2 s", pruefart="zahl")["id"]
        self.assertEqual(self.ok(self.traegt(self.alt, "s1", f"{self.feature}:f2"))["vorgemerkt"], True)
        self.assertEqual(self.traeger(self.alt, "s1"), [(f"{self.feature}:{self.f1}", 1)], "wirksam erst mit der Erteilung")
        self.assertTrue(self.ok(self.traegt(self.alt, "s1", f"{self.feature}:f2"))["schon_da"])
        freigabe_id = self.ok(self.zustimmen(kennung))["freigabe"]
        self.ok(self.bericht(kennung))
        nachher = self.stand(kennung)["nachher"]
        self.ok(self.architekt_erteilt(freigabe_id))
        self.assertEqual(self.version(self.alt), 2)
        self.assertEqual(self.traeger(self.alt, "s1"), [(f"{self.feature}:{self.f1}", 2), (f"{self.feature}:f2", 2)])
        self.assertEqual(self.plan_hash(), nachher)
        with kern.lesen() as db:
            zeilen = [dict(z) for z in db.execute("SELECT id, status, mensch FROM freigaben WHERE art = 'kriterium'")]
        self.assertEqual(zeilen, [{"id": freigabe_id, "status": "erteilt", "mensch": "gruender"}])
        self.assertEqual(sorted(e["art"] for e in self.k6_kette(kennung, freigabe_id)), sorted(K6_ARTEN))

    def test_s691_feature_kriterium_durch_den_architekten(self):
        """k1: Auch ein Feature-Kriterium; die Freigabe entsteht schon beim Antrag. Nachbesserung, Befund 2: Den Antrag stellt dort der E-PO selbst, seine
        Zustimmung zum eigenen Antrag zählt nicht (`antragsteller_stimmt_nicht_zu`). Ohne eine andere Zustimmung erteilt der Architekt nicht
        (`zustimmung_e_po_fehlt`), trotz bestandenem Bericht; Gruender entscheidet im eigenen Terminal wie bisher, die Träger bleiben an der neuen Fassung."""
        self.einschalten()
        with self.als("einheit-a-po"):
            oben = self.ok(backlog.kriterium_aendern_beantragen(self.feature, self.f1, SCHAERFEN, "urteil", "schärfer"))
        self.nein(self.zustimmen(oben["id"]), "antragsteller_stimmt_nicht_zu")
        self.ok(self.bericht(oben["id"]))
        self.nicht_erteilt(oben["freigabe"], "zustimmung_e_po_fehlt", self.feature, self.f1)
        self.ok(self.erteilen(oben["freigabe"]))
        self.assertEqual(self.version(self.feature, self.f1), 2)
        self.assertEqual(self.traeger(self.feature, self.f1), [(f"{self.ziel}:k1", 2)])


class S691Negativ(Aufbau):
    """Die sieben Negativfälle aus k1, je ein Test."""

    def test_s691_negativ_hash_der_zielkriterien_ungleich(self):
        """Ein Antrag an einem Zielkriterium ändert die Menge der Zielkriterien: `zielkriterien_hash_ungleich`."""
        self.einschalten()
        with self.als("stabs-agent"):
            oben = self.ok(backlog.kriterium_aendern_beantragen(self.ziel, "k1", "Umsatz > 0, je Monat", "zahl", "schärfer"))
        self.nicht_erteilt(oben["freigabe"], "zielkriterien_hash_ungleich", self.ziel, "k1")

    def test_s691_negativ_ohne_zustimmung_des_e_po(self):
        self.einschalten()
        with self.als("einheit-a-po"):
            oben = self.ok(backlog.kriterium_aendern_beantragen(self.feature, self.f1, SCHAERFEN, "urteil", "schärfer"))
        self.ok(self.bericht(oben["id"]))
        self.nicht_erteilt(oben["freigabe"], "zustimmung_e_po_fehlt", self.feature, self.f1)

    def test_s691_negativ_nicht_freigegebenes_ziel(self):
        kennung, freigabe_id = self.bereit_zur_erteilung()
        self.ok(self.bericht(kennung))
        self.sql("UPDATE eintraege SET status = 'entwurf' WHERE id = ?", self.ziel)
        self.nicht_erteilt(freigabe_id, "ziel_nicht_freigegeben")

    def test_s691_negativ_zielkriterium_ohne_traeger(self):
        """Der Antrag nimmt dem Zielkriterium seinen einzigen Träger: `zielkriterium_ohne_traeger`, schon vor dem Bericht. Nur ein Feature-Kriterium trägt ein
        Zielkriterium; dort stellt der E-PO den Antrag selbst und stimmt ihm nicht zu (Nachbesserung, Befund 2). Die Zustimmung einer zweiten Stimme setzt
        deshalb die Fixture, damit die Prüfung (b) nach der Zustimmung erreicht wird."""
        self.einschalten()
        with self.als("einheit-a-po"):
            oben = self.ok(backlog.kriterium_aendern_beantragen(self.feature, self.f1, SCHAERFEN, "urteil", "schärfer"))
        self.ok(self.traegt(self.feature, self.f1, f"{self.ziel}:k1", entfernen=True, wer="einheit-a-po"))
        self.sql("UPDATE kriterium_antraege SET e_po = 'zweite-stimme', e_po_ts = ? WHERE id = ?", kern.jetzt_iso(), oben["id"])
        antwort = self.nicht_erteilt(oben["freigabe"], "zielkriterium_ohne_traeger", self.feature, self.f1)
        self.assertEqual(antwort["daten"]["kriterien"], [f"{self.ziel}:k1"])
        self.assertEqual(self.traeger(self.feature, self.f1), [(f"{self.ziel}:k1", 1)])

    def test_s691_negativ_ohne_pruefbericht(self):
        _, freigabe_id = self.bereit_zur_erteilung()
        self.nicht_erteilt(freigabe_id, "pruefung_fehlt")

    def test_s691_negativ_pruefbericht_zu_anderem_plan_hash(self):
        kennung, freigabe_id = self.bereit_zur_erteilung()
        self.ok(self.bericht(kennung))
        self.sql("UPDATE eintraege SET braucht = 'anders' WHERE id = ?", self.story)
        self.nicht_erteilt(freigabe_id, "pruefung_anderer_plan")

    def test_s691_negativ_traegt_ohne_k6(self):
        """Nach der Planfreigabe ändert sich `traegt` ohne offenen Antrag auf das Kriterium nicht: `traegt_nur_ueber_k6`, weder Hinzufügen noch Entfernen."""
        self.einschalten()
        self.sql("INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, gesetzt_von, ts) VALUES (?, 'f2', 1, 'Doku vorhanden', 'urteil', "
                 "'einheit-a-po', ?)", self.feature, kern.jetzt_iso())
        vorher = self.traeger(self.story, "s1")
        self.nein(self.traegt(self.story, "s1", f"{self.feature}:f2"), "traegt_nur_ueber_k6")
        self.nein(self.traegt(self.story, "s1", f"{self.feature}:{self.f1}", entfernen=True), "traegt_nur_ueber_k6")
        self.nein(self.traegt(self.feature, self.f1, f"{self.ziel}:k1", entfernen=True, wer="einheit-a-po"), "traegt_nur_ueber_k6")
        self.assertEqual(self.traeger(self.story, "s1"), vorher)
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM kriterium_k6_traeger").fetchone()[0], 0)


def befehl(*argumente):
    """Ein Aufruf der CLI im selben Prozess, in einer eigenen Kopie des Kontexts (wie in test_s487_option_b). Liefert die Ausgabe."""
    ausgabe = io.StringIO()
    with contextlib.redirect_stdout(ausgabe):
        contextvars.copy_context().run(cli.main, list(argumente))
    return ausgabe.getvalue()


class S691Befunde(Aufbau):
    """Nachbesserung zu S-691: je Befund der blinden Prüfung ein Test, der am Stand davor rot ist."""

    @contextlib.contextmanager
    def sitzung(self):
        """Die Session des Architekten: Claude Code außerhalb der Firma."""
        werte = {k: v for k, v in os.environ.items() if k not in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ", "COASE_SITZUNG")}
        with mock.patch.dict(os.environ, {**werte, "CLAUDECODE": "1"}, clear=True), kern.im_kontext(None):
            yield

    def test_s691_befund_1_terminalweg_des_gruenders(self):
        """Befund 1: Der Gründer schaltet k6 im eigenen Terminal mit `./firma planpruefer k6-einschalten|k6-ausschalten --grund …`; das Einschalten ist seine
        Mandatsfreigabe R-35. Der Weg des Architekten über denselben Befehl verweigert `nur_gruender_terminal`, und der Befehl steht in
        `handlung_weg.CLI_NUR_GRUENDER`."""
        self.assertIn("planpruefer.k6-einschalten", handlung_weg.CLI_NUR_GRUENDER)
        self.assertIn("planpruefer.k6-ausschalten", handlung_weg.CLI_NUR_GRUENDER)
        with self.sitzung():
            text = befehl("planpruefer", "k6-einschalten", "--grund", GRUND, "--als", "architekt", "--chat-klausel", "Schalte k6 ein.",
                          "--chat-zeit", kern.jetzt_iso(), "--chat-sitzung", "s-1")
        self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
        self.assertIsNone(self.schalter())
        with self.als(None):
            text = befehl("planpruefer", "k6-einschalten", "--grund", GRUND, "--mensch", "gruender")
        self.assertTrue(text.startswith("DECIDED"), text)
        kennung = self.schalter()
        self.assertIsNotNone(kennung)
        eintrag = self.letzter("planpruefer.k6_einschalten")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["id"], eintrag["daten"]["stand"]), ("mensch:gruender", kennung, "an"))
        self.assertIn("./firma planpruefer k6-einschalten", planpruefung.K6_ERSATZ)
        with self.als(None):
            text = befehl("planpruefer", "k6-ausschalten", "--grund", "Befund", "--mensch", "gruender")
        self.assertTrue(text.startswith("DECIDED"), text)
        self.assertIsNone(self.schalter())
        self.assertEqual(self.letzter("planpruefer.k6_ausschalten")["agent"], "mensch:gruender")

    def test_s691_befund_2_e_po_stimmt_dem_eigenen_antrag_nicht_zu(self):
        """Befund 2: Am Feature stellt der E-PO den Antrag selbst. Seine Zustimmung dazu verweigert `antragsteller_stimmt_nicht_zu`, und der Architekt erteilt
        auch mit bestandenem Bericht nicht (`zustimmung_e_po_fehlt`). Eine Zustimmung des Antragstellers aus einem älteren Stand zählt ebenso nicht."""
        self.einschalten()
        with self.als("einheit-a-po"):
            oben = self.ok(backlog.kriterium_aendern_beantragen(self.feature, self.f1, SCHAERFEN, "urteil", "schärfer"))
        antwort = self.nein(self.zustimmen(oben["id"]), "antragsteller_stimmt_nicht_zu")
        self.assertEqual(antwort["daten"]["von"], "einheit-a-po")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT e_po FROM kriterium_antraege WHERE id = ?", (oben["id"],)).fetchone()["e_po"], "")
        self.ok(self.bericht(oben["id"]))
        self.nicht_erteilt(oben["freigabe"], "zustimmung_e_po_fehlt", self.feature, self.f1)
        self.sql("UPDATE kriterium_antraege SET e_po = 'einheit-a-po', e_po_ts = ? WHERE id = ?", kern.jetzt_iso(), oben["id"])
        self.nicht_erteilt(oben["freigabe"], "zustimmung_e_po_fehlt", self.feature, self.f1)
        self.assertEqual([e for e in self.kette() if e["art"] == "planung.freigabe_fortgeschrieben"], [])

    def test_s691_befund_3_gleicher_neuer_antrag_bleibt_nicht_blockiert(self):
        """Befund 3: Ein Antrag bekommt seinen Bericht und wird danach zurückgezogen; ein inhaltsgleicher neuer Antrag ergibt denselben Plan-Hash nach der
        Änderung. Ein zweiter Bericht zu diesem Stand bleibt `pruefung_bereits_da` (je Planung, Plan-Hash, Eingabepaket und Prüfer einer), und die Erteilung
        findet den Bericht zum Stand: Der Architekt erteilt den neuen Antrag, die Fortschreibung nennt diesen Bericht. Ohne jeden Bericht bleibt es
        `pruefung_fehlt`."""
        self.einschalten()
        erster = self.beantragt()["id"]
        nachher = self.stand(erster)["nachher"]
        bericht = self.ok(self.bericht(erster))
        with self.als("a1-po"):
            self.ok(backlog.kriterium_ablehnen(erster, "zurückgezogen"))
        zweiter = self.beantragt()["id"]
        self.assertEqual(self.stand(zweiter)["nachher"], nachher, "inhaltsgleich: derselbe Plan-Hash nach der Änderung")
        freigabe_id = self.ok(self.zustimmen(zweiter))["freigabe"]
        self.nein(self.bericht(zweiter), "pruefung_bereits_da")
        self.ok(self.architekt_erteilt(freigabe_id))
        self.assertEqual(self.version(self.alt), 2)
        self.assertEqual(self.plan_hash(), nachher)
        zeile = self.fortschreibungen()
        self.assertEqual((len(zeile), zeile[0]["antrag"], zeile[0]["pruefung"]), (1, zweiter, bericht["id"]))
        self.assertEqual(self.letzter("freigabe.erteilen")["daten"]["pruefung"], bericht["id"])


class S691BefundeAusserhalbK6(Aufbau):
    """Nachbesserung 2 zu S-691, Befund 1."""

    def test_s691_befund_1_bisheriger_architektenweg_ausserhalb_der_planfreigabe(self):
        """Befund 1: Eine Freigabe der Art kriterium ist auf dem bisherigen Weg entstanden (Ersetzen, E-PO, Freigabe bei Gruender), danach steht die Planung
        nicht mehr nach der Freigabe (hier: zurück in Phase B, wie nach einem Impuls). Bei Schalter an und geltendem Planprüfer gilt k6 für den Eintrag
        nicht (`k6_planung` None), also auch nicht für die Erteilung (`k6_weg` None): Der Architekt übernimmt wie bisher (E16-03), ohne
        `planung_nicht_freigegeben`, ohne Prüfbericht und ohne Fortschreibung."""
        kennung = self.beantragt(messbar="Ladezeit unter 2 s", pruefart="zahl")["id"]
        zustimmung = self.ok(self.zustimmen(kennung))
        self.assertNotIn("k6", zustimmung)
        self.sql("UPDATE planungen SET status = 'einheiten' WHERE id = ?", self.p)
        self.einschalten()
        with kern.transaktion() as db:
            antrag = backlog._antrag(db, kennung)
        self.ok(self.architekt_erteilt(zustimmung["freigabe"]))
        self.assertEqual(self.version(self.alt), 2)
        self.assertEqual(self.fortschreibungen(), [])
        self.assertNotIn("grundlage", self.letzter("freigabe.erteilen")["daten"])
        self.assertEqual([e for e in self.kette() if e["art"] == "planung.freigabe_fortgeschrieben"], [])
        with kern.lesen() as db:
            self.assertTrue(planpruefung.gilt(db, self.p))
            self.assertIsNone(planpruefung.k6_planung(db, self.alt))
            with kern.im_kontext(architekt("chat")):
                self.assertIsNone(planpruefung.k6_weg(db, antrag))


class S691BefundeDeckung(Aufbau):
    def test_s691_befund_2_zielkriterium_schon_vorher_ohne_traeger(self):
        """Befund 2, A2 (b) „Jedes Zielkriterium hat danach mindestens ein tragendes Kriterium“: Ein Kann-Kriterium am Ziel, das schon vor dem Antrag keinen
        Träger hat (und weder erfüllt noch vererbt noch zurückgestellt ist), hält die Erteilung auf, auch wenn der Antrag selbst keine Deckung wegnimmt:
        `zielkriterium_ohne_traeger` mit genau diesem Kriterium, trotz Zustimmung des E-PO und bestandenem Bericht."""
        self.sql("INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, stufe, gesetzt_von, ts) VALUES (?, 'k2', 1, 'Kunden loben', "
                 "'urteil', 'kann', 'stabs-agent', ?)", self.ziel, kern.jetzt_iso())
        kennung, freigabe_id = self.bereit_zur_erteilung()
        stand = self.stand(kennung)
        self.assertEqual(stand["tragend_vorher"] - stand["tragend_nachher"], set(), "der Antrag nimmt keine Deckung weg")
        self.assertEqual(stand["luecken_nachher"] - stand["luecken_vorher"], set(), "und reißt keine neue Muss-Lücke")
        self.ok(self.bericht(kennung))
        antwort = self.nicht_erteilt(freigabe_id, "zielkriterium_ohne_traeger")
        self.assertEqual(antwort["daten"]["kriterien"], [f"{self.ziel}:k2"])

    def test_s691_befund_2_gedecktes_zielkriterium_haelt_nicht_auf(self):
        """Befund 2, Gegenprobe: Trägt ein Feature-Kriterium das Kann-Kriterium, erteilt der Architekt wie bisher."""
        self.sql("INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, stufe, gesetzt_von, ts) VALUES (?, 'k2', 1, 'Kunden loben', "
                 "'urteil', 'kann', 'stabs-agent', ?)", self.ziel, kern.jetzt_iso())
        with kern.lesen() as db:
            version = db.execute("SELECT version FROM kriterien WHERE eintrag = ? AND schluessel = ?", (self.feature, self.f1)).fetchone()[0]
        self.sql("INSERT INTO kriterium_traeger (eintrag, schluessel, version, traeger, traeger_version, von, ts) VALUES (?, ?, ?, ?, 1, 'einheit-a-po', ?)",
                 self.feature, self.f1, version, f"{self.ziel}:k2", kern.jetzt_iso())
        kennung, freigabe_id = self.bereit_zur_erteilung()
        self.ok(self.bericht(kennung))
        self.ok(self.architekt_erteilt(freigabe_id))
        self.assertEqual(self.version(self.alt), 2)
        self.assertEqual(len(self.fortschreibungen()), 1)


WERKZEUG_NAMEN = ("planpruefung_kriterium_lesen", "pruefung_kriterium_abgeben")


class S691BefundeWerkzeug(Aufbau):
    """Nachbesserung 3 zu S-691, Befunde 1 und 2: Der Planprüfer hat einen Agentenweg zum Bericht nach k6, die Werkzeuge `planpruefung_kriterium_lesen` und
    `pruefung_kriterium_abgeben` an der Plattform backlog. Sie hängen an denselben Schaltern des Gründers wie S-485 (`planpruefung.werkzeug_an`) und S-691
    (`k6_schalter`); ausgeliefert ist keiner an, eingeschaltet wird nur in der Fixture über den Weg des Gründers. Einen neuen Schalter gibt es nicht."""

    def werkzeug_ein(self):
        with self.als(None):
            self.ok(planpruefung.werkzeug_einschalten_mensch("gruender", "Fixture"))

    def werkzeug_aus(self):
        with self.als(None):
            self.ok(planpruefung.werkzeug_ausschalten_mensch("gruender", "Befund im Betrieb"))

    def im_lauf(self, lauf="L-s691"):
        """S-1674: Der Lesestand hängt am Lauf, den sonst der Launcher setzt."""
        return mock.patch.dict(os.environ, {"COASE_RUN": lauf})

    def lesen_werkzeug(self, antrag, agent=PRUEFER, seite=0, lauf="L-s691"):
        with self.als(agent), self.im_lauf(lauf):
            return backlog.planpruefung_kriterium_lesen(antrag, seite)

    def argumente(self, antrag, eingabe=None, urteil="bestanden"):
        paket = self.stand(antrag)["paket"]
        return (antrag, planpruefer.eingabe_sha256(paket) if eingabe is None else eingabe,
                {"planung": self.p, "plan_hash": paket["plan_hash"], "urteil": urteil, "befunde": []})

    def abgeben_werkzeug(self, antrag, agent=PRUEFER, eingabe=None, lauf="L-s691"):
        argumente = self.argumente(antrag, eingabe)
        with self.als(agent), self.im_lauf(lauf):
            return backlog.pruefung_kriterium_abgeben(*argumente)

    def berichte(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM planpruefungen").fetchone()[0]

    def angeboten(self):
        """Die Werkzeuge aus WERKZEUG_NAMEN, die der Server der Plattform backlog anbietet (wie test_s485_rechte)."""
        with mock.patch("mcp_stdio.bedienen") as bedienen, mock.patch("sys.stderr"):
            code = contextvars.copy_context().run(server.main, ["backlog"])
        self.assertEqual(code, 0)
        return {w.werkzeug["name"] for w in bedienen.call_args.args[1]} & set(WERKZEUG_NAMEN)

    def test_s691_befund_werkzeuge_an_der_plattform_backlog_und_in_der_positivliste(self):
        """Am Stand davor gab es kein Werkzeug und keinen Befehl zu `pruefung_kriterium_abgeben` (Docstring „Kein Werkzeug und kein Befehl ruft das auf“)."""
        werkzeuge = {f.werkzeug["name"]: f for f in backlog.WERKZEUGE}
        self.assertLessEqual(set(WERKZEUG_NAMEN), set(werkzeuge))
        self.assertLessEqual(set(WERKZEUG_NAMEN), set(profile.werkzeug_positivliste()["backlog"]))
        self.assertEqual([werkzeuge[n].werkzeug["liest"] for n in WERKZEUG_NAMEN], [False, False], "die Vorschau schreibt in einem Sicherungspunkt")
        self.assertEqual([werkzeuge[n].werkzeug["inputSchema"]["required"] for n in WERKZEUG_NAMEN], [["antrag_id"], ["antrag_id", "eingabe_sha256", "ergebnis"]])
        self.assertEqual(werkzeuge["pruefung_kriterium_abgeben"].werkzeug["inputSchema"]["properties"]["ergebnis"]["type"], "object")
        self.assertEqual(self.angeboten(), set(WERKZEUG_NAMEN), "der Server bietet beide an; ausgeliefert verweigern sie")

    def test_s691_befund_ausgeliefert_ist_kein_werkzeug_erreichbar(self):
        """aus bleibt aus: Ohne den Schalter des Werkzeugs verweigern beide `planpruefer_werkzeug_aus`, vor jeder anderen Prüfung, auch bei k6 an. Mit dem
        Werkzeug an und k6 aus verweigern sie `k6_aus`. Es entsteht kein Bericht."""
        kennung = self.beantragt()["id"]
        with self.als("fremd"):
            self.nein(backlog.pruefung_kriterium_abgeben(kennung, "a" * 64, {}), "unbekannte_identitaet")
            self.nein(backlog.planpruefung_kriterium_lesen(kennung), "unbekannte_identitaet")
        for agent in (PRUEFER, "a1-po", kern.STAB_AGENT):
            with self.subTest(agent=agent):
                self.nein(self.lesen_werkzeug(kennung, agent), planpruefung.WERKZEUG_AUS)
                self.nein(self.abgeben_werkzeug(kennung, agent), planpruefung.WERKZEUG_AUS)
        with self.als(PRUEFER):
            self.nein(backlog.planpruefung_kriterium_lesen("KA-999"), planpruefung.WERKZEUG_AUS)
            self.nein(backlog.pruefung_kriterium_abgeben("KA-999", "a" * 64, {}), planpruefung.WERKZEUG_AUS)
        self.einschalten()
        self.nein(self.lesen_werkzeug(kennung), planpruefung.WERKZEUG_AUS)
        self.nein(self.abgeben_werkzeug(kennung), planpruefung.WERKZEUG_AUS)
        with self.als(None):
            self.ok(planpruefung.k6_ausschalten_mensch("gruender", "Befund"))
        self.werkzeug_ein()
        self.nein(self.lesen_werkzeug(kennung), "k6_aus")
        self.nein(self.abgeben_werkzeug(kennung), "k6_aus")
        self.assertEqual(self.berichte(), 0)
        self.assertEqual([e for e in self.kette() if e["art"] == "planung.pruefung" and e["ergebnis"] != "REFUSED"], [])

    def test_s691_befund_kette_ueber_die_werkzeuge(self):
        """Das Szenario des Befunds 2 auf dem Agentenweg: Beide Schalter an, T-PO beantragt das Schärfen, E-PO stimmt zu, der Planprüfer liest das Paket nach
        der Änderung und gibt seinen Bericht über das Werkzeug ab, der Architekt erteilt ohne `pruefung_fehlt`. Die vier Ketteneinträge nach k6 bleiben vier;
        dazu hält jedes Werkzeug seinen Weg fest wie `backlog.pruefung_abgeben` (S-485)."""
        self.werkzeug_ein()
        kennung, freigabe_id = self.bereit_zur_erteilung()
        stand = self.stand(kennung)
        gelesen = self.ok(self.lesen_werkzeug(kennung))
        self.assertEqual((gelesen["antrag"], gelesen["planung"], gelesen["plan_hash"], gelesen["plan_hash_vorher"], gelesen["geprueft"]),
                         (kennung, self.p, stand["nachher"], stand["vorher"], False))
        self.assertEqual(gelesen["eingabe_sha256"], planpruefer.eingabe_sha256(stand["paket"]))
        self.assertEqual(planpruefer.eingabe_sha256(gelesen["paket"]), gelesen["eingabe_sha256"], "genau das Paket, an das der Bericht gebunden ist")
        self.assertEqual([r["id"] for r in gelesen["regeln"]], [r["id"] for r in planpruefer.checkliste()["regeln"]])
        self.assertEqual(self.plan_hash(), stand["vorher"], "das Lesen ändert nichts")
        self.assertEqual(self.version(self.alt), 1)
        lesen = self.letzter("backlog.planpruefung_kriterium_lesen")
        self.assertEqual((lesen["agent"], lesen["daten"]["antrag"], lesen["daten"]["plan_hash"], lesen["daten"]["weg"]), (PRUEFER, kennung, stand["nachher"], "werkzeug"))
        bericht = self.ok(self.abgeben_werkzeug(kennung))
        self.assertEqual((bericht["urteil"], bericht["plan_hash"]), ("bestanden", stand["nachher"]))
        self.assertTrue(self.ok(self.lesen_werkzeug(kennung))["geprueft"])
        werkzeug, verb = self.letzter("backlog.pruefung_kriterium_abgeben"), self.letzter("planung.pruefung")
        self.assertEqual((werkzeug["agent"], werkzeug["daten"]["id"], werkzeug["daten"]["antrag"], werkzeug["daten"]["weg"]), (PRUEFER, bericht["id"], kennung, "werkzeug"))
        self.assertEqual((verb["agent"], verb["daten"]["wer"], verb["daten"]["antrag"], verb["daten"]["id"]), (PRUEFER, PRUEFER, kennung, bericht["id"]))
        self.ok(self.architekt_erteilt(freigabe_id))
        self.assertEqual(self.version(self.alt), 2)
        self.assertEqual(self.plan_hash(), stand["nachher"])
        self.assertEqual([z["pruefung"] for z in self.fortschreibungen()], [bericht["id"]])
        self.assertEqual(sorted(e["art"] for e in self.k6_kette(kennung, freigabe_id)), sorted(K6_ARTEN))

    def test_s691_befund_werkzeug_haelt_die_pruefungen_des_verbs(self):
        self.werkzeug_ein()
        kennung, _ = self.bereit_zur_erteilung()
        self.nein(self.abgeben_werkzeug(kennung, "a1-autor-2"), "nur_planpruefer")
        self.nein(self.lesen_werkzeug(kennung, "a1-autor-2"), "nur_planpruefer")
        for agent in ("a1-po", kern.STAB_AGENT):
            with self.subTest(agent=agent):
                self.nein(self.abgeben_werkzeug(kennung, agent), "pruefer_nicht_unabhaengig")
                self.nein(self.lesen_werkzeug(kennung, agent), "pruefer_nicht_unabhaengig")
        for wert in ("", "b" * 64):
            self.nein(self.abgeben_werkzeug(kennung, eingabe=wert), "pruefung_eingabe_abweichend")
        with mock.patch.object(planpruefung, "eingeschaltet", lambda db: False):
            self.nein(self.abgeben_werkzeug(kennung), "planpruefer_ausgeschaltet")
            self.nein(self.lesen_werkzeug(kennung), "planpruefer_ausgeschaltet")
        self.sql("UPDATE planpruefer_identitaeten SET widerrufen = ?", kern.jetzt_iso())
        self.nein(self.abgeben_werkzeug(kennung), "nur_planpruefer")
        self.sql("UPDATE planpruefer_identitaeten SET widerrufen = ''")
        self.assertEqual(self.berichte(), 0)
        self.ok(self.lesen_werkzeug(kennung))  # S-1674: ohne Lesen kein Bericht
        self.ok(self.abgeben_werkzeug(kennung))
        self.nein(self.abgeben_werkzeug(kennung), "pruefung_bereits_da")
        self.assertEqual(self.berichte(), 1)

    def test_s691_befund_verb_im_mcp_prozess_verweigert_bei_werkzeug_aus(self):
        """Wie S-485 (Befund 1): Der Schalter des Werkzeugs hängt an der Wirkung für jeden Aufruf über MCP, auch für das Verb selbst oder ein späteres
        zweites Werkzeug darauf. Der Weg ohne MCP bleibt, wie er ist."""
        kennung, _ = self.bereit_zur_erteilung()
        argumente = self.argumente(kennung)

        def verb():
            with self.als(PRUEFER):
                return planpruefung.pruefung_kriterium_abgeben(*argumente)

        def im_server(aufruf):
            def lauf():
                kern.einstieg("mcp", "backlog")
                self.assertTrue(kern.im_mcp_aufruf())
                return aufruf()
            return contextvars.copy_context().run(lauf)

        self.nein(im_server(verb), planpruefung.WERKZEUG_AUS)
        self.assertEqual(self.berichte(), 0)
        self.werkzeug_ein()
        self.ok(self.lesen_werkzeug(kennung))  # S-1674: auch das Verb über MCP braucht das Lesen
        with self.im_lauf():
            self.assertEqual(self.ok(im_server(verb))["urteil"], "bestanden")
        self.assertEqual(self.berichte(), 1)

    def test_s691_befund_nach_ausschalten_verweigern_die_werkzeuge_sofort(self):
        """Widerruf: `./firma planpruefer werkzeug-ausschalten` nimmt beide Werkzeuge sofort zurück, `./firma planpruefer k6-ausschalten` ebenso."""
        self.werkzeug_ein()
        kennung, _ = self.bereit_zur_erteilung()
        self.ok(self.lesen_werkzeug(kennung))
        self.werkzeug_aus()
        self.nein(self.lesen_werkzeug(kennung), planpruefung.WERKZEUG_AUS)
        self.nein(self.abgeben_werkzeug(kennung), planpruefung.WERKZEUG_AUS)
        self.werkzeug_ein()
        with self.als(None):
            self.ok(planpruefung.k6_ausschalten_mensch("gruender", "Befund"))
        self.nein(self.lesen_werkzeug(kennung), "k6_aus")
        self.nein(self.abgeben_werkzeug(kennung), "k6_aus")
        self.assertEqual(self.berichte(), 0)


if __name__ == "__main__":
    unittest.main()
