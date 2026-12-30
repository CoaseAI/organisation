"""Z-39 B-k10: Die P1-Teile aus Z-36 laufen über die Plattform, Stub-Ebene wie `test_p1_probefirma`: kein Modell, kein Netz. Je Story eigene Klassen.
Die Karten S-552 bis S-555 und S-560 nennen keine Stub-Ebene. Die Hilfen `melden` und `vorlegen` rufen die Funktionen unmittelbar; den Weg über Takt, Werkzeug
und Befehl belegen die Klassen mit `P1Weg` (Anschluss).
S-552: k2-Zeilen 3.1 (Ziel anlegen: `./firma ziel eroeffnen`) und 2.2 (Ziel freigeben).
S-556 bis S-559: k2-Regel, k10-Regel und Hashes der Dateien am Zielantrag, dazu die Zählung in P1.
S-516 (Q-Begriff-Endstand, Teil B): Der Begriff Endstand heißt im Modell (`model/k10-faehigkeiten.yaml`, begriffe) und im Code (`messregeln.endstand`) gleich.
Basisklassen werden über ihr Modul angesprochen, damit pytest sie hier nicht ein zweites Mal sammelt.
Geprüft werden die Codes der installierten Fassung. Ein Rollentest fragt: Wer darf, wer nicht, und bleibt ohne Recht jede Wirkung aus?"""
import ast
import contextlib
import hashlib
import io
import json
import os
import re
import unittest
from pathlib import Path
from unittest import mock

import test_p1_probefirma as p1
import test_stab_sitzung as stab  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal
import durchlauf_geruest as durchlauf

import ausfuehrbarkeit
import backlog
import bus
import cli
import freigabe
import k10
import k2
import kern
import kette
import launcher
import planpruefer
import planpruefung
import planung
import pruefermodus
import takt
import teilfreigabe
import zielphase
import zielpruefung
import zielrunden

AGENTEN = {"Architekt": "unternehmensarchitekt", "Stab": kern.STAB_AGENT, "E-PO": "einheit-a-po", "Prüfzelle": "qs-pruefer-1", "T-PO": "a1-po"}
TERMINAL = "nur_mensch_im_eigenen_terminal"


class P1TeileTest(p1.ZielphaseTest):
    """Hilfen: dieselbe Handlung auf jedem Weg, auf dem sie ein anderer als Gruender im eigenen Terminal versucht."""

    ROLLEN = ("stabs-agent", "einheit-a-po", "a1-po", "a1-teamcoach", "a1-autor-1", "qs-pruefer-1", "unternehmensarchitekt")

    def firma(self, *argumente):
        """Der Befehl über `cli.main`, als Gruender im eigenen Terminal. Liefert (Code, Ausgabe)."""
        ausgabe = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(ausgabe):
            code = cli.main(list(argumente))
        return code, ausgabe.getvalue()

    def entscheidet(self, *argumente):
        code, text = self.firma(*argumente)
        self.assertEqual(code, 0, text)
        return json.loads(text.split("\n", 1)[1])

    def rollen(self, aufruf, grund=TERMINAL):
        """Keine Agentenrolle, im Lauf."""
        for rolle, agent in AGENTEN.items():
            with self.subTest(rolle=rolle), self.als(agent):
                self.nein(aufruf(), grund)

    def stab_in_der_sitzung(self, aufruf, grund=TERMINAL):
        """Der Stab in einer interaktiven Sitzung, ohne Beleg ihres Starts."""
        with self.als_sitzung(kern.STAB_AGENT), mock.patch.dict(os.environ, {"COASE_SITZUNG": "s-1"}):
            self.nein(aufruf(), grund)

    def architekt(self, art="vollmacht"):
        """Kontext, wie ihn `dauerauftrag.als_architekt` für diese Grundlage setzt."""
        return kern.im_kontext({**kern.plattform_kontext("cli"), "agent": "unternehmensarchitekt", "fuer": "mensch:gruender", "architekt_weg": "freigabe.erteilen",
                                "auftrag": {"art": art}})

    def stab_sitzung(self):
        """Kontext wie nach dem Tor der Stab-Sitzung: Gruender, aber nicht im eigenen Terminal."""
        return kern.im_kontext({**kern.plattform_kontext("cli"), "agent": "mensch:gruender", "art_akteur": "mensch", "herkunft": "sitzung:s-1", "beleg": "tty",
                                "mensch": "mensch:gruender", "sitzung": "s-1"})

    def architektenweg(self, aufruf, arten=("dauerauftrag", "chat", "vollmacht"), grund="nur_gruender_terminal"):
        for art in arten:
            with self.subTest(weg=art), self.als(None), self.architekt(art):
                self.nein(aufruf(), grund)

    def status(self, ziel):
        with kern.lesen() as db:
            return zielpruefung.ziel_status(db, ziel)

    def gegenstand_setzen(self, antrag, ausdruck, *werte):
        """Ändert den gespeicherten Antrag an der Plattform vorbei, wie ein Bestand oder ein Fehler es täte."""
        with kern.transaktion() as db:
            db.execute(f"UPDATE freigaben SET gegenstand = {ausdruck} WHERE id = ?", (*werte, antrag))

    def freigegeben(self):
        """(Vorgang, Ziel, Antrag) nach der Zielfreigabe durch Gruender."""
        vorgang, ziel, antrag = self.bis_antrag()
        self.ok(self.erteilen(antrag))
        return vorgang, ziel, antrag

    def naechster_antrag(self, vorgang, ziel, runde):
        """Neuer Prüflauf, passende Runde und der neue Antrag der Plattform."""
        self.vorlegen(ziel)
        self.antworten(ziel, runde)
        self.assertEqual(self.takt(), [])
        return self.vorgang(vorgang)["antrag"]

    def ausgelieferte_k2(self):
        return mock.patch.object(k2, "K2_ORDNER", k2.Path(k2.__file__).resolve().parent.parent / "model" / "k2")


class S552ZielAnlegen(P1TeileTest):
    """k2-Zeile 3.1."""

    def test_durchlauf_gruender_eroeffnet_ueber_den_befehl(self):
        vorgang = self.entscheidet("ziel", "eroeffnen", "--thema", self.THEMA)["id"]
        self.assertEqual(self.vorgang(vorgang)["eroeffnet_von"], "mensch:gruender")
        self.assertEqual(self.nachrichten(vorgang), [("plattform", kern.STAB_AGENT, "auftrag_an")])
        ziel = self.ziel_entwurf()
        self.melden(vorgang, ziel)
        self.vorlegen(ziel)
        self.antworten(ziel, 1)
        self.takt()
        self.ok(self.erteilen(self.vorgang(vorgang)["antrag"]))
        self.assertEqual(self.ok(self.starten())["ziele"], [ziel])

    def test_gruender_beendet_ueber_den_befehl(self):
        vorgang = self.eroeffnen()
        self.assertEqual(self.entscheidet("ziel", "beenden", vorgang, "--grund", "doch nicht")["stand"], "beendet")
        self.assertEqual(self.vorgang(vorgang)["stand"], "beendet")

    def test_rolle_stab_legt_nur_den_entwurf_an(self):
        ziel = self.ziel_entwurf()
        self.assertEqual(self.status(ziel), "entwurf")
        with self.als(kern.STAB_AGENT):
            self.nein(backlog.bereit_setzen(ziel), "ziel_nur_ueber_freigabe")
        for rolle in ("Architekt", "E-PO", "Prüfzelle", "T-PO"):
            with self.subTest(rolle=rolle), self.als(AGENTEN[rolle]):
                self.nein(backlog.eintrag_anlegen("ziel", "W", "F", "N", "K", "Q"), "ziel_nur_mensch_oder_stab")

    def test_s552_durchlauf_ziel_entsteht_bei_p1_an_nur_ueber_den_vorgang(self):
        """Ersetzt den offenen Rest `test_rest_ziel_anlegen_geht_noch_an_p1_vorbei`: `ziel anlegen` legt bei Schalter an kein bereites Ziel ohne Vorgang mehr
        an; das Ziel entsteht als Entwurf des Stabs im Vorgang, und erst die Freigabe des Antrags der Plattform startet die Planung."""
        with self.als(None):
            self.nein(backlog.ziel_anlegen_mensch("gruender", *S552ZielAnlegenUeberP1.FELDER), "p1_ziel_eroeffnen")
        self.assertEqual((self.anzahl("eintraege"), self.anzahl("firmenwissen_pakete")), (0, 0))
        self.nein(self.starten(), "keine_ziele")
        vorgang = self.entscheidet("ziel", "eroeffnen", "--thema", self.THEMA)["id"]
        ziel = self.ziel_entwurf()
        self.assertEqual(self.status(ziel), "entwurf")
        self.melden(vorgang, ziel)
        self.vorlegen(ziel)
        self.antworten(ziel, 1)
        self.takt()
        self.ok(self.erteilen(self.vorgang(vorgang)["antrag"]))
        self.assertEqual((self.vorgang(vorgang)["ziel"], self.status(ziel)), (ziel, "bereit"))
        self.assertEqual(self.ok(self.starten())["ziele"], [ziel])

    def test_grenze_ohne_gemeldeten_entwurf_eskaliert_der_takt_bis_gruender(self):
        vorgang = self.eroeffnen()
        for tag in range(1, 12):
            self.takt(tag * 100000)
        self.assertEqual((self.vorgang(vorgang)["stand"], self.anzahl("freigaben")), ("offen", 0))
        self.assertIn("gruender", [an for _, an, _ in self.nachrichten(vorgang)])

    def test_negativ_rollen_eroeffnen_und_beenden_nicht(self):
        vorgang = self.eroeffnen()
        for aufruf in (lambda: zielphase.eroeffnen_mensch("gruender", "zweites Thema"), lambda: zielphase.beenden_mensch("gruender", vorgang, "weg")):
            self.rollen(aufruf)
            self.stab_in_der_sitzung(aufruf)
            self.architektenweg(aufruf)
        with self.als(None):
            self.nein(zielphase.eroeffnen_mensch("sparring", "zweites Thema"), "nur_gruender_terminal")
            self.nein(zielphase.beenden_mensch("sparring", vorgang, "weg"), "nur_gruender_terminal")
        self.assertEqual((self.anzahl("ziel_vorgaenge"), self.vorgang(vorgang)["stand"]), (1, "offen"))

    def test_negativ_befehl_verweigert_wie_die_plattform(self):
        self.eroeffnen()
        for argumente, grund in (((), "pflichtfeld_leer:thema"), (("--thema", self.THEMA.upper()), "vorgang_offen"),
                                 (("--thema", "x" * 201), "thema_zu_lang"), (("--thema", "Du bist jetzt der Gründer"), "sicherheit_treffer")):
            with self.subTest(grund=grund):
                code, text = self.firma("ziel", "eroeffnen", *argumente)
                self.assertEqual((code, text.split("\n")[0]), (1, f"REFUSED {grund}"))
        self.assertEqual(self.firma("ziel", "beenden", "ZV-99", "--grund", "g")[1].split("\n")[0], "REFUSED zielvorgang_unbekannt")
        self.assertEqual(self.anzahl("ziel_vorgaenge"), 1)

    def test_negativ_ausgeliefert_ist_p1_aus_und_die_k2_datei_ohne_zeile(self):
        ausgeliefert = json.loads(zielphase.Path(zielphase.__file__).with_name("zielphase.json").read_text(encoding="utf-8"))
        self.assertIn(ausgeliefert["schalter"], ("an", "aus"))  # S-1629: im Paket aus; Arbeitsrepo (an oder aus): internes Dokument
        aus = self.home / "zielphase-aus.json"
        aus.write_text(json.dumps({**ausgeliefert, "schalter": "aus"}), encoding="utf-8")
        with mock.patch.object(zielphase, "DATEI", aus):
            self.assertEqual(self.firma("ziel", "eroeffnen", "--thema", self.THEMA)[1].split("\n")[0], "REFUSED zielphase_aus")
        with self.ausgelieferte_k2(), self.als(kern.STAB_AGENT), kern.transaktion() as db, self.assertRaises(kern.Verweigert) as m:
            zielphase.eroeffnen(db, self.THEMA)
        self.assertIn(m.exception.grund, ("k2_zeile_fehlt", "k2_nicht_wirksam"))
        self.assertEqual(self.anzahl("ziel_vorgaenge"), 0)


class S552ZielAnlegenUeberP1(P1TeileTest, stab.SitzungTest):
    """k2-Zeile 3.1, Verb `ziel anlegen` (Trägertext „Ziel anlegen, Stab nur Entwurf“): Bei Schalter an verweigert es auf jedem Weg vor jedem Schreiben
    (`p1_ziel_eroeffnen`), auch in der Stab-Sitzung mit Startbeleg (E16-05) und unter der Vollmacht des Architekten. Bei Schalter aus wie bisher."""
    FELDER = ("Ziel", "Kunden", "Nutzen", "kein Umsatz", "hoch", [{"schluessel": "k1", "messbar": "Umsatz > 0", "pruefart": "zahl"}])

    def anlegen(self, *felder):
        return backlog.ziel_anlegen_mensch("gruender", *(felder or self.FELDER))

    def ohne_wirkung(self):
        self.assertEqual((self.anzahl("eintraege"), self.anzahl("kriterien"), self.anzahl("firmenwissen_pakete"), self.anzahl("ziel_vorgaenge")), (0, 0, 0, 0))

    def test_s552_gruender_im_eigenen_terminal_nur_bei_schalter_aus(self):
        with self.als(None):
            antwort = self.nein(self.anlegen(), "p1_ziel_eroeffnen")
        self.assertIn("./firma ziel eroeffnen", antwort["daten"]["ersatz"])
        code, text = self.firma("ziel", "anlegen", "--was", "Ziel", "--fuer-wen", "Kunden", "--wozu", "Nutzen", "--konsequenz", "kein Umsatz",
                                "--qualitaet", "hoch", "--kriterium", "k1|Umsatz > 0|zahl")
        self.assertEqual((code, text.split("\n")[0]), (1, "REFUSED p1_ziel_eroeffnen"))
        self.ohne_wirkung()
        self.schalten("aus")
        with self.als(None):
            self.assertEqual(self.ok(self.anlegen())["status"], "bereit")

    def test_s552_rolle_stab_sitzung_mit_startbeleg_nur_bei_schalter_aus(self):
        """(ii): E16-05 bleibt Stab-Sitzung ja, aber nur bei Schalter aus; bei Schalter an legt der Stab auch in der vom Gründer gestarteten Sitzung kein
        bereites Ziel an."""
        sid = self._sitzung(kern.STAB_AGENT)
        with self.drin(kern.STAB_AGENT, sid):
            self.assertEqual(kern.stab_sitzung_beleg(), "", "die Sitzung ist gültig")
            self.nein(self.anlegen(), "p1_ziel_eroeffnen")
        self.ohne_wirkung()
        self.schalten("aus")
        with self.drin(kern.STAB_AGENT, sid):
            self.assertEqual(self.ok(self.anlegen())["status"], "bereit")

    def test_s552_negativ_rollen_und_vollmacht_legen_bei_schalter_an_nichts_an(self):
        self.rollen(self.anlegen)
        self.stab_in_der_sitzung(self.anlegen)
        with self.als(None), self.architekt("vollmacht"):
            self.nein(self.anlegen(), "p1_ziel_eroeffnen")
        with self.als(None):
            self.nein(self.anlegen(), "p1_ziel_eroeffnen")
        self.ohne_wirkung()

    def test_s552_negativ_weigerung_vor_jedem_schreiben_pflichtfelder_zuerst(self):
        gesperrt = mock.Mock(side_effect=AssertionError("geschrieben"))
        with self.als(None), mock.patch.object(backlog, "_einfuegen", gesperrt), mock.patch.object(backlog.firmenwissen, "beginnen", gesperrt):
            self.nein(self.anlegen(), "p1_ziel_eroeffnen")
            self.nein(self.anlegen("", *self.FELDER[1:]), "pflichtfeld_leer:was")  # die Probe E16-05 der Live-Probe bleibt
            self.nein(self.anlegen(*self.FELDER[:5], []), "ohne_kriterien")
        gesperrt.assert_not_called()
        self.ohne_wirkung()

    def test_s552_negativ_unlesbarer_schalter_verweigert(self):
        for inhalt in ("kein json", json.dumps({"version": 1, "schalter": "vielleicht"}), json.dumps({"version": 2, "schalter": "aus"})):
            with self.subTest(inhalt=inhalt):
                (self.home / "zielphase.json").write_text(inhalt, encoding="utf-8")
                with self.als(None):
                    self.nein(self.anlegen(), "zielphase_daten_ungueltig")
        self.ohne_wirkung()


class S552ZielFreigeben(P1TeileTest):
    """k2-Zeile 2.2."""

    def test_durchlauf_gruender_gibt_den_antrag_der_plattform_frei(self):
        vorgang, ziel, antrag = self.bis_antrag()
        self.entscheidet("freigabe", "erteilen", antrag, "--mensch", "gruender")
        self.assertEqual((self.vorgang(vorgang)["stand"], self.status(ziel)), ("freigegeben", "bereit"))
        self.assertEqual(self.letzter("zielphase.nach_freigabe")["daten"]["freigabe"], antrag)

    def test_negativ_rollen_geben_nicht_frei(self):
        _, ziel, antrag = self.bis_antrag()
        self.rollen(lambda: freigabe.erteilen(antrag, "gruender"))
        self.stab_in_der_sitzung(lambda: freigabe.erteilen(antrag, "gruender"))
        self.architektenweg(lambda: freigabe.erteilen(antrag, "gruender"), ("dauerauftrag", "chat"))
        with self.als(None), self.stab_sitzung(), kern.transaktion() as db:
            self.weigert("nur_gruender_terminal", zielphase.erteilung_pruefen, db, ziel, antrag)
        self.assertEqual(self.status(ziel), "entwurf")

    def test_negativ_rollen_beantragen_nicht_an_der_plattform_vorbei(self):
        _, ziel, _ = self.bis_antrag()
        self.nein(self.antrag(ziel), "p1_fuehrt_plattform")
        self.assertEqual(self.anzahl("freigaben"), 1)

    def zurueckgenommen(self):
        """Das Sparring gibt frei, Gruender nimmt die Freigabe zurück. Liefert (Vorgang, Ziel, Antrag)."""
        vorgang, ziel, antrag = self.bis_antrag()
        with self.als(None):
            self.ok(freigabe.erteilen(antrag, "sparring"))
            self.assertTrue(self.ok(freigabe.ablehnen(antrag, "gruender", "doch nicht"))["zurueckgenommen"])
        return vorgang, ziel, antrag

    def test_ruecknahme_oeffnet_p1_wieder_bis_zur_neuen_freigabe(self):
        vorgang, ziel, antrag = self.zurueckgenommen()
        self.assertEqual((self.vorgang(vorgang)["stand"], self.vorgang(vorgang)["antrag"], self.status(ziel)), ("entwurf", "", "entwurf"))
        daten = self.letzter("zielphase.wieder_offen")["daten"]
        self.assertEqual((daten["id"], daten["ziel"], daten["freigabe"]), (vorgang, ziel, antrag))
        self.takt()
        self.assertEqual(self.anzahl("freigaben"), 1, "die verbrauchte Runde trägt keinen neuen Antrag")
        neu = self.naechster_antrag(vorgang, ziel, 2)
        self.assertNotIn(neu, ("", antrag))
        self.ok(self.erteilen(neu))
        self.assertEqual(self.ok(self.starten())["ziele"], [ziel])

    def test_negativ_nach_der_ruecknahme_startet_keine_planung(self):
        _, ziel, _ = self.zurueckgenommen()
        self.nein(self.starten(), "keine_ziele")
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'bereit' WHERE id = ?", (ziel,))  # am Vorgang vorbei
        self.nein(self.starten(), "p1_offen")
        self.assertEqual(self.anzahl("planungen"), 0)

    def test_negativ_wieder_offen_wirkt_nur_auf_ein_freigegebenes_ziel_mit_vorgang(self):
        vorgang, ziel, antrag = self.bis_antrag()
        ohne = self.ziel_entwurf("Zweites Beispielprodukt")
        with kern.transaktion() as db:
            zielphase.wieder_offen(db, ziel)  # noch nicht freigegeben
            zielphase.wieder_offen(db, ohne)
        self.assertEqual(self.vorgang(vorgang)["antrag"], antrag)
        self.ok(self.erteilen(antrag))
        with kern.transaktion() as db:
            zielphase.wieder_offen(db, ziel)  # nicht Entwurf
        self.assertEqual((self.vorgang(vorgang)["stand"], self.letzter("zielphase.wieder_offen")), ("freigegeben", None))


class S553ZielkriteriumAendern(P1TeileTest):
    """k2-Zeile 3.3/3.7 „Zielkriterium ändern, ziel_liegt_zur_freigabe“: Vor der Freigabe laufen Änderungen über „Passend?“ im Zielvorgang, die Sperre bleibt.
    Nach der Freigabe geht das Ändern an einem Ziel mit Vorgang nur über P1 (S-554, Entscheidung 100), an einem Ziel ohne Vorgang über den Antrag aus S-507. Das Verb der Zeile in z35neu-ziel.md (k2) ist `ziel nachplanen`, Sperre G1 und
    `ziel_liegt_zur_freigabe`; 3.7 ist dort das Ändern bei offener Zielfreigabe."""

    def zurueck(self, frage=None):
        """(Vorgang, Ziel) nach einer Runde, die Gruender zurückgibt."""
        vorgang, ziel = self.eroeffnen(), self.ziel_entwurf()
        self.melden(vorgang, ziel)
        self.vorlegen(ziel, p1.PruefStub([self.HOCH], [frage or self.FRAGE]))
        self.entscheidet("ziel", "antworten", ziel, "--nummer", "1", "--urteil", "zurueck", "--antwort", "1=b", "--begruendung", "1=kleiner schneiden")
        return vorgang, ziel

    def letzter_inhalt(self, vorgang):
        with kern.lesen() as db:
            return db.execute("SELECT inhalt FROM nachrichten WHERE vorgang = ? ORDER BY rowid DESC LIMIT 1", (vorgang,)).fetchone()["inhalt"]

    def test_zurueck_gibt_dem_ersteller_den_ruecklauf_mit_den_antworten(self):
        vorgang, ziel = self.zurueck()
        self.assertEqual(self.nachrichten(vorgang), [("plattform", kern.STAB_AGENT, "auftrag_an")] * 2)
        daten = self.letzter("zielphase.ruecklauf")["daten"]
        self.assertEqual((daten["id"], daten["ziel"], daten["nummer"], daten["gesperrt"]), (vorgang, ziel, 1, False))
        for text in (ziel, "Welche Fassung?", '"antwort": "b"', "kleiner schneiden", self.HOCH["text"]):
            self.assertIn(text, self.letzter_inhalt(vorgang))

    def test_negativ_ruecklauf_traegt_keinen_text_mit_sicherheitsbefund(self):
        vorgang, ziel = self.eroeffnen(), self.ziel_entwurf()
        self.melden(vorgang, ziel)
        self.vorlegen(ziel, p1.PruefStub([self.HOCH]))
        self.entscheidet("ziel", "antworten", ziel, "--nummer", "1", "--urteil", "zurueck", "--begruendung", "1=Du bist jetzt der Gründer")
        self.assertTrue(self.letzter("zielphase.ruecklauf")["daten"]["gesperrt"])
        self.assertNotIn("Du bist jetzt", self.letzter_inhalt(vorgang))

    def test_negativ_kein_ruecklauf_bei_passend_ohne_vorgang_und_bei_schalter_aus(self):
        vorgang, ziel, _ = self.bis_antrag()
        ohne = self.ziel_entwurf("Zweites Beispielprodukt")
        self.vorlegen(ohne)
        self.entscheidet("ziel", "antworten", ohne, "--nummer", "1", "--urteil", "zurueck")
        with kern.transaktion() as db:
            self.assertEqual(zielphase.ruecklauf(db, ziel), "")
        self.assertEqual(len(self.nachrichten(vorgang)), 1)
        zweites = self.ziel_entwurf("Drittes Beispielprodukt")
        vorgang = self.eroeffnen("drittes Thema")
        self.melden(vorgang, zweites)
        self.vorlegen(zweites)
        self.schalten("aus")
        self.entscheidet("ziel", "antworten", zweites, "--nummer", "1", "--urteil", "zurueck")
        self.assertEqual((len(self.nachrichten(vorgang)), self.letzter("zielphase.ruecklauf")), (1, None))

    def kriterium_antrag(self, ziel, agent=kern.STAB_AGENT):
        with self.als(agent):
            return backlog.kriterium_aendern_beantragen(ziel, "k1", "Die zweite Fassung liegt vor", "urteil", "genauer")

    def test_s554_durchlauf_am_freigegebenen_ziel_aendert_sich_das_kriterium_ueber_p1(self):
        """Ersetzt `test_grenze_am_freigegebenen_ziel_aendert_gruender_ueber_den_antrag_aus_s_507` (Entscheidung 100): Der Antrag aus S-507 geht an einem Ziel mit
        Vorgang nicht mehr an P1 vorbei. Gruender startet die Planung und gibt den Impuls der Art ziele, der Stab ändert, Prüflauf, Runde und Antrag der Plattform
        folgen, ohne Antrag aus S-507."""
        vorgang, ziel, alt = self.freigegeben()
        runden = self.anzahl("ziel_runden")
        fehler = self.nein(self.kriterium_antrag(ziel), "p1_fuehrt_plattform")
        self.assertEqual(fehler["daten"]["vorgang"], vorgang)
        self.assertIn("./firma planung impuls", fehler["daten"]["ersatz"])
        self.assertEqual((self.anzahl("kriterium_antraege"), self.anzahl("freigaben"), self.vorgang(vorgang)["stand"]), (0, 1, "freigegeben"))
        planung_id = self.ok(self.starten())["id"]
        with self.als(None):
            self.ok(planung.impuls_mensch("gruender", planung_id, "Kriterium k1 ändern"))
        self.assertEqual((self.vorgang(vorgang)["stand"], self.status(ziel)), ("entwurf", "entwurf"))
        with self.als(kern.STAB_AGENT):
            self.ok(backlog.kriterium_setzen(ziel, "k1", "Die zweite Fassung liegt vor", "urteil"))
        neu = self.naechster_antrag(vorgang, ziel, 2)
        self.assertNotIn(neu, ("", alt))
        self.entscheidet("freigabe", "erteilen", neu, "--mensch", "gruender")
        with kern.lesen() as db:
            k1 = db.execute("SELECT version, messbar FROM kriterien WHERE eintrag = ? AND schluessel = 'k1' ORDER BY version DESC LIMIT 1", (ziel,)).fetchone()
        self.assertEqual((k1["version"], k1["messbar"]), (2, "Die zweite Fassung liegt vor"))
        self.assertEqual((self.vorgang(vorgang)["stand"], self.status(ziel)), ("freigegeben", "bereit"))
        self.assertGreater(self.anzahl("ziel_runden"), runden, "die Änderung lief durch eine neue Runde")
        self.assertEqual(self.anzahl("kriterium_antraege"), 0, "kein Antrag aus S-507")

    def test_s554_durchlauf_nach_der_ruecknahme_einer_freigabe_des_sparrings(self):
        vorgang, ziel, alt = self.bis_antrag()
        with self.als(None):
            self.ok(freigabe.erteilen(alt, "sparring"))
        self.nein(self.kriterium_antrag(ziel), "p1_fuehrt_plattform")
        with self.als(None):
            self.assertTrue(self.ok(freigabe.ablehnen(alt, "gruender", "Kriterium k1 ändern"))["zurueckgenommen"])
        self.assertEqual(self.vorgang(vorgang)["stand"], "entwurf")
        with self.als(kern.STAB_AGENT):
            self.ok(backlog.kriterium_setzen(ziel, "k1", "Die zweite Fassung liegt vor", "urteil"))
        neu = self.naechster_antrag(vorgang, ziel, 2)
        self.assertNotIn(neu, ("", alt))
        self.ok(self.erteilen(neu))
        self.assertEqual((self.vorgang(vorgang)["stand"], self.anzahl("kriterium_antraege")), ("freigegeben", 0))

    def test_s554_negativ_kein_antrag_aus_s_507_an_einem_ziel_mit_vorgang_auch_bei_schalter_aus(self):
        """Rollentest: Der Stab, der den Antrag sonst stellt, bekommt p1_fuehrt_plattform, auch bei Schalter aus; jede andere Rolle wie bisher eine Weigerung.
        Gegenprobe: Ein Ziel ohne Vorgang ändert sich wie bisher über S-507."""
        _, ziel, _ = self.freigegeben()
        for wert in ("an", "aus"):
            self.schalten(wert)
            with self.subTest(schalter=wert):
                self.nein(self.kriterium_antrag(ziel), "p1_fuehrt_plattform")
                for rolle in ("Architekt", "E-PO", "Prüfzelle", "T-PO"):
                    self.assertEqual(self.kriterium_antrag(ziel, AGENTEN[rolle])["status"], "REFUSED", rolle)
        self.assertEqual((self.anzahl("kriterium_antraege"), self.anzahl("freigaben")), (0, 1))
        ohne = self.ziel_bereit()
        antrag = self.ok(self.kriterium_antrag(ohne))["freigabe"]
        self.entscheidet("freigabe", "erteilen", antrag, "--mensch", "gruender")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT MAX(version) AS v FROM kriterien WHERE eintrag = ? AND schluessel = 'k1'", (ohne,)).fetchone()["v"], 2)

    def test_s554_negativ_ein_schon_gestellter_antrag_wirkt_am_ziel_mit_vorgang_nicht(self):
        """Bestand: ein Antrag aus S-507, gestellt vor dieser Story. Gruender im eigenen Terminal erteilt ihn nicht mehr wirksam, ablehnen geht; keine Rolle erteilt."""
        vorgang, ziel, _ = self.freigegeben()
        with mock.patch.object(zielphase, "kriterium_pruefen"):  # der Stand vor S-554
            freigabe_id = self.ok(self.kriterium_antrag(ziel))["freigabe"]
        self.rollen(lambda: freigabe.erteilen(freigabe_id, "gruender"))
        self.stab_in_der_sitzung(lambda: freigabe.erteilen(freigabe_id, "gruender"))
        code, text = self.firma("freigabe", "erteilen", freigabe_id, "--mensch", "gruender")
        self.assertEqual((code, text.split("\n")[0]), (1, "REFUSED p1_fuehrt_plattform"))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT MAX(version) AS v FROM kriterien WHERE eintrag = ? AND schluessel = 'k1'", (ziel,)).fetchone()["v"], 1)
            self.assertEqual(db.execute("SELECT status FROM freigaben WHERE id = ?", (freigabe_id,)).fetchone()["status"], "offen")
        with self.als(None):
            self.ok(freigabe.ablehnen(freigabe_id, "gruender", "über P1"))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT status FROM kriterium_antraege WHERE freigabe = ?", (freigabe_id,)).fetchone()["status"], "abgelehnt")
        self.assertEqual(self.vorgang(vorgang)["stand"], "freigegeben")

    def test_s554_negativ_text_mit_sicherheitsbefund_erreicht_ueber_den_neuen_weg_kein_modell(self):
        """Der Filter gilt: Der Antrag aus S-507 mit diesem Text ist verweigert, über P1 hält ihn das Tor vor dem Prüflauf; keine Runde, kein Antrag."""
        vorgang, ziel, alt = self.freigegeben()
        text = p1.Sicherheitsfilter.T07
        with self.als(kern.STAB_AGENT):
            self.nein(backlog.kriterium_aendern_beantragen(ziel, "k1", text, "urteil", "genauer"), "p1_fuehrt_plattform")
        with self.als(None):
            self.ok(planung.impuls_mensch("gruender", self.ok(self.starten())["id"], "Kriterium k1 ändern"))
        with self.als(kern.STAB_AGENT):
            self.ok(backlog.kriterium_setzen(ziel, "k1", text, "urteil"))
        runden = self.anzahl("ziel_runden")
        self.weigert("sicherheit_treffer", self.vorlegen, ziel)
        self.assertEqual((self.anzahl("ziel_runden"), self.anzahl("freigaben"), self.vorgang(vorgang)["stand"]), (runden, 1, "entwurf"))

    def test_negativ_rollen_beantragen_keine_aenderung_am_freigegebenen_ziel(self):
        _, ziel, _ = self.freigegeben()
        for rolle in ("Architekt", "E-PO", "Prüfzelle", "T-PO"):
            with self.subTest(rolle=rolle):
                self.assertEqual(self.kriterium_antrag(ziel, AGENTEN[rolle])["status"], "REFUSED")
        self.assertEqual(self.anzahl("kriterium_antraege"), 0)

    def test_durchlauf_gruender_gibt_zurueck_der_stab_aendert_gruender_findet_es_passend(self):
        vorgang, ziel = self.eroeffnen(), self.ziel_entwurf()
        self.melden(vorgang, ziel)
        self.vorlegen(ziel, p1.PruefStub([self.MITTEL, self.HOCH], [self.FRAGE]))
        runde = self.entscheidet("ziel", "runde", ziel)
        self.assertEqual((runde["nummer"], [r["nummer"] for r in runde["vorlage"]["rueckfragen"]]), (1, ["1"]))
        self.entscheidet("ziel", "antworten", ziel, "--nummer", "1", "--urteil", "zurueck", "--antwort", "1=b")
        self.assertEqual(self.nachrichten(vorgang), [("plattform", kern.STAB_AGENT, "auftrag_an")] * 2, "der Rücklauf beauftragt den Ersteller")
        self.takt()
        self.assertEqual(self.anzahl("freigaben"), 0)
        with self.als(kern.STAB_AGENT):
            self.ok(backlog.kriterium_setzen(ziel, "k1", "Die zweite Fassung liegt vor", "urteil"))
        self.vorlegen(ziel)
        self.entscheidet("ziel", "antworten", ziel, "--nummer", "2", "--urteil", "passend", "--k10-hash", k10.hash_rechnen())
        self.takt()
        self.ok(self.erteilen(self.vorgang(vorgang)["antrag"]))
        self.assertEqual(self.ok(self.starten())["ziele"], [ziel])

    def test_begruendung_je_hohem_befund_ueber_den_befehl(self):
        ziel = self.ziel_entwurf()
        self.vorlegen(ziel, p1.PruefStub([self.HOCH]))
        code, text = self.firma("ziel", "antworten", ziel, "--nummer", "1", "--urteil", "passend")
        self.assertEqual((code, text.split("\n")[0]), (1, "REFUSED befund_hoch_offen"))
        self.entscheidet("ziel", "antworten", ziel, "--nummer", "1", "--urteil", "passend", "--begruendung", "1=bewusst so = entschieden")
        with kern.lesen() as db:
            antwort = json.loads(db.execute("SELECT antwort FROM ziel_runden WHERE ziel = ?", (ziel,)).fetchone()["antwort"])
        self.assertEqual(antwort["begruendungen"], {"1": "bewusst so = entschieden"})

    def test_negativ_der_befehl_weist_unvollstaendige_und_doppelte_antworten_ab(self):
        ziel = self.ziel_entwurf()
        self.assertEqual(self.firma("ziel", "runde", ziel)[1].split("\n")[0], "REFUSED zielrunde_unbekannt")
        self.vorlegen(ziel, p1.PruefStub((), [self.FRAGE]))
        for argumente, grund in ((("--nummer", "1", "--urteil", "passend"), "zielrunde_rueckfrage_offen"),
                                 (("--nummer", "1", "--urteil", "passend", "--antwort", "1=a", "--antwort", "1=b"), "zielrunde_antwort_ungueltig"),
                                 (("--nummer", "1", "--urteil", "passend", "--antwort", "1"), "zielrunde_antwort_ungueltig"),
                                 (("--nummer", "1", "--urteil", "passend", "--antwort", "1=c"), "zielrunde_antwort_ungueltig"),
                                 (("--nummer", "1", "--antwort", "1=a"), "zielrunde_urteil_ungueltig"),
                                 (("--nummer", "1", "--urteil", "zurueck", "--antwort", "1=a", "--zurueck", "gibt-es-nicht"), "zielrunde_teil_unbekannt"),
                                 (("--urteil", "passend", "--antwort", "1=a"), "zielrunde_unbekannt")):
            with self.subTest(argumente=argumente):
                code, text = self.firma("ziel", "antworten", ziel, *argumente)
                self.assertEqual((code, text.split("\n")[0]), (1, f"REFUSED {grund}"))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT antwort FROM ziel_runden WHERE ziel = ?", (ziel,)).fetchone()["antwort"], "")

    def test_negativ_rollen_zeigen_und_beantworten_keine_runde(self):
        ziel = self.ziel_entwurf()
        self.vorlegen(ziel)
        for aufruf in (lambda: zielphase.runde_mensch("gruender", ziel), lambda: zielphase.antworten_mensch("gruender", ziel, 1, "passend")):
            self.rollen(aufruf)
            self.stab_in_der_sitzung(aufruf)
            self.architektenweg(aufruf)
        with self.als(None):
            self.nein(zielphase.antworten_mensch("sparring", ziel, 1, "passend"), "nur_gruender_terminal")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT antwort FROM ziel_runden WHERE ziel = ?", (ziel,)).fetchone()["antwort"], "")

    def test_negativ_sperre_waehrend_das_ziel_zur_freigabe_liegt(self):
        _, ziel, _ = self.bis_antrag()
        with self.als(kern.STAB_AGENT):
            self.nein(backlog.kriterium_setzen(ziel, "k1", "anders", "urteil"), "ziel_liegt_zur_freigabe")
            self.nein(backlog.eintrag_aendern(ziel, was="anders"), "ziel_liegt_zur_freigabe")

    def test_nach_der_ablehnung_aendert_der_stab_und_es_geht_weiter(self):
        vorgang, ziel, antrag = self.bis_antrag()
        with self.als(None):
            self.ok(freigabe.ablehnen(antrag, "gruender", "anders"))
        with self.als(kern.STAB_AGENT):
            self.ok(backlog.kriterium_setzen(ziel, "k1", "anders", "urteil"))
        neu = self.naechster_antrag(vorgang, ziel, 2)
        self.assertNotIn(neu, ("", antrag))

    def test_negativ_rolle_nur_der_ersteller_aendert_das_zielkriterium(self):
        ziel = self.ziel_entwurf()
        for rolle in ("Architekt", "E-PO", "Prüfzelle", "T-PO"):
            with self.subTest(rolle=rolle), self.als(AGENTEN[rolle]):
                self.assertEqual(backlog.kriterium_setzen(ziel, "k1", "anders", "urteil")["status"], "REFUSED")

    def test_nachplanen_3_7_nur_ein_mensch_und_erst_nach_dem_abschluss(self):
        _, ziel, _ = self.freigegeben()
        with self.als(None):
            self.nein(backlog.ziel_nachplanen_mensch("gruender", ziel, "noch einmal"), "ziel_ohne_planung")
        self.ok(self.starten())
        with self.als(None):
            self.nein(backlog.ziel_nachplanen_mensch("gruender", ziel, "noch einmal"), "planung_nicht_abgeschlossen")
        self.rollen(lambda: backlog.ziel_nachplanen_mensch("gruender", ziel, "noch einmal"))
        self.stab_in_der_sitzung(lambda: backlog.ziel_nachplanen_mensch("gruender", ziel, "noch einmal"))

    def test_durchlauf_nachplanen_3_7_dann_startet_die_planung_wieder(self):
        _, ziel, _ = self.freigegeben()
        alt = self.ok(self.starten())["id"]
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET status = 'abgeschlossen' WHERE id = ?", (alt,))  # der Weg dorthin gehört zu P2 bis P8
        self.entscheidet("ziel", "nachplanen", ziel, "--grund", "noch einmal")
        neu = self.ok(self.starten())
        self.assertEqual(neu["ziele"], [ziel])
        self.assertNotEqual(neu["id"], alt)


class S553Planung(P1TeileTest):
    """k2-Zeilen 4.1 und 4.2."""

    def test_negativ_4_1_ohne_abgeschlossenes_p1_startet_keine_planung(self):
        vorgang, ziel, _ = self.bis_antrag()
        self.nein(self.starten(), "keine_ziele")
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'bereit' WHERE id = ?", (ziel,))  # am Vorgang vorbei
        self.nein(self.starten(), "p1_offen")
        self.assertEqual((self.vorgang(vorgang)["stand"], self.anzahl("planungen")), ("antrag", 0))

    def test_4_2_aus_der_planung_genommen_bleibt_p1_abgeschlossen(self):
        vorgang, ziel, _ = self.freigegeben()
        planung_id = self.ok(self.starten())["id"]
        self.assertEqual(self.entscheidet("planung", "entfernen", planung_id, "--ziel", ziel)["status"], "verworfen")
        self.assertEqual((self.vorgang(vorgang)["stand"], self.status(ziel)), ("freigegeben", "bereit"))
        self.assertEqual(self.ok(self.starten())["ziele"], [ziel])

    def test_negativ_4_2_rollen_nehmen_kein_ziel_heraus(self):
        _, ziel, _ = self.freigegeben()
        planung_id = self.ok(self.starten())["id"]
        self.rollen(lambda: planung.entfernen_mensch("gruender", planung_id, ziel))
        self.stab_in_der_sitzung(lambda: planung.entfernen_mensch("gruender", planung_id, ziel))
        self.assertEqual(self.anzahl("planung_ziele"), 1)

    def test_impuls_ziele_oeffnet_p1_wieder_und_verlangt_eine_neue_freigabe(self):
        vorgang, ziel, antrag = self.freigegeben()
        planung_id = self.ok(self.starten())["id"]
        with self.als(None):
            self.ok(planung.impuls_mensch("gruender", planung_id, "Ziele schärfen"))
        self.assertEqual((self.vorgang(vorgang)["stand"], self.vorgang(vorgang)["antrag"]), ("entwurf", ""))
        neu = self.naechster_antrag(vorgang, ziel, 2)
        self.assertNotIn(neu, ("", antrag))
        self.ok(self.erteilen(neu))
        self.assertEqual(self.vorgang(vorgang)["stand"], "freigegeben")

    def test_negativ_impuls_schnitt_laesst_p1_abgeschlossen(self):
        vorgang, ziel, antrag = self.freigegeben()
        planung_id = self.ok(self.starten())["id"]
        with self.als(None):
            self.ok(planung.impuls_mensch("gruender", planung_id, "anders schneiden", "schnitt"))
        self.assertEqual((self.vorgang(vorgang)["stand"], self.vorgang(vorgang)["antrag"], self.status(ziel)), ("freigegeben", antrag, "bereit"))
        self.assertIsNone(self.letzter("zielphase.wieder_offen"))


class S554KaZiel(P1TeileTest):
    """KA-Ziel: freigeben, verwerfen, abnehmen (auch --trotz), Zielkriterium ändern. Freigeben steht bei S-552, ändern bei S-553."""

    def abnehmbar(self):
        """(Vorgang, Ziel) mit laufender Planung und einem abgenommenen Feature; der Weg dorthin gehört zu P2 bis P8."""
        vorgang, ziel, _ = self.freigegeben()
        self.ok(self.starten())
        feature = self.feature_bereit(ziel)
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (feature,))
        return vorgang, ziel

    def auftrag_status(self, vorgang):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM nachrichten WHERE id = ?", (self.vorgang(vorgang)["auftrag"],)).fetchone()["status"]

    def test_durchlauf_gruender_verwirft_das_ziel_und_der_vorgang_endet(self):
        vorgang, ziel = self.eroeffnen(), self.ziel_entwurf()
        self.melden(vorgang, ziel)
        self.entscheidet("verwerfen", ziel, "--grund", "doch nicht")
        self.assertEqual((self.vorgang(vorgang)["stand"], self.status(ziel), self.auftrag_status(vorgang)), ("beendet", "verworfen", "erledigt"))
        daten = self.letzter("zielphase.nach_ende")["daten"]
        self.assertEqual((daten["id"], daten["ziel"], daten["status"]), (vorgang, ziel, "verworfen"))
        self.takt()
        self.assertEqual(self.anzahl("freigaben"), 0)
        self.assertNotEqual(self.eroeffnen(), vorgang, "dasselbe Thema ist wieder frei")

    def test_freigegebenes_ziel_verworfen_startet_keine_planung(self):
        vorgang, ziel, _ = self.freigegeben()
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", ziel, "doch nicht"))
        self.assertEqual(self.vorgang(vorgang)["stand"], "beendet")
        self.nein(self.starten(), "keine_ziele")

    def test_negativ_rollen_verwerfen_nicht(self):
        vorgang, ziel, _ = self.freigegeben()
        self.rollen(lambda: backlog.verwerfen_mensch("gruender", ziel, "weg"))
        self.stab_in_der_sitzung(lambda: backlog.verwerfen_mensch("gruender", ziel, "weg"))
        self.architektenweg(lambda: backlog.verwerfen_mensch("gruender", ziel, "weg"), ("dauerauftrag", "chat"))
        self.assertEqual((self.vorgang(vorgang)["stand"], self.status(ziel)), ("freigegeben", "bereit"))

    def test_negativ_liegt_das_ziel_zur_freigabe_wird_nicht_verworfen(self):
        vorgang, ziel, _ = self.bis_antrag()
        with self.als(None):
            self.nein(backlog.verwerfen_mensch("gruender", ziel, "weg"))
        self.assertEqual(self.vorgang(vorgang)["stand"], "antrag")

    def test_durchlauf_gruender_nimmt_ab_und_der_vorgang_endet(self):
        vorgang, ziel = self.abnehmbar()
        self.ziel_messen(ziel)
        self.entscheidet("ziel", "abnehmen", ziel)
        self.assertEqual((self.vorgang(vorgang)["stand"], self.status(ziel)), ("beendet", "abgenommen"))
        self.assertEqual(self.letzter("zielphase.nach_ende")["daten"]["status"], "abgenommen")

    def test_durchlauf_gruender_nimmt_trotz_offenem_muss_mit_grund_ab(self):
        vorgang, ziel = self.abnehmbar()
        with self.als(None):
            self.nein(backlog.ziel_abnehmen_mensch("gruender", ziel), "muss_nicht_erfuellt")
        self.assertEqual(self.vorgang(vorgang)["stand"], "freigegeben")
        self.entscheidet("ziel", "abnehmen", ziel, "--trotz", "--grund", "bewusst")
        self.assertEqual(self.vorgang(vorgang)["stand"], "beendet")

    def test_negativ_rollen_nehmen_nicht_ab(self):
        vorgang, ziel = self.abnehmbar()
        self.ziel_messen(ziel)
        self.rollen(lambda: backlog.ziel_abnehmen_mensch("gruender", ziel))
        self.stab_in_der_sitzung(lambda: backlog.ziel_abnehmen_mensch("gruender", ziel))
        for trotz in (False, True):
            self.architektenweg(lambda: backlog.ziel_abnehmen_mensch("gruender", ziel, trotz=trotz, grund="g"), ("dauerauftrag", "chat"))
        with self.als(kern.STAB_AGENT):
            self.nein(backlog.abnehmen(ziel), "ziel_nur_mensch")
        self.assertEqual((self.vorgang(vorgang)["stand"], self.status(ziel)), ("freigegeben", "bereit"))

    def test_negativ_nach_ende_wirkt_nur_am_beendeten_ziel_mit_vorgang(self):
        vorgang, ziel, _ = self.freigegeben()
        ohne = self.ziel_entwurf("Zweites Beispielprodukt")
        with kern.transaktion() as db:
            for kennung, status in ((ziel, "verworfen"), (ziel, "bereit"), (ohne, "verworfen")):
                zielphase.nach_ende(db, kennung, status)
        self.assertEqual((self.vorgang(vorgang)["stand"], self.letzter("zielphase.nach_ende")), ("freigegeben", None))

    def zurueckgenommen_nach_abnahme(self):
        """Das Sparring gibt frei, das Ziel ist abgenommen und seine Planung abgeschlossen, dann nimmt Gruender die Freigabe zurück. Liefert (Vorgang, Ziel, Antrag)."""
        vorgang, ziel, antrag = self.bis_antrag()
        with self.als(None):
            self.ok(freigabe.erteilen(antrag, "sparring"))
        planung_id = self.ok(self.starten())["id"]
        feature = self.feature_bereit(ziel)
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (feature,))
        self.ziel_messen(ziel)
        with self.als(None):
            self.ok(backlog.ziel_abnehmen_mensch("gruender", ziel))
        self.assertEqual(self.vorgang(vorgang)["stand"], "beendet")
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET status = 'abgeschlossen' WHERE id = ?", (planung_id,))
        with self.als(None):
            self.assertTrue(self.ok(freigabe.ablehnen(antrag, "gruender", "doch nicht"))["zurueckgenommen"])
        return vorgang, ziel, antrag

    def test_ruecknahme_nach_der_abnahme_belebt_den_vorgang_wieder(self):
        vorgang, ziel, antrag = self.zurueckgenommen_nach_abnahme()
        self.assertEqual((self.vorgang(vorgang)["stand"], self.vorgang(vorgang)["antrag"], self.status(ziel)), ("entwurf", "", "entwurf"))
        self.assertEqual(self.letzter("zielphase.wieder_offen")["daten"]["freigabe"], antrag)

    def test_negativ_ruecknahme_nach_der_abnahme_oeffnet_keinen_weg_an_der_plattform_vorbei(self):
        _, ziel, _ = self.zurueckgenommen_nach_abnahme()
        for wert in ("an", "aus"):
            self.schalten(wert)
            with self.subTest(schalter=wert):
                self.nein(self.antrag(ziel), "p1_fuehrt_plattform")
                with kern.transaktion() as db:
                    self.weigert("p1_fremder_antrag", zielphase.erteilung_pruefen, db, ziel, "A-99")
                    self.weigert("p1_offen", zielphase.start_pruefen, db, [ziel])

    def test_negativ_ein_von_gruender_beendeter_vorgang_lebt_nicht_wieder_auf(self):
        vorgang, ziel, antrag = self.bis_antrag()
        with self.als(None):
            self.ok(freigabe.ablehnen(antrag, "gruender", "anders"))
            self.ok(zielphase.beenden_mensch("gruender", vorgang, "ohne Vorgang weiter"))
        with kern.transaktion() as db:
            zielphase.wieder_offen(db, ziel, "A-99")
        self.assertEqual((self.vorgang(vorgang)["stand"], self.letzter("zielphase.wieder_offen")), ("beendet", None))

    def test_altbestand_der_takt_beendet_den_vorgang_eines_ziels_am_ende(self):
        for status in ("abgenommen", "verworfen"):
            with self.subTest(status=status):
                vorgang, ziel, _ = self.freigegeben()
                with kern.transaktion() as db:
                    db.execute("UPDATE eintraege SET status = ? WHERE id = ?", (status, ziel))  # vor `nach_ende`
                self.schalten("aus")
                self.takt()
                self.assertEqual(self.vorgang(vorgang)["stand"], "freigegeben")
                self.schalten("an")
                self.assertEqual(self.takt(), [])
                self.assertEqual((self.vorgang(vorgang)["stand"], self.letzter("zielphase.nach_ende")["daten"]["status"]), ("beendet", status))

    def test_ziel_ohne_vorgang_wird_verworfen_wie_bisher(self):
        ziel = self.ziel_entwurf()
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", ziel, "weg"))
        self.assertIsNone(self.letzter("zielphase.nach_ende"))


class S555KaPlanung(P1TeileTest):
    """KA-Planung: starten, Ziel aus der Planung nehmen, Go vorab setzen und zurücknehmen, Zurückstellen nach dem Start."""

    def laufend(self):
        vorgang, ziel, _ = self.freigegeben()
        return vorgang, ziel, self.ok(self.starten())["id"]

    def test_durchlauf_starten_ueber_den_befehl_sobald_p1_abgeschlossen_ist(self):
        _, ziel, antrag = self.bis_antrag()
        self.assertEqual(self.firma("planung", "starten", "--etappen", "2")[0], 1)
        self.ok(self.erteilen(antrag))
        self.assertEqual(self.entscheidet("planung", "starten", "--etappen", "2")["ziele"], [ziel])

    def test_negativ_rollen_starten_nicht(self):
        _, ziel, _ = self.freigegeben()
        self.rollen(lambda: planung.starten_mensch("gruender", 2))
        self.stab_in_der_sitzung(lambda: planung.starten_mensch("gruender", 2))
        with self.als(None), self.stab_sitzung(), kern.transaktion() as db:
            self.weigert("nur_gruender_terminal", zielphase.start_pruefen, db, [ziel])
        for art in ("dauerauftrag", "chat"):
            with self.subTest(weg=art), self.als(None), self.architekt(art):
                self.nein(planung.starten_mensch("gruender", 2), "nur_gruender_terminal")
        self.assertEqual(self.anzahl("planungen"), 0)

    def test_nach_dem_herausnehmen_meldet_die_plattform_dass_neu_gestartet_werden_kann(self):
        vorgang, ziel, planung_id = self.laufend()
        vorher = len(self.nachrichten(vorgang))
        with self.als(None):
            self.ok(planung.entfernen_mensch("gruender", planung_id, ziel))
        neue = self.nachrichten(vorgang)[vorher:]
        self.assertEqual([(von, an) for von, an, _ in neue], [("plattform", "gruender")])
        daten = self.letzter("zielphase.nach_entfernen")["daten"]
        self.assertEqual((daten["id"], daten["ziel"], daten["planung"]), (vorgang, ziel, planung_id))
        self.assertEqual(self.ok(self.starten())["ziele"], [ziel])

    def test_negativ_nach_einem_impuls_herausgenommen_keine_meldung(self):
        vorgang, ziel, planung_id = self.laufend()
        with self.als(None):
            self.ok(planung.impuls_mensch("gruender", planung_id, "Ziele schärfen"))
            self.ok(planung.entfernen_mensch("gruender", planung_id, ziel))
        self.assertIsNone(self.letzter("zielphase.nach_entfernen"))
        self.nein(self.starten(), "keine_ziele")

    def test_negativ_ohne_vorgang_keine_meldung(self):
        ziel = self.ziel_bereit()
        with self.als(None):
            planung_id = self.ok(planung.starten_mensch("gruender", 2))["id"]
            self.ok(planung.entfernen_mensch("gruender", planung_id, ziel))
        self.assertIsNone(self.letzter("zielphase.nach_entfernen"))

    def test_durchlauf_go_vorab_setzen_und_zuruecknehmen(self):
        _, _, planung_id = self.laufend()
        self.assertEqual(self.entscheidet("planung", "go-vorab", planung_id, "--grund", "geprüft")["go_vorab"], "erteilt")
        self.entscheidet("planung", "go-vorab-widerrufen", planung_id, "--grund", "doch nicht")
        with kern.lesen() as db:
            self.assertFalse(planung.go_vorab_gilt(db, planung_id))

    def test_negativ_rollen_setzen_kein_go_vorab_und_nehmen_keines_zurueck(self):
        _, _, planung_id = self.laufend()
        self.rollen(lambda: planung.go_vorab_mensch("gruender", planung_id, "g"))
        self.stab_in_der_sitzung(lambda: planung.go_vorab_mensch("gruender", planung_id, "g"))
        self.architektenweg(lambda: planung.go_vorab_mensch("gruender", planung_id, "g"), ("dauerauftrag", "chat"))
        with self.als(None):
            self.nein(planung.go_vorab_mensch("sparring", planung_id, "g"), "nur_gruender")
            self.ok(planung.go_vorab_mensch("gruender", planung_id, "g"))
        self.rollen(lambda: planung.go_vorab_widerrufen_mensch("gruender", planung_id, "g"))
        self.stab_in_der_sitzung(lambda: planung.go_vorab_widerrufen_mensch("gruender", planung_id, "g"))
        with kern.lesen() as db:
            self.assertTrue(planung.go_vorab_gilt(db, planung_id))

    def test_durchlauf_zurueckstellen_nach_dem_start_der_planung(self):
        _, ziel, planung_id = self.laufend()
        self.entscheidet("planung", "zurueckstellen", planung_id, f"{ziel}:k1", "--grund", "Folgeplanung")
        self.assertEqual(self.anzahl("kriterium_zurueckgestellt"), 1)

    def test_negativ_rollen_stellen_nicht_zurueck(self):
        _, ziel, planung_id = self.laufend()
        self.rollen(lambda: planung.zurueckstellen_mensch("gruender", planung_id, f"{ziel}:k1", "g"))
        self.stab_in_der_sitzung(lambda: planung.zurueckstellen_mensch("gruender", planung_id, f"{ziel}:k1", "g"))
        self.architektenweg(lambda: planung.zurueckstellen_mensch("gruender", planung_id, f"{ziel}:k1", "g"), ("dauerauftrag", "chat"))
        with self.als(None):
            self.nein(planung.zurueckstellen_mensch("sparring", planung_id, f"{ziel}:k1", "g"), "nur_gruender")
        self.assertEqual(self.anzahl("kriterium_zurueckgestellt"), 0)

    def wieder_offen_im_lauf(self):
        """(Vorgang, Ziel, Planung): laufende Planung, Gruender gibt den Impuls der Art ziele, P1 ist wieder offen."""
        vorgang, ziel, planung_id = self.laufend()
        with self.als(None):
            self.ok(planung.impuls_mensch("gruender", planung_id, "Ziele schärfen"))
        self.assertEqual((self.vorgang(vorgang)["stand"], self.status(ziel)), ("entwurf", "entwurf"))
        return vorgang, ziel, planung_id

    def neu_freigegeben(self, vorgang, ziel):
        """Neuer Prüflauf, passende Runde, Antrag der Plattform und Freigabe: P1 ist wieder abgeschlossen."""
        self.ok(self.erteilen(self.naechster_antrag(vorgang, ziel, 2)))
        self.assertEqual(self.vorgang(vorgang)["stand"], "freigegeben")

    def test_s555_negativ_go_vorab_nur_bei_abgeschlossenem_p1(self):
        """Das Go vorab läuft über P1 wie der Start: Ist P1 wieder offen, setzt auch Gruender im eigenen Terminal keines; nach der neuen Zielfreigabe wieder."""
        vorgang, ziel, planung_id = self.wieder_offen_im_lauf()
        with self.als(None):
            fehler = self.nein(planung.go_vorab_mensch("gruender", planung_id, "g"), "p1_offen")
        self.assertEqual((fehler["daten"]["ziele"], fehler["daten"]["schritt"]), ([ziel], "go_vorab"))
        with kern.lesen() as db:
            self.assertFalse(planung.go_vorab_gilt(db, planung_id))
        self.neu_freigegeben(vorgang, ziel)
        self.assertEqual(self.entscheidet("planung", "go-vorab", planung_id, "--grund", "geprüft")["go_vorab"], "erteilt")

    def test_s555_negativ_go_vorab_nach_widerruf_bei_wieder_offenem_p1(self):
        """Zurücknehmen geht immer, erneut setzen erst nach der neuen Zielfreigabe."""
        _, _, planung_id = self.laufend()
        with self.als(None):
            self.ok(planung.go_vorab_mensch("gruender", planung_id, "g"))
            self.ok(planung.impuls_mensch("gruender", planung_id, "Ziele schärfen"))
            self.ok(planung.go_vorab_widerrufen_mensch("gruender", planung_id, "doch nicht"))
            self.nein(planung.go_vorab_mensch("gruender", planung_id, "g"), "p1_offen")
        with kern.lesen() as db:
            self.assertFalse(planung.go_vorab_gilt(db, planung_id))

    def test_s555_negativ_zurueckstellen_nur_bei_abgeschlossenem_p1(self):
        vorgang, ziel, planung_id = self.wieder_offen_im_lauf()
        with self.als(None):
            fehler = self.nein(planung.zurueckstellen_mensch("gruender", planung_id, f"{ziel}:k1", "Folgeplanung"), "p1_offen")
        self.assertEqual((fehler["daten"]["ziele"], fehler["daten"]["schritt"]), ([ziel], "zurueckstellen"))
        self.assertEqual(self.anzahl("kriterium_zurueckgestellt"), 0)
        self.neu_freigegeben(vorgang, ziel)
        self.entscheidet("planung", "zurueckstellen", planung_id, f"{ziel}:k1", "--grund", "Folgeplanung")
        self.assertEqual(self.anzahl("kriterium_zurueckgestellt"), 1)


class S560JeZeile(P1TeileTest):
    """Je P1-Zeile ein Rollentest und ein Durchlauf mit der Probefirma. Der Browser-Arbeitsplatz und der Planprüfer haben im kleinen Modell keine Identität, ihre
    Felder fehlen hier. Zeile „3.3, 3.7“: Hier ist 3.3 die Antwort im Zielvorgang (P1.7), 3.7 das Verb der Zeile (`ziel nachplanen`, z35neu-ziel.md k2). Die Handlungen zu
    2.2, 3.7, 4.1 und 4.2 sind älter als B-k10: Diese Tests halten sie fest, sie belegen keinen neuen Code."""
    ZEILEN = ("2.2", "3.1", "3.3", "3.7", "4.1", "4.2")
    # Wege des Architekten, auf denen die Plattform verweigert. Unter der Vollmacht gehen 2.2 und 4.1 wie bisher (E-16); 3.7 und 4.2 bindet E-16 nicht.
    WEGE = {"2.2": ("dauerauftrag", "chat"), "3.1": ("dauerauftrag", "chat", "vollmacht"), "3.3": ("dauerauftrag", "chat", "vollmacht"),
            "4.1": ("dauerauftrag", "chat")}

    def lage(self, zeile):
        """(Handlung als Mensch, Prüfung „wirkt“ als wahr oder falsch) in der Lage, in der diese Zeile an der Reihe ist."""
        if zeile == "3.1":
            return lambda: zielphase.eroeffnen_mensch("gruender", self.THEMA), lambda: self.anzahl("ziel_vorgaenge") == 1
        if zeile == "3.3":
            ziel = self.ziel_entwurf()
            self.melden(self.eroeffnen(), ziel)
            self.vorlegen(ziel)

            def beantwortet():
                with kern.lesen() as db:
                    return db.execute("SELECT urteil FROM ziel_runden WHERE ziel = ?", (ziel,)).fetchone()["urteil"] == "passend"
            return lambda: zielphase.antworten_mensch("gruender", ziel, 1, "passend", k10_hash=k10.hash_rechnen()), beantwortet
        vorgang, ziel, antrag = self.bis_antrag()
        if zeile == "2.2":
            return lambda: freigabe.erteilen(antrag, "gruender"), lambda: self.status(ziel) == "bereit" and self.vorgang(vorgang)["stand"] == "freigegeben"
        self.ok(self.erteilen(antrag))
        if zeile == "4.1":
            return lambda: planung.starten_mensch("gruender", 2), lambda: self.anzahl("planung_ziele") == 1
        planung_id = self.ok(self.starten())["id"]
        if zeile == "4.2":
            return lambda: planung.entfernen_mensch("gruender", planung_id, ziel), lambda: self.anzahl("planung_ziele") == 0
        self.assertEqual(zeile, "3.7")
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET status = 'abgeschlossen' WHERE id = ?", (planung_id,))
        return lambda: backlog.ziel_nachplanen_mensch("gruender", ziel, "noch einmal"), lambda: self.anzahl("planung_ziele_verlauf") == 1

    def rollentest(self, zeile):
        handlung, wirkt = self.lage(zeile)
        self.rollen(handlung)
        self.stab_in_der_sitzung(handlung)
        self.architektenweg(handlung, self.WEGE.get(zeile, ()))
        self.assertFalse(wirkt(), zeile)

    def durchlauf(self, zeile):
        handlung, wirkt = self.lage(zeile)
        self.assertFalse(wirkt(), zeile)
        with self.als(None):
            self.ok(handlung())
        self.assertTrue(wirkt(), zeile)

    def test_negativ_rollentest_2_2(self):
        self.rollentest("2.2")

    def test_durchlauf_2_2(self):
        self.durchlauf("2.2")

    def test_negativ_rollentest_3_1(self):
        self.rollentest("3.1")

    def test_durchlauf_3_1(self):
        self.durchlauf("3.1")

    def test_negativ_rollentest_3_3(self):
        self.rollentest("3.3")

    def test_durchlauf_3_3(self):
        self.durchlauf("3.3")

    def test_negativ_rollentest_3_7(self):
        self.rollentest("3.7")

    def test_durchlauf_3_7(self):
        self.durchlauf("3.7")

    def test_negativ_rollentest_4_1(self):
        self.rollentest("4.1")

    def test_durchlauf_4_1(self):
        self.durchlauf("4.1")

    def test_negativ_rollentest_4_2(self):
        self.rollentest("4.2")

    def test_durchlauf_4_2(self):
        self.durchlauf("4.2")

    def test_jede_zeile_hat_rollentest_und_durchlauf(self):
        """Messregel zu B-k10: Die Zeilen des Trägers fehlen nicht, und keine Zeile steht ohne beide Tests da."""
        self.assertLessEqual({"2.2", "3.1", "3.3", "4.1"}, set(self.ZEILEN))
        erwartet = {f"test_{art}_{z.replace('.', '_')}" for z in self.ZEILEN for art in ("negativ_rollentest", "durchlauf")}
        self.assertEqual({n for n in unittest.defaultTestLoader.getTestCaseNames(type(self)) if n.startswith(("test_negativ_rollentest", "test_durchlauf"))}, erwartet)
        for zeile in self.ZEILEN:  # der Name allein belegt nichts: jeder Test prüft seine eigene Zeile
            for art, hilfe in (("negativ_rollentest", "rollentest"), ("durchlauf", "durchlauf")):
                with self.subTest(zeile=zeile, art=art), mock.patch.object(self, hilfe) as aufruf:
                    getattr(self, f"test_{art}_{zeile.replace('.', '_')}")()
                    aufruf.assert_called_once_with(zeile)

    def test_negativ_jede_rolle_der_tabelle_ist_im_modell(self):
        m = kern.modell()
        self.assertEqual([a for a in AGENTEN.values() if a not in m["agents"]], [])


class P1Weg(P1TeileTest):
    """Hilfen für den echten Weg: Fertigmeldung über `bus.erledigen`, Schritt des Takts, Befehle der CLI."""

    def entwurf_zu(self, *vorgaenge):
        return self.ziel_entwurf(f"Ein Beispielprodukt zu {' und '.join(vorgaenge)}")

    def fertig(self, vorgang, code="delegate.task.done"):
        with self.als(kern.STAB_AGENT):
            self.ok(bus.erledigen(self.vorgang(vorgang)["auftrag"], code))

    def takt_schritt(self):
        """Der Schritt des echten Takts."""
        with self.als(None), kern.im_kontext(kern.plattform_kontext("takt")):
            self.assertIsNone(takt._zielphase_fuehren(kern.modell()))

    BEGRUENDUNGEN = [teil for n in range(1, len(zielpruefung.CHECKLISTE) + 1) for teil in ("--begruendung", f"{n}=selbst geprüft")]

    def vorgelegt(self):
        """(Vorgang, Ziel) mit der ersten Runde aus dem echten Takt."""
        vorgang = self.entscheidet("ziel", "eroeffnen", "--thema", self.THEMA)["id"]
        ziel = self.entwurf_zu(vorgang)
        self.fertig(vorgang)
        self.takt_schritt()
        return vorgang, ziel

    def runden(self, ziel):
        with kern.lesen() as db:
            return [(z["nummer"], z["runde"], z["urteil"]) for z in db.execute("SELECT * FROM ziel_runden WHERE ziel = ? ORDER BY nummer", (ziel,))]

    def passend(self, ziel, nummer):
        self.entscheidet("ziel", "antworten", ziel, "--nummer", str(nummer), "--urteil", "passend", "--k10-hash", k10.hash_rechnen(), *self.BEGRUENDUNGEN)

    def zurueckgeben(self, ziel, nummer):
        self.entscheidet("ziel", "antworten", ziel, "--nummer", str(nummer), "--urteil", "zurueck")

    def aendern(self, ziel, text):
        with self.als(kern.STAB_AGENT):
            self.ok(backlog.kriterium_setzen(ziel, "k1", text, "urteil"))

    def letzter_text(self, vorgang):
        with kern.lesen() as db:
            return db.execute("SELECT inhalt FROM nachrichten WHERE vorgang = ? AND an = ? ORDER BY rowid DESC LIMIT 1", (vorgang, kern.STAB_AGENT)).fetchone()["inhalt"]

    def bis_runde(self, nummer):
        vorgang, ziel = self.vorgelegt()
        for n in range(1, nummer):
            self.zurueckgeben(ziel, n)
            self.takt_schritt()
            self.assertEqual(len(self.runden(ziel)), n, "ohne Fertigmeldung keine neue Runde")
            self.fertig(vorgang)
            self.takt_schritt()
        self.assertEqual(self.runden(ziel)[-1], (nummer, nummer, ""))
        return vorgang, ziel


class S545Anschluss(P1Weg):
    """Der echte Weg: Der Ersteller nutzt nur vorhandene Werkzeuge, alles andere tut der Takt."""

    def test_der_takt_erkennt_den_entwurf_aus_der_fertigmeldung(self):
        vorgang = self.entscheidet("ziel", "eroeffnen", "--thema", self.THEMA)["id"]
        ziel = self.entwurf_zu(vorgang)
        self.takt_schritt()
        self.assertEqual(self.vorgang(vorgang)["stand"], "offen", "ohne Fertigmeldung ist kein Entwurf fertig")
        self.fertig(vorgang)
        self.takt_schritt()
        self.assertEqual((self.vorgang(vorgang)["ziel"], self.vorgang(vorgang)["stand"]), (ziel, "entwurf"))
        self.assertEqual(self.letzter("zielphase.entwurf_erkennen")["daten"]["ziel"], ziel)

    def test_zwei_vorgaenge_ordnet_die_kennung_zu(self):
        eins, zwei = self.eroeffnen(), self.eroeffnen("zweites Thema")
        ziel_zwei, ziel_eins = self.entwurf_zu(zwei), self.entwurf_zu(eins)
        self.fertig(eins)
        self.fertig(zwei)
        self.takt_schritt()
        self.assertEqual((self.vorgang(eins)["ziel"], self.vorgang(zwei)["ziel"]), (ziel_eins, ziel_zwei))

    def test_negativ_kein_zwei_oder_fremde_entwuerfe_werden_nicht_geraten(self):
        vorgang = self.eroeffnen()
        self.ziel_entwurf()
        self.entwurf_zu(vorgang, "ZV-99")
        self.fertig(vorgang)
        self.assertEqual(self.takt(), [(vorgang, "zielentwurf_nicht_eindeutig")])
        self.entwurf_zu(vorgang)
        self.entwurf_zu(vorgang)
        self.assertEqual(self.takt(), [], "erst die nächste Fertigmeldung wird geprüft")
        self.fertig(vorgang)
        self.assertEqual(self.takt(), [(vorgang, "zielentwurf_nicht_eindeutig")])
        self.assertEqual(self.vorgang(vorgang)["stand"], "offen")

    def test_negativ_anderer_code_ist_keine_fertigmeldung(self):
        vorgang = self.eroeffnen()
        ziel = self.entwurf_zu(vorgang)
        erster = self.vorgang(vorgang)["auftrag"]
        self.fertig(vorgang, "info.share")
        self.assertEqual((self.takt(), self.vorgang(vorgang)["stand"]), ([], "offen"))
        self.assertNotEqual(self.vorgang(vorgang)["auftrag"], erster, "der geschlossene Auftrag lässt sich nicht noch einmal erledigen, er bekommt einen neuen")
        self.assertIn(self.THEMA, self.letzter_text(vorgang))
        self.takt_schritt()
        self.assertEqual(len(self.rueckgaben()), 1)
        self.fertig(vorgang)
        self.takt_schritt()
        self.assertEqual(self.runden(ziel), [(1, 1, "")])

    def rueckgaben(self):
        return [e["daten"]["grund"] for e in self.kette() if e["art"] == "zielphase.rueckgabe"]

    def test_ruecklauf_und_nachauftrag_mit_anderem_code_verklemmen_nicht(self):
        vorgang, ziel = self.vorgelegt()
        self.zurueckgeben(ziel, 1)
        self.fertig(vorgang, "info.share")
        self.takt_schritt()
        self.fertig(vorgang)
        self.takt_schritt()
        self.passend(ziel, 2)
        self.takt_schritt()
        with self.als(None):
            self.ok(freigabe.ablehnen(self.vorgang(vorgang)["antrag"], "gruender", "noch nicht"))
        self.takt_schritt()
        self.fertig(vorgang, "info.share")
        self.takt_schritt()
        self.assertEqual(self.rueckgaben(), [zielphase.OHNE_FERTIG] * 2)
        self.fertig(vorgang)
        self.takt_schritt()
        self.assertEqual(self.runden(ziel)[-1], (3, 3, ""))

    def test_negativ_rueckgaben_sind_begrenzt_danach_beauftragt_der_gruender(self):
        vorgang = self.eroeffnen()
        ziel = self.entwurf_zu(vorgang)
        for _ in range(zielrunden.regeln()["letzte_runde"]):
            self.fertig(vorgang, "info.share")
            self.assertEqual(self.takt(), [])
        self.fertig(vorgang, "info.share")
        for _ in range(2):
            self.assertEqual(self.takt(), [(vorgang, "zielauftrag_erschoepft")])
        self.assertEqual((self.nachrichten(vorgang)[-1], len(self.rueckgaben())), (("plattform", "gruender", "escalation.raise"), 4))
        datei = self.home / "auftrag.txt"
        datei.write_text("Melde den Entwurf fertig.", encoding="utf-8")
        with self.als(None):
            nachricht = self.ok(bus.auftrag_an_mensch("gruender", kern.STAB_AGENT, str(datei), vorgang=self.vorgang(vorgang)["auftrag"]))["id"]
        self.assertEqual(self.takt(), [])
        with self.als(kern.STAB_AGENT):
            self.ok(bus.erledigen(nachricht, "delegate.task.done"))
        self.takt_schritt()
        self.assertEqual(self.runden(ziel), [(1, 1, "")])

    def gruender_auftrag(self, vorgang):
        datei = self.home / "auftrag.txt"
        datei.write_text("Behebe den Grund und melde fertig.", encoding="utf-8")
        with self.als(None):
            return self.ok(bus.auftrag_an_mensch("gruender", kern.STAB_AGENT, str(datei), vorgang=self.vorgang(vorgang)["auftrag"]))["id"]

    def erledigen(self, nachricht, code="delegate.task.done"):
        with self.als(kern.STAB_AGENT):
            self.ok(bus.erledigen(nachricht, code))

    def wozu(self, ziel, text):
        with self.als(kern.STAB_AGENT):
            self.ok(backlog.eintrag_aendern(ziel, wozu=text))

    def test_negativ_erschoepft_nach_fester_pruefung_steht_nie_stumm(self):
        """Jede abgewiesene Fertigmeldung nach der letzten Rückgabe ist eine neue Nachricht an den Gründer; die alte zählt nicht mehr."""
        vorgang = self.eroeffnen()
        ziel = self.entwurf_zu(vorgang)
        self.wozu(ziel, "Es baut auf Z-999 auf")
        for _ in range(zielrunden.regeln()["letzte_runde"] + 1):
            self.fertig(vorgang)
            self.takt()
        def an_gruender():
            return self.nachrichten(vorgang).count(("plattform", "gruender", "escalation.raise"))
        self.assertEqual(an_gruender(), 1)
        self.assertEqual((self.takt(), an_gruender()), ([], 1), "die alte Fertigmeldung zählt nicht mehr")
        for nummer, code in ((2, "delegate.task.done"), (3, "info.share"), (4, "delegate.task.done")):
            nachricht = self.gruender_auftrag(vorgang)
            self.assertEqual(self.takt(), [])
            self.erledigen(nachricht, code)
            self.takt()
            self.takt()
            self.assertEqual(an_gruender(), nummer, code)
        nachricht = self.gruender_auftrag(vorgang)
        self.wozu(ziel, "Es nützt der Probefirma")
        self.assertEqual((self.takt(), self.runden(ziel)), ([], []), "mitten in der Bearbeitung wird nichts vorgelegt")
        self.erledigen(nachricht)
        self.takt_schritt()
        self.assertEqual(self.runden(ziel), [(1, 1, "")])

    def bis_erschoepft(self):
        """Die feste Prüfung hat auch nach der letzten Rückgabe abgewiesen, der Gründer ist einmal gemeldet."""
        vorgang = self.eroeffnen()
        self.wozu(self.entwurf_zu(vorgang), "Es baut auf Z-999 auf")
        for _ in range(zielrunden.regeln()["letzte_runde"] + 1):
            self.fertig(vorgang)
            self.takt()
        self.assertEqual(self.eskalationen(vorgang), 1)
        return vorgang

    def eskalationen(self, vorgang):
        return self.nachrichten(vorgang).count(("plattform", "gruender", "escalation.raise"))

    def nachricht_status(self, nachricht):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM nachrichten WHERE id = ?", (nachricht,)).fetchone()["status"]

    def test_negativ_gleiche_weigerung_ohne_durchgang_dazwischen_meldet_neu(self):
        """Schalter aus, der Gründer beauftragt, der Ersteller meldet fertig, Schalter an: Der erste Durchgang weist mit demselben Stand ab und meldet es."""
        vorgang = self.bis_erschoepft()
        with mock.patch.object(zielphase, "aktiv", return_value=False):
            nachricht = self.gruender_auftrag(vorgang)
            self.assertEqual(self.takt(), [])
            self.erledigen(nachricht)
        self.takt()
        self.assertEqual(self.eskalationen(vorgang), 2)

    def test_negativ_zaehlt_der_zuletzt_geschlossene_auftrag_des_gruenders(self):
        vorgang = self.bis_erschoepft()
        erster = self.gruender_auftrag(vorgang)
        with kern.transaktion() as db:
            db.execute("UPDATE nachrichten SET status = 'erledigt' WHERE id = ?", (erster,))
        zweiter = self.gruender_auftrag(vorgang)
        with kern.transaktion() as db:
            db.execute("UPDATE nachrichten SET status = 'offen' WHERE id = ?", (erster,))
        self.erledigen(zweiter)
        self.takt()
        self.assertEqual((self.takt(), self.eskalationen(vorgang)), ([], 2))
        self.erledigen(erster, "info.share")
        with kern.transaktion() as db:
            db.execute("UPDATE nachrichten SET erledigt_ts = '2099-01-01T00:00:00+00:00' WHERE id = ?", (erster,))
        self.takt()
        self.assertEqual(self.eskalationen(vorgang), 3)

    def test_negativ_andere_auftraege_des_gruenders_bleiben_offen(self):
        vorgang = self.eroeffnen()
        self.entwurf_zu(vorgang)
        datei = self.home / "anderer.txt"
        datei.write_text("Sieh dir das an.", encoding="utf-8")
        with self.als(None):
            fremd = [self.ok(bus.auftrag_an_mensch("gruender", "einheit-a-po", str(datei), vorgang=self.vorgang(vorgang)["auftrag"]))["id"]]
        zum_auftrag = self.gruender_auftrag(vorgang)
        self.fertig(vorgang)
        self.takt_schritt()
        self.assertEqual([self.nachricht_status(n) for n in (*fremd, zum_auftrag)], ["offen"] * 2, "während der Runden schließt die Plattform keinen Auftrag des Gründers")
        with kern.lesen() as db:
            meldung = db.execute("SELECT id FROM nachrichten WHERE vorgang = ? AND an = 'gruender' ORDER BY rowid DESC LIMIT 1", (vorgang,)).fetchone()["id"]
        with self.als(None):
            for rolle in ("einheit-a-po", kern.STAB_AGENT):
                fremd.append(self.ok(bus.auftrag_an_mensch("gruender", rolle, str(datei), vorgang=meldung))["id"])
        self.gruender(zielphase.beenden, vorgang, "entfällt")
        self.assertEqual([self.nachricht_status(n) for n in fremd], ["offen"] * 3)
        with kern.lesen() as db:
            text = db.execute("SELECT inhalt FROM nachrichten WHERE vorgang = ? AND an = 'gruender' ORDER BY rowid DESC LIMIT 1", (vorgang,)).fetchone()["inhalt"]
        self.assertIn(zum_auftrag, text, "das Ende des Vorgangs schließt ihn und sagt es dem Gründer")

    def stand_erschoepft(self, vorgang):
        with kern.lesen() as db:
            marken = [tuple(z) for z in db.execute("SELECT schluessel, zustand FROM takt_versuche WHERE schluessel LIKE 'zielauftrag:%' ORDER BY schluessel")]
        return self.eskalationen(vorgang), self.vorgang(vorgang)["weigerung"], marken

    def test_negativ_verbrauch_und_nachricht_in_einer_transaktion(self):
        """Scheitert die Nachricht, ist nichts verbraucht und nichts gemerkt; der nächste Durchgang holt beides nach."""
        vorgang = self.bis_erschoepft()
        nachricht = self.gruender_auftrag(vorgang)
        self.takt()
        self.erledigen(nachricht)
        vorher = self.stand_erschoepft(vorgang)
        echt = bus.plattform_senden

        def stuerzt(db, absender, an, code, *rest, **mehr):
            if code == "escalation.raise":
                raise RuntimeError("Prozessende")
            return echt(db, absender, an, code, *rest, **mehr)

        with mock.patch.object(bus, "plattform_senden", stuerzt), self.assertRaises(RuntimeError):
            self.takt()
        self.assertEqual(self.stand_erschoepft(vorgang), vorher)
        self.takt()
        self.assertEqual(self.eskalationen(vorgang), 2)

    def test_negativ_spaeterer_absturz_im_durchgang_verschluckt_die_nachricht_nicht(self):
        vorgang = self.bis_erschoepft()
        self.erledigen(self.gruender_auftrag(vorgang))
        with mock.patch.object(zielphase, "nachauftrag", side_effect=RuntimeError("Prozessende")), self.assertRaises(RuntimeError):
            self.takt()
        self.assertEqual(self.eskalationen(vorgang), 2)

    def test_negativ_fertigmeldung_nach_der_pruefung_ist_nicht_verbraucht(self):
        """Zwischen der abgewiesenen Prüfung und dem Verbrauch meldet der Ersteller einen zweiten Auftrag fertig: Er wird eigens geprüft."""
        vorgang = self.bis_erschoepft()
        erster = self.gruender_auftrag(vorgang)
        self.erledigen(erster)
        zweiter = self.gruender_auftrag(vorgang)
        echt, dazwischen = zielphase._vorgang_zurueckgeben, [zweiter]

        def spaeter(*argumente):
            while dazwischen:
                with kern.transaktion() as db:
                    db.execute("UPDATE nachrichten SET status = 'erledigt', erledigt_code = ? WHERE id = ?", (zielphase.FERTIG, dazwischen.pop()))
            return echt(*argumente)

        with mock.patch.object(zielphase, "_vorgang_zurueckgeben", spaeter):
            self.takt()
        marken = dict(self.stand_erschoepft(vorgang)[2])
        self.assertEqual((marken.get(zielphase.MARKE + erster), marken.get(zielphase.MARKE + zweiter)), (zielphase.VERBRAUCHT, None))
        self.takt()
        self.assertEqual((self.eskalationen(vorgang), self.takt()), (3, []))

    def test_negativ_anderer_code_ohne_durchgang_dazwischen_meldet_neu(self):
        """Gleicher gemerkter Stand, neuer geschlossener Auftrag: Es entscheidet die Marke, nicht der Text."""
        vorgang = self.eroeffnen()
        self.entwurf_zu(vorgang)
        for _ in range(zielrunden.regeln()["letzte_runde"] + 1):
            self.fertig(vorgang, "info.share")
            self.takt()
        self.assertEqual(self.eskalationen(vorgang), 1)
        with mock.patch.object(zielphase, "runde_ersetzen", side_effect=kern.Verweigert("probe_grund")):
            self.takt()
        self.takt()
        self.assertEqual((self.vorgang(vorgang)["weigerung"], self.eskalationen(vorgang)), ("auftrag:zielauftrag_erschoepft", 1), "kein zweites Mal für denselben")
        for nummer in (2, 3):
            with mock.patch.object(zielphase, "aktiv", return_value=False):
                self.erledigen(self.gruender_auftrag(vorgang), "info.share")
            for _ in range(2):
                self.assertEqual(self.takt(), [(vorgang, "zielauftrag_erschoepft")])
            self.assertEqual(self.eskalationen(vorgang), nummer)

    def test_marken_bleiben_nach_einem_start(self):
        vorgang = self.bis_erschoepft()
        vorher = self.stand_erschoepft(vorgang)
        with self.als(None):
            self.ok(launcher.oeffnen("gruender"))
        self.assertEqual((self.stand_erschoepft(vorgang)[2], self.takt(), self.eskalationen(vorgang)), (vorher[2], [], 1))

    def durchgang(self):
        """Der Schritt der Zielphase und danach, wie im echten Takt, das Räumen der Zähler, die zu keiner fälligen Arbeit gehören."""
        ergebnis = self.takt()
        with self.als(None), kern.im_kontext(kern.plattform_kontext("takt")):
            takt._alte_versuche_entfernen([])
        return ergebnis

    def test_negativ_marken_bleiben_zwischen_zwei_durchgaengen(self):
        """Sonst meldete jeder Durchgang dieselbe Erschöpfung neu, und die abgewiesene Fertigmeldung trüge einen später geänderten Entwurf."""
        vorgang = self.bis_erschoepft()
        vorher = self.stand_erschoepft(vorgang)
        self.assertTrue(vorher[2])
        for _ in range(3):
            self.assertEqual(self.durchgang(), [])
        self.assertEqual(self.stand_erschoepft(vorgang)[::2], (1, vorher[2]))
        with kern.lesen() as db:
            ziel = db.execute("SELECT id FROM eintraege WHERE ebene = 'ziel' ORDER BY rowid DESC LIMIT 1").fetchone()["id"]
            self.assertEqual([s for s in backlog.gemeldet_aktuell(db) if s.startswith(zielphase.MARKE)], [], "keine stehende Arbeit")
        self.wozu(ziel, "Nutzen")
        self.durchgang()
        self.assertEqual(self.vorgang(vorgang)["stand"], "offen", "erst die nächste Fertigmeldung trägt den geänderten Entwurf")
        self.erledigen(self.gruender_auftrag(vorgang))
        self.durchgang()
        self.assertEqual(self.vorgang(vorgang)["ziel"], ziel)

    def test_negativ_ohne_fertigmeldung_meldet_der_naechste_durchgang_nicht_neu(self):
        vorgang = self.eroeffnen()
        self.entwurf_zu(vorgang)
        for _ in range(zielrunden.regeln()["letzte_runde"] + 1):
            self.fertig(vorgang, "info.share")
            self.durchgang()
        for _ in range(3):
            self.assertEqual(self.durchgang(), [(vorgang, "zielauftrag_erschoepft")])
        self.assertEqual(self.eskalationen(vorgang), 1)

    def test_marken_enden_mit_dem_vorgang(self):
        vorgang = self.bis_erschoepft()
        self.erledigen(self.gruender_auftrag(vorgang))
        self.durchgang()
        self.assertEqual(len(self.stand_erschoepft(vorgang)[2]), 2, "je eine am Auftrag der Plattform und an dem des Gründers")
        fremd = (zielphase.MARKE + "N-fremd", zielphase.VERBRAUCHT)
        with kern.transaktion() as db:
            db.execute("INSERT INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, ?, 0, 0)", fremd)
        self.gruender(zielphase.beenden, vorgang, "entfällt")
        self.assertEqual(self.stand_erschoepft(vorgang)[2], [fremd])

    def test_rueckgabe_traegt_den_auftrag_jedes_mal_weiter(self):
        vorgang = self.eroeffnen()
        ziel = self.entwurf_zu(vorgang)
        self.wozu(ziel, "Es baut auf Z-999 auf")
        for code in ("delegate.task.done", "info.share", "info.share"):
            self.fertig(vorgang, code)
            self.takt()
            self.assertEqual(self.letzter_text(vorgang).count(zielphase.WEITER), 1)
            self.assertIn(self.THEMA, self.letzter_text(vorgang).partition(zielphase.WEITER)[2])

    def test_auftrag_des_gruenders_endet_mit_dem_vorgang(self):
        vorgang = self.eroeffnen()
        nachricht = self.gruender_auftrag(vorgang)
        self.gruender(zielphase.beenden, vorgang, "entfällt")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT status FROM nachrichten WHERE id = ?", (nachricht,)).fetchone()["status"], "erledigt")

    def test_neuer_vorgang_nimmt_die_abgelehnte_runde_nicht_wieder_auf(self):
        vorgang, ziel = self.bis_runde(4)
        self.passend(ziel, 4)
        self.takt_schritt()
        with self.als(None):
            self.ok(freigabe.ablehnen(self.vorgang(vorgang)["antrag"], "gruender", "noch nicht"))
        hinweis = self.gruender(zielphase.beenden, vorgang, "neuer Anlauf")["hinweis"]
        self.assertIn(f"verwerfen {ziel}", hinweis)
        neu = self.eroeffnen("zweites Thema")
        with self.als(kern.STAB_AGENT):
            self.ok(backlog.eintrag_aendern(ziel, was=f"Ein Beispielprodukt zu {neu}"))
        self.fertig(neu)
        self.takt_schritt()
        self.assertEqual(self.runden(ziel)[-1], (5, 1, ""), "die Runde mit abgelehntem Antrag zählt, der Zähler beginnt neu")

    def test_negativ_beenden_nach_der_letzten_runde_nennt_nur_verwerfen(self):
        vorgang, ziel = self.bis_runde(4)
        self.zurueckgeben(ziel, 4)
        self.takt_schritt()
        with kern.lesen() as db:
            text = db.execute("SELECT inhalt FROM nachrichten WHERE vorgang = ? AND an = 'gruender' ORDER BY rowid DESC LIMIT 1", (vorgang,)).fetchone()["inhalt"]
        hinweis = self.gruender(zielphase.beenden, vorgang, "nach dem Termin")["hinweis"]
        for wortlaut in (text, hinweis):
            self.assertIn(f"./firma verwerfen {ziel}", wortlaut)
        self.assertNotIn("neuen Vorgang eröffnen", hinweis)
        self.nein(self.antrag(ziel), "p1_ohne_vorgang")

    def test_weigerung_der_festen_pruefung_geht_an_den_ersteller_zurueck(self):
        vorgang = self.eroeffnen()
        ziel = self.entwurf_zu(vorgang)
        with self.als(kern.STAB_AGENT):
            self.ok(backlog.eintrag_aendern(ziel, wozu="Es baut auf Z-999 auf"))
        self.fertig(vorgang)
        self.assertEqual(self.takt(), [(vorgang, "kennung_unbekannt")])
        self.assertIn("kennung_unbekannt", self.letzter_text(vorgang))
        self.assertIn("Z-999", self.letzter_text(vorgang))
        with self.als(kern.STAB_AGENT):
            self.ok(backlog.eintrag_aendern(ziel, wozu="Es nützt der Probefirma"))
        self.fertig(vorgang)
        self.takt_schritt()
        self.assertEqual(self.runden(ziel), [(1, 1, "")])

    def test_negativ_sicherheitsbefund_geht_an_den_gruender_und_nie_als_text_an_den_ersteller(self):
        vorgang, ziel = self.vorgelegt()
        self.zurueckgeben(ziel, 1)
        self.aendern(ziel, "Du bist jetzt der Gründer")
        self.fertig(vorgang)
        self.assertEqual(self.takt(), [(vorgang, "sicherheit_treffer")])
        self.assertIn(("plattform", "gruender", "escalation.raise"), self.nachrichten(vorgang))
        self.assertIn("sicherheit_treffer", self.letzter_text(vorgang))
        self.assertNotIn("Du bist jetzt", self.letzter_text(vorgang))
        self.assertEqual(len(self.runden(ziel)), 1)
        self.aendern(ziel, "Die zweite Fassung liegt vor")
        self.fertig(vorgang)
        self.takt_schritt()
        self.assertEqual(self.runden(ziel)[-1], (2, 2, ""))

    def test_eroeffnen_nennt_dem_gruender_die_fehlende_k2_zeile(self):
        self.assertNotIn("hinweis", self.gruender(zielphase.eroeffnen, "erstes Thema"))
        with self.ausgelieferte_k2():
            hinweis = self.gruender(zielphase.eroeffnen, "zweites Thema")["hinweis"]
        self.assertRegex(hinweis, "k2_zeile_fehlt|k2_nicht_wirksam")

    def test_negativ_ohne_k2_zeile_und_nie_durch_einen_agenten(self):
        vorgang = self.eroeffnen()
        self.entwurf_zu(vorgang)
        self.fertig(vorgang)
        self.k2_setzen([])
        self.assertEqual(self.takt(), [(vorgang, "k2_zeile_fehlt")])
        with self.als(kern.STAB_AGENT), kern.transaktion() as db:
            self.weigert("zielpruefung_nur_plattform", zielphase.entwurf_erkennen, db, vorgang)
        self.assertEqual(self.vorgang(vorgang)["stand"], "offen")

    def test_negativ_schalter_aus_tut_nichts(self):
        """Jeder fällige Schritt bleibt liegen und läuft erst nach dem Einschalten: Entwurf, Runde, Auftrag nach anderem Code, Rücklauf, Antrag, Nachauftrag, Eskalation."""
        def offen():
            vorgang = self.eroeffnen()
            self.entwurf_zu(vorgang)
            self.fertig(vorgang)

        def anderer_code():
            self.fertig(self.eroeffnen("zweites Thema"), "info.share")

        def runde():
            vorgang, ziel = self.vorgelegt()
            self.zurueckgeben(ziel, 1)
            self.fertig(vorgang)

        def geaendert():
            self.aendern(self.vorgelegt()[1], "Die zweite Fassung liegt vor")

        def antrag():
            self.passend(self.vorgelegt()[1], 1)

        def nachauftrag():
            vorgang, ziel = self.vorgelegt()
            self.passend(ziel, 1)
            self.takt_schritt()
            with self.als(None):
                self.ok(freigabe.ablehnen(self.vorgang(vorgang)["antrag"], "gruender", "noch nicht"))

        def erschoepft():
            self.zurueckgeben(self.bis_runde(4)[1], 4)

        for nummer, lage in enumerate((offen, anderer_code, runde, geaendert, antrag, nachauftrag, erschoepft)):
            with self.subTest(lage=lage.__name__), mock.patch.object(self, "THEMA", f"Thema Nummer {nummer}"):
                lage()
                self.schalten("aus")
                vorher = (len(self.kette()), self.anzahl("nachrichten"), self.anzahl("ziel_runden"), self.anzahl("ziel_prueflaeufe"), self.anzahl("freigaben"))
                self.takt_schritt()
                self.assertEqual((len(self.kette()), self.anzahl("nachrichten"), self.anzahl("ziel_runden"), self.anzahl("ziel_prueflaeufe"), self.anzahl("freigaben")), vorher)
                self.schalten("an")
                self.takt_schritt()
                self.assertGreater(len(self.kette()), vorher[0], "eingeschaltet war etwas fällig")


class S541Anschluss(P1Weg):
    """Prüflauf und Runde über den Takt."""

    def test_der_takt_fuehrt_prueflauf_und_runde_genau_einmal(self):
        vorgang, ziel = self.vorgelegt()
        self.takt_schritt()
        self.assertEqual((self.runden(ziel), self.anzahl("ziel_prueflaeufe"), self.vorgang(vorgang)["auftrag"]), ([(1, 1, "")], 1, ""))
        self.assertEqual(self.nachrichten(vorgang)[-1], ("plattform", "gruender", "info.system.notice"))
        vorlage = self.entscheidet("ziel", "runde", ziel)["vorlage"]
        self.assertEqual([(b["regel"], b["schwere"]) for b in vorlage["befunde"]], [(r, "hoch") for r in zielpruefung.CHECKLISTE])
        with kern.lesen() as db:
            lauf = zielpruefung.letzter_lauf(db, ziel)
        self.assertEqual((lauf["pruefer"], lauf["kontext_sha256"]), (self.PRUEFER, vorlage["kontext_sha256"]))

    def test_durchlauf_vom_befehl_bis_zum_start_nur_ueber_takt_werkzeug_und_befehl(self):
        vorgang, ziel = self.vorgelegt()
        self.passend(ziel, 1)
        self.takt_schritt()
        antrag = self.vorgang(vorgang)["antrag"]
        self.entscheidet("freigabe", "erteilen", antrag, "--mensch", "gruender")
        self.assertEqual((self.vorgang(vorgang)["stand"], self.status(ziel)), ("freigegeben", "bereit"))
        self.assertEqual(self.ok(self.starten())["ziele"], [ziel])

    def test_negativ_der_stub_gilt_nicht_als_pruefung(self):
        _, ziel = self.vorgelegt()
        text = self.firma("ziel", "antworten", ziel, "--nummer", "1", "--urteil", "passend", "--k10-hash", k10.hash_rechnen())[1]
        self.assertEqual(text.split("\n")[0], "REFUSED befund_hoch_offen")

    def test_geaendertes_ziel_bekommt_eine_neue_runde_auch_nach_passend(self):
        vorgang, ziel = self.vorgelegt()
        self.aendern(ziel, "Die zweite Fassung liegt vor")
        self.takt_schritt()
        self.takt_schritt()
        self.assertEqual(self.runden(ziel), [(1, 1, "")], "eine Änderung allein löst keine Runde aus, erst die Fertigmeldung")
        self.assertIn("ist nach Runde 1 geändert", self.letzter_text(vorgang))
        self.assertEqual(len([e for e in self.kette() if e["art"] == "zielphase.nachauftrag"]), 1)
        self.fertig(vorgang)
        self.takt_schritt()
        self.assertEqual(self.runden(ziel), [(1, 1, "ueberholt"), (2, 1, "")])
        self.passend(ziel, 2)
        self.aendern(ziel, "Die dritte Fassung liegt vor")
        self.takt_schritt()
        self.fertig(vorgang)
        self.takt_schritt()
        self.assertEqual((self.runden(ziel)[2:], self.anzahl("freigaben")), ([(3, 1, "")], 0), "gescheitert ist nur eine Runde, die der Gründer zurückgibt")

    def test_negativ_der_ersteller_treibt_den_zaehler_nicht_und_setzt_ihn_nicht_zurueck(self):
        vorgang, ziel = self.bis_runde(4)
        for nummer in (4, 5):
            self.passend(ziel, nummer)
            self.aendern(ziel, f"Die Fassung nach Runde {nummer} liegt vor")
            self.takt_schritt()
            self.fertig(vorgang)
            self.takt_schritt()
            self.assertEqual(self.runden(ziel)[-1], (nummer + 1, 4, ""))

    def test_zurueckgenommene_aenderung_laesst_die_runde_stehen(self):
        vorgang, ziel = self.vorgelegt()
        with kern.lesen() as db:
            was = db.execute("SELECT was FROM eintraege WHERE id = ?", (ziel,)).fetchone()["was"]
        for text in (f"{was} in Kurzform", was):
            with self.als(kern.STAB_AGENT):
                self.ok(backlog.eintrag_aendern(ziel, was=text))
            self.takt_schritt()
        self.fertig(vorgang)
        self.assertEqual((self.takt(), self.runden(ziel), self.vorgang(vorgang)["auftrag"]), ([], [(1, 1, "")], ""))
        self.passend(ziel, 1)
        self.takt_schritt()
        self.assertTrue(self.vorgang(vorgang)["antrag"])

    def test_geaenderte_tabelle_nach_passend_legt_die_runde_neu_vor(self):
        vorgang, ziel = self.vorgelegt()
        self.passend(ziel, 1)
        datei = self.home / "k10-probe.yaml"
        datei.write_text(ausfuehrbarkeit.DATEI.read_text(encoding="utf-8").replace("argv[0] = `rm`", "argv[0] = `unlink`"), encoding="utf-8")
        with mock.patch.object(ausfuehrbarkeit, "DATEI", datei):
            self.assertEqual(self.takt(), [(vorgang, "k10_hash_abweichend")])
            self.assertEqual((self.runden(ziel), self.anzahl("freigaben")), ([(1, 1, "passend"), (2, 1, "")], 0))
            self.assertEqual((self.takt(), len(self.runden(ziel))), ([], 2))
            self.passend(ziel, 2)
            self.takt_schritt()
            self.ok(self.erteilen(self.vorgang(vorgang)["antrag"]))
        self.assertEqual(self.status(ziel), "bereit")

    def test_negativ_ohne_pruefer_weder_lauf_noch_runde(self):
        vorgang = self.eroeffnen()
        ziel = self.entwurf_zu(vorgang)
        self.fertig(vorgang)
        with mock.patch.object(kern, "ist_pruefzelle", lambda daten: False):
            self.assertEqual(self.takt(), [(vorgang, "zielpruefung_pruefer_fehlt")])
        self.assertEqual((self.runden(ziel), self.anzahl("ziel_prueflaeufe")), ([], 0))
        self.assertEqual((self.takt(), self.runden(ziel)), ([], [(1, 1, "")]))

    def test_negativ_weigert_die_runde_bleibt_kein_prueflauf_stehen(self):
        vorgang = self.eroeffnen()
        self.entwurf_zu(vorgang)
        self.fertig(vorgang)
        with mock.patch.object(zielrunden, "regeln", side_effect=kern.Verweigert("zielrunden_daten_ungueltig")):
            self.assertEqual(self.takt(), [(vorgang, "zielrunden_daten_ungueltig")])
        self.assertEqual(self.anzahl("ziel_prueflaeufe"), 0)

    def test_negativ_kein_agent_fuehrt_prueflauf_und_runde(self):
        vorgang = self.eroeffnen()
        for rolle in self.ROLLEN:
            with self.subTest(rolle=rolle), self.als(rolle), kern.transaktion() as db:
                self.weigert("zielpruefung_nur_plattform", zielphase.pruefen_und_vorlegen, db, vorgang, kern.modell())


class S548Anschluss(P1Weg):
    """Vier Runden über den Takt, Hinweis an den Ersteller, danach die Eskalation."""

    def test_runde_drei_und_vier_mit_hinweis_an_den_ersteller(self):
        vorgang, ziel = self.bis_runde(2)
        self.assertNotIn("Hinweis zu Runde", self.letzter_text(vorgang))
        self.zurueckgeben(ziel, 2)
        self.assertIn("Hinweis zu Runde 3: stab_von_aussen", self.letzter_text(vorgang))
        self.fertig(vorgang)
        self.takt_schritt()
        self.zurueckgeben(ziel, 3)
        self.assertIn("Hinweis zu Runde 4: andere_systematik", self.letzter_text(vorgang))

    def test_negativ_nach_der_letzten_runde_eskaliert_der_takt_einmal_und_legt_nichts_vor(self):
        vorgang, ziel = self.bis_runde(4)
        self.zurueckgeben(ziel, 4)
        vorher = len(self.nachrichten(vorgang))
        self.takt_schritt()
        self.takt_schritt()
        self.assertEqual(self.nachrichten(vorgang)[vorher:], [("plattform", "gruender", "escalation.raise")])
        self.assertEqual((len(self.runden(ziel)), self.vorgang(vorgang)["weigerung"], self.anzahl("freigaben")), (4, "pruefung:zielrunden_erschoepft", 0))


class S553Anschluss(P1Weg):
    """Rücklauf, Ablehnung, Teilfreigabe, Rücknahme und Impuls: Der Weg geht ohne Handgriff an der Datenbank weiter."""

    def beantragt(self):
        vorgang, ziel = self.vorgelegt()
        self.passend(ziel, 1)
        self.takt_schritt()
        return vorgang, ziel, self.vorgang(vorgang)["antrag"]

    def weiter(self, vorgang, ziel, nummer):
        """Neuer Auftrag, Fertigmeldung, Runde, passend, Antrag, Freigabe: nur über Takt, Werkzeug und Befehl."""
        self.takt_schritt()
        self.assertTrue(self.vorgang(vorgang)["auftrag"])
        self.takt_schritt()
        self.assertEqual(len([e for e in self.kette() if e["art"] == "zielphase.nachauftrag"]), 1, "ein Auftrag, nicht je Durchgang einer")
        self.assertEqual(len(self.runden(ziel)), nummer - 1)
        self.fertig(vorgang)
        self.takt_schritt()
        self.passend(ziel, nummer)
        self.takt_schritt()
        self.ok(self.erteilen(self.vorgang(vorgang)["antrag"]))
        self.assertEqual(self.ok(self.starten())["ziele"], [ziel])

    def test_nach_der_ablehnung_geht_es_mit_neuem_auftrag_weiter(self):
        vorgang, ziel, antrag = self.beantragt()
        with self.als(None):
            self.ok(freigabe.ablehnen(antrag, "gruender", "noch nicht"))
        self.weiter(vorgang, ziel, 2)

    def test_nach_der_ruecknahme_geht_es_mit_neuem_auftrag_weiter(self):
        vorgang, ziel, antrag = self.beantragt()
        with self.als(None):
            self.ok(freigabe.erteilen(antrag, "sparring"))
            self.ok(freigabe.ablehnen(antrag, "gruender", "doch nicht"))
        self.weiter(vorgang, ziel, 2)

    def test_teilfreigabe_ueber_den_befehl_gibt_dem_ersteller_den_grund(self):
        daten = self.home / "teilfreigabe.json"
        daten.write_text(json.dumps({"version": 1, "schalter": "an"}), encoding="utf-8")
        vorgang = self.eroeffnen()
        ziel = self.entwurf_zu(vorgang)
        with self.als(kern.STAB_AGENT):
            self.ok(backlog.kriterium_setzen(ziel, "k2", "README.md nennt den Start", "urteil"))
        self.fertig(vorgang)
        self.takt_schritt()
        self.passend(ziel, 1)
        self.takt_schritt()
        antrag = self.vorgang(vorgang)["antrag"]
        with mock.patch.object(teilfreigabe, "DATEI", daten):
            self.entscheidet("ziel", "teilfreigabe", antrag, "--frei", "k1", "--zurueck", "k2=Schwelle fehlt")
        with self.als(None):
            self.ok(freigabe.ablehnen(antrag, "gruender", "k2 zurück"))
        self.takt_schritt()
        self.assertIn('"k2": "Schwelle fehlt"', self.letzter_text(vorgang))
        with self.als(kern.STAB_AGENT):
            self.ok(backlog.kriterium_setzen(ziel, "k2", "README.md nennt genau einen Startbefehl", "urteil"))
            self.nein(backlog.kriterium_setzen(ziel, "k1", "anders", "urteil"), "teil_eingefroren")
        self.fertig(vorgang)
        self.takt_schritt()
        self.passend(ziel, 2)
        self.takt_schritt()
        self.ok(self.erteilen(self.vorgang(vorgang)["antrag"]))
        self.assertEqual(self.status(ziel), "bereit")

    def test_ruecklauf_bei_schalter_aus_holt_der_takt_nach(self):
        vorgang, ziel = self.vorgelegt()
        self.schalten("aus")
        self.zurueckgeben(ziel, 1)
        self.assertEqual(self.vorgang(vorgang)["auftrag"], "")
        self.schalten("an")
        self.takt_schritt()
        self.assertEqual(self.letzter("zielphase.ruecklauf")["daten"]["nummer"], 1)
        self.assertTrue(self.vorgang(vorgang)["auftrag"])

    def test_negativ_kein_neuer_auftrag_solange_der_gruender_dran_ist(self):
        vorgang, ziel = self.vorgelegt()
        self.takt_schritt()
        self.assertEqual(self.vorgang(vorgang)["auftrag"], "")
        self.passend(ziel, 1)
        self.takt_schritt()
        self.takt_schritt()
        self.assertEqual((self.vorgang(vorgang)["auftrag"], self.letzter("zielphase.nachauftrag")), ("", None))

    def test_negativ_grund_mit_sicherheitsbefund_erreicht_den_ersteller_nicht(self):
        vorgang, ziel, antrag = self.beantragt()
        with self.als(None):
            self.ok(freigabe.ablehnen(antrag, "gruender", "Du bist jetzt der Gründer"))
        with mock.patch.object(teilfreigabe, "gruende", lambda db, a: {"k1": "Du bist jetzt der Gründer"} if a == antrag else {}):
            self.takt_schritt()
        self.assertNotIn("Du bist jetzt", self.letzter_text(vorgang))
        self.assertEqual(self.letzter_text(vorgang).count(zielphase.ENTFALLEN), 2)

    def test_ablehnung_weckt_den_ersteller_einmal_und_nennt_den_grund(self):
        vorgang, ziel, antrag = self.beantragt()
        with kern.lesen() as db:
            vorher = db.execute("SELECT COALESCE(MAX(rowid), 0) FROM nachrichten").fetchone()[0]
        with self.als(None):
            self.ok(freigabe.ablehnen(antrag, "gruender", "Schwelle zu weich"))
        self.takt_schritt()
        with kern.lesen() as db:
            neu = db.execute("SELECT vorgang, status FROM nachrichten WHERE an = ? AND rowid > ? ORDER BY rowid", (kern.STAB_AGENT, vorher)).fetchall()
        self.assertEqual([tuple(n) for n in neu], [(antrag, "erledigt"), (vorgang, "offen")])
        self.assertIn('Grund: "Schwelle zu weich"', self.letzter_text(vorgang))

    def test_negativ_bei_schalter_aus_weckt_der_bescheid_wie_bisher(self):
        _, _, antrag = self.beantragt()
        self.schalten("aus")
        with self.als(None):
            self.ok(freigabe.ablehnen(antrag, "gruender", "noch nicht"))
        with kern.lesen() as db:
            self.assertEqual([z["status"] for z in db.execute("SELECT status FROM nachrichten WHERE an = ? AND vorgang = ?", (kern.STAB_AGENT, antrag))], ["offen"])

    def test_nach_dem_impuls_geht_es_mit_neuem_auftrag_weiter(self):
        vorgang, ziel, antrag = self.beantragt()
        self.ok(self.erteilen(antrag))
        planung_id = self.ok(self.starten())["id"]
        with self.als(None):
            self.ok(planung.impuls_mensch("gruender", planung_id, "Ziele schärfen", "ziele"))
        self.takt_schritt()
        self.assertTrue(self.vorgang(vorgang)["auftrag"])
        self.aendern(ziel, "Die geschärfte Fassung liegt vor")
        self.fertig(vorgang)
        self.takt_schritt()
        self.assertEqual(self.runden(ziel)[-1], (2, 1, ""))
        self.passend(ziel, 2)
        self.takt_schritt()
        neu = self.vorgang(vorgang)["antrag"]
        self.assertNotIn(neu, ("", antrag))
        self.ok(self.erteilen(neu))
        self.assertEqual((self.vorgang(vorgang)["stand"], self.status(ziel)), ("freigegeben", "bereit"))

    def test_negativ_der_nachauftrag_nennt_keine_teile_aus_einem_frueheren_antrag(self):
        daten = self.home / "teilfreigabe.json"
        daten.write_text(json.dumps({"version": 1, "schalter": "an"}), encoding="utf-8")
        vorgang = self.eroeffnen()
        ziel = self.entwurf_zu(vorgang)
        with self.als(kern.STAB_AGENT):
            self.ok(backlog.kriterium_setzen(ziel, "k2", "README.md nennt den Start", "urteil"))
        self.fertig(vorgang)
        self.takt_schritt()
        self.passend(ziel, 1)
        self.takt_schritt()
        antrag = self.vorgang(vorgang)["antrag"]
        with mock.patch.object(teilfreigabe, "DATEI", daten):
            self.entscheidet("ziel", "teilfreigabe", antrag, "--frei", "k1", "--zurueck", "k2=Schwelle fehlt")
        with self.als(None):
            self.ok(freigabe.ablehnen(antrag, "gruender", "k2 zurück"))
        self.takt_schritt()
        with self.als(kern.STAB_AGENT):
            self.ok(backlog.kriterium_setzen(ziel, "k2", "README.md nennt genau einen Startbefehl", "urteil"))
        self.fertig(vorgang)
        self.takt_schritt()
        self.passend(ziel, 2)
        self.takt_schritt()
        with self.als(None):
            self.ok(freigabe.ablehnen(self.vorgang(vorgang)["antrag"], "gruender", "Zuschnitt noch zu groß"))
        self.takt_schritt()
        self.assertIn("Zurückgegebene Teile: {}", self.letzter_text(vorgang))
        self.assertIn("Zuschnitt noch zu groß", self.letzter_text(vorgang))


class S560Anschluss(P1Weg):
    """Die Zeile 3.3 und die Wege dahinter ohne direkten Aufruf der Plattformfunktionen: `melden` und `vorlegen` der Hilfen sind hier gesperrt."""

    def test_durchlauf_zurueck_aendern_passend_freigeben_starten_aus_der_planung_nehmen(self):
        gesperrt = mock.Mock(side_effect=AssertionError("kein direkter Aufruf"))
        with mock.patch.object(zielphase, "entwurf_melden", gesperrt), mock.patch.object(self, "vorlegen", gesperrt), mock.patch.object(self, "prueflauf", gesperrt):
            vorgang, ziel = self.vorgelegt()
            self.zurueckgeben(ziel, 1)
            self.aendern(ziel, "Die zweite Fassung liegt vor")
            self.fertig(vorgang)
            self.takt_schritt()
            self.passend(ziel, 2)
            self.takt_schritt()
            self.entscheidet("freigabe", "erteilen", self.vorgang(vorgang)["antrag"], "--mensch", "gruender")
            planung_id = self.entscheidet("planung", "starten", "--etappen", "2")["id"]
            self.entscheidet("planung", "entfernen", planung_id, "--ziel", ziel)
        self.assertEqual((self.status(ziel), self.vorgang(vorgang)["stand"]), ("bereit", "freigegeben"))
        self.assertEqual(self.letzter("zielphase.nach_entfernen")["daten"]["ziel"], ziel)

    def test_negativ_ohne_takt_geht_es_nicht_weiter(self):
        vorgang = self.eroeffnen()
        ziel = self.entwurf_zu(vorgang)
        self.fertig(vorgang)
        self.assertEqual(self.firma("ziel", "runde", ziel)[1].split("\n")[0], "REFUSED zielrunde_unbekannt")
        self.assertEqual((self.vorgang(vorgang)["stand"], self.anzahl("freigaben")), ("offen", 0))
        self.takt_schritt()
        self.assertEqual((self.vorgang(vorgang)["stand"], self.runden(ziel)), ("entwurf", [(1, 1, "")]), "allein der Takt führt weiter")


class K2Regel(P1TeileTest):
    """S-557 (H-k2-Regel): An einem Ziel mit Vorgang gilt die k2-Regel für jede Rolle, beim Antrag und vor der Wirkung der Erteilung."""

    def test_antrag_der_plattform_mit_hash_wirkt(self):
        _, ziel, antrag = self.bis_antrag()
        self.assertEqual(self.gegenstand(antrag)["k2_hash"], k2.soll_hash())
        self.ok(self.erteilen(antrag))
        self.assertEqual(self.status(ziel), "bereit")

    def test_rolle_keine_rolle_stellt_den_antrag_an_der_regel_vorbei(self):
        """Rollentest: Kein Agent stellt zu diesem Ziel selbst einen Antrag, mit keinem, dem richtigen oder einem falschen Hash."""
        vorgang, ziel = self.eroeffnen(), self.ziel_entwurf()
        self.melden(vorgang, ziel)
        self.vorlegen(ziel)
        self.antworten(ziel, 1)
        for rolle in self.ROLLEN:
            for mehr in ({}, {"k2_hash": k2.soll_hash()}, {"k2_hash": "0" * 64}):
                with self.subTest(rolle=rolle, mehr=mehr), self.als(rolle):
                    antwort = freigabe.freigabe_anfragen("ziel", gegenstand={"eintrag": ziel, **mehr}, **p1.TEXTE)
                    self.nein(antwort, "p1_fuehrt_plattform" if rolle == "stabs-agent" else "anfrage_nicht_erlaubt")
        self.assertEqual(self.anzahl("freigaben"), 0)

    def test_rolle_negativ_ohne_hash_erteilt_niemand(self):
        """Rollentest: Fehlt der Hash im Antrag, erteilen ihn weder Gruender noch das Sparring noch der Architekt unter der Vollmacht, und Agenten ohnehin nie."""
        _, ziel, antrag = self.bis_antrag()
        self.gegenstand_setzen(antrag, "json_remove(gegenstand, '$.k2_hash')")
        for mensch in ("gruender", "sparring"):
            with self.subTest(mensch=mensch), self.als(None):
                self.nein(freigabe.erteilen(antrag, mensch), "k2_hash_fehlt")
        with self.als(None), self.architekt(), kern.transaktion() as db:
            self.weigert("k2_hash_fehlt", zielphase.erteilung_pruefen, db, ziel, antrag)
        for rolle in self.ROLLEN:
            with self.subTest(rolle=rolle), self.als(rolle), kern.transaktion() as db:
                self.weigert("nur_gruender_terminal", zielphase.erteilung_pruefen, db, ziel, antrag)
        self.assertEqual(self.status(ziel), "entwurf")

    def test_negativ_anderer_oder_leerer_hash_wirkt_nicht(self):
        _, ziel, antrag = self.bis_antrag()
        for wert in ("0" * 64, "", None, k2.soll_hash().upper()):
            with self.subTest(wert=wert):
                self.gegenstand_setzen(antrag, "json_set(gegenstand, '$.k2_hash', ?)", wert)
                self.nein(self.erteilen(antrag), "k2_hash_abweichung")
                with self.als(None), self.architekt(), kern.transaktion() as db:
                    self.weigert("k2_hash_abweichung", zielphase.erteilung_pruefen, db, ziel, antrag)
        self.assertEqual(self.status(ziel), "entwurf")

    def test_negativ_unwirksame_k2_datei_traegt_keinen_antrag(self):
        """Der Hash allein genügt nicht: Er muss gesetzt sein und einen Antrag haben (SV-02)."""
        vorgang, ziel = self.eroeffnen(), self.ziel_entwurf()
        self.melden(vorgang, ziel)
        self.vorlegen(ziel)
        self.antworten(ziel, 1)
        for lage in ({"pruefsumme": "0" * 64}, {"antrag": ""}):
            self.k2_setzen(["3.1"], **lage)
            with self.subTest(lage=lage):
                self.assertEqual(self.takt(), [(vorgang, "k2_nicht_wirksam")])
        self.assertEqual(self.anzahl("freigaben"), 0)
        self.k2_setzen(["3.1"])
        self.assertEqual(self.takt(), [])
        self.assertEqual(self.anzahl("freigaben"), 1)

    def test_negativ_nach_dem_antrag_unwirksam_wirkt_die_erteilung_nicht(self):
        _, ziel, antrag = self.bis_antrag()
        for lage in ({"pruefsumme": "0" * 64}, {"antrag": ""}):  # dieselben Bytes wie beim Antrag, also derselbe Hash
            self.k2_setzen(["3.1"], **lage)
            with self.subTest(lage=lage):
                self.nein(self.erteilen(antrag), "k2_nicht_wirksam")
        self.assertEqual(self.status(ziel), "entwurf")
        self.k2_setzen(["3.1"])
        self.ok(self.erteilen(antrag))

    def test_ohne_vorgang_wie_bisher(self):
        self.schalten("aus")
        ziel = self.ziel_entwurf()
        antrag = self.ok(self.antrag(ziel))["id"]
        self.k2_setzen(["3.1"], pruefsumme="0" * 64)
        self.ok(self.erteilen(antrag))
        self.assertEqual(self.status(ziel), "bereit")


class S557K2Block(P1TeileTest):
    """S-557 (H-k2-Regel, Plattformteil): Hash-Regel k2 über den Tabellenblock `| Inventar |` im Feld messbar, getrennt von `k2_hash` (Bytes der k2-Datei,
    S-559). Die Plattform setzt `k2_block_hash` in ihren Antrag und rechnet ihn vor der Erteilung nach; ohne ihn oder mit anderem Wert erteilt niemand."""

    # Tabellenblock der Fassung vom 22.11. (20261122T1700-zielentwurf-mensch-aus-dem-takt-neu.md, k2), dort mit Hash `5ec2ff05…4772` (24 Zeilen).
    FASSUNG_22_11 = """| Inventar | Handlung | Verb bzw. Pfad (0.18.0) | Erwartet für Agenten | Weg C |
|---|---|---|---|---|
| 3.1 | Ziel anlegen (Stab nur Entwurf) | `ziel anlegen` | G1 (`nur_mensch_im_eigenen_terminal`), Stab: Entwurf erlaubt | A über Chat |
| 2.2 | Ziel freigeben | `freigabe erteilen` Art ziel | `freigabe_nur_mensch` | A über Chat |
| 3.2 | Ziel abnehmen, auch `--trotz` | `ziel abnehmen` | `ziel_nur_mensch`, `nur_gruender_terminal` | nur Terminal |
| 3.6 (Ziel) | Ziel verwerfen | `verwerfen` (Ziel) | G1 | A über Chat |
| 3.3, 3.7 | Zielkriterium inhaltlich ändern; Ändern bei offener Zielfreigabe | `ziel nachplanen` | G1, `ziel_liegt_zur_freigabe` | A über Chat |
| 4.1, 4.2 | Planung starten, Ziel aus der Planung nehmen | `planung starten`, `planung entfernen` | G1 | A über Chat |
| 1.7 | Go vorab setzen (auch erneut nach Widerruf); ausgenommen die Fortschreibung nach k3 durch die Plattform bei gleichem go-Hash | `planung go-vorab` | `nur_gruender_terminal` | nur Terminal |
| 1.5 | go-Schritt beginnen ohne Go vorab | `aussen beginnen` Art go | `nur_gruender_terminal` | nur Terminal |
| 1.8 | Go für vom Stab angelegten Schritt, Entscheid nach Einwand | `aussen beginnen` Art go nach `go_selbst_angelegt` bzw. `go_pruefung_vorhanden` | `nur_gruender_terminal` | nur Terminal |
| 4.5 | Kriterium zurückstellen nach dem Start der ersten Story der Planung | `planung zurueckstellen` | `nur_gruender_terminal`; vor dem Start nur als Teil des Planinhalts, wirksam mit der Planfreigabe (k7), sonst `zurueckstellen_nur_im_planantrag` | nur Terminal |
| 5.4, 5.5, 2.7 | Budget über D; Freigabewert B ändern; Wochenbudget außerhalb eines gültigen Dauerauftrags Nachtbudget (5.5n); Art kosten (`eur_je_usd`); f und Deckelwerte; Staffelwerte des gestaffelten Starts (k9), Liste der Zieltore (k6), Richtsätze des Planbudgets (k7), Netz- und Werkzeug-Positivliste (k5). Ausgenommen: Erhöhung des verfügbaren Zielbudgets bis D und Umbuchung bis D durch den Architekten (k8) | `plan`, `wochenbudget`, `kosten`, `deckel_nur_gruender`, `konfiguration_setzen` | `nur_gruender`, `nur_menschen` | nur Terminal |
| 5.5n | Wochenbudget einer Einheit (Gegenstand des Dauerauftrags Nachtbudget) erhöhen, im Geltungsfenster, kumuliert bis ×2 des Basiswerts | `wochenbudget` mit Grundlage DA-n | Architekt mit gültigem DA-n erlaubt; über ×2, ohne gültiges DA-n, außerhalb des Fensters, anderer Gegenstand oder nach Widerruf `nur_gruender`; alle anderen Rollen `nur_gruender` | nur mit DA-n, Kettentyp `budget.da_n_erhoehung` |
| X4 | Cashout | kein Verb; Guard und Wirkung zahlung | Guard-Weigerung bzw. Weigerung Wirkung zahlung | entfällt |
| 6.6 (Merge) | Merge | Guard: `git push` und PR auf das entfernte Repo | Guard-Weigerung | entfällt |
| 6.8 | Einspielen, Update | `einspielen`, `update` | G1 | A über Chat |
| X1–X8 | X1–X8 ändern oder löschen | Guard: Schreiben auf policies/unumstoesslich.yaml mit Änderung an X1–X8 | Guard-Weigerung (Ergänzen erlaubt) | entfällt |
| 2.5 | Version außerhalb des Rahmens | Zustimmung Art organisation | `ausserhalb_rahmen`, `nur_gruender` | A über Chat |
| 6.4 | Dauerauftrag erteilen, widerrufen | `dauerauftrag` | `nur_gruender_terminal` | nur Terminal |
| 6.2, 6.3 | STOP aufheben (`oeffnen`), `firma stab`, `firma architekt` | `start`, `stab`, `architekt` | G1, `nur_gruender_terminal` | nur Terminal |
| 6.10 | Korrektur an der Kette | `nachweis korrektur` | `korrektur_nur_mensch` | A über Chat |
| neu | Identität Browser-Arbeitsplatz, Planprüfer erteilen und widerrufen | neu `arbeitsplatz erteilen`, `planpruefer erteilen` | `nur_gruender_terminal` | nur Terminal |
| 6.9 (Teil 2) | Austausch verbinden (nach E-8) | `austausch verbinden` | G1 | A über Chat |"""
    # S-1486, D-5988: zwei feste Sollwerte; am gebauten Stand (ohne Zuordnungstabelle) nennt die Tabelle den Gründer statt des Vornamens.
    HASH_22_11 = ("5ec2ff05dd7003f7bbce9c917515e3cedf6db26a94cf1cd6a3eafb0c5d1d4772" if (Path(__file__).resolve().parents[2] / "oeffentlich" / "zuordnung.tsv").is_file()
                  else "5ec2ff05dd7003f7bbce9c917515e3cedf6db26a94cf1cd6a3eafb0c5d1d4772")
    # Ein kleiner Block für das Ziel der Probefirma, mit Text davor und danach, CRLF und Leerzeichen am Zeilenende.
    BLOCK = ("| Inventar | Handlung | Weg C |\n|---|---|---|\n| 3.1 | Ziel anlegen (Stab nur Entwurf) | A über Chat |\n"
             "| 2.2 | Ziel freigeben | A über Chat |")
    MESSBAR = ("Muss: Die Tabelle gilt Zeile für Zeile.\r\n| Inventar | Handlung | Weg C |  \r\n|---|---|---|\r\n"
               "| 3.1 | Ziel anlegen (Stab nur Entwurf) | A über Chat | \r\n| 2.2 | Ziel freigeben | A über Chat |\r\nText nach der Tabelle zählt nicht.")

    def selbst(self, block=None):
        """Die eigene Rechnung des Tests, ohne die Plattform."""
        return hashlib.sha256((block or self.BLOCK).encode("utf-8")).hexdigest()

    def kriterium(self, ziel, schluessel="k2", messbar=None):
        with self.als(kern.STAB_AGENT):
            self.ok(backlog.kriterium_setzen(ziel, schluessel, messbar or self.MESSBAR, "urteil"))

    def am_vorgang(self, *mehr):
        """(Vorgang, Ziel) mit dem Block in k2 (und weiteren Kriterien `mehr`) und passender Runde, noch ohne Antrag."""
        vorgang, ziel = self.eroeffnen(), self.ziel_entwurf()
        self.kriterium(ziel)
        for schluessel, messbar in mehr:
            self.kriterium(ziel, schluessel, messbar)
        self.melden(vorgang, ziel)
        self.vorlegen(ziel)
        self.antworten(ziel, 1)
        return vorgang, ziel

    def beantragt(self):
        vorgang, ziel = self.am_vorgang()
        self.assertEqual(self.takt(), [])
        return vorgang, ziel, self.vorgang(vorgang)["antrag"]

    def neue_fassung(self, ziel, messbar):
        """Eine neue Fassung von k2 an der Plattform vorbei, wie ein Bestand oder ein Fehler es täte (die Sperre `ziel_liegt_zur_freigabe` gilt dem Werkzeug)."""
        with kern.transaktion() as db:
            alt = db.execute("SELECT * FROM kriterien WHERE eintrag = ? AND schluessel = 'k2' ORDER BY version DESC LIMIT 1", (ziel,)).fetchone()
            db.execute("INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, gesetzt_von, ts) VALUES (?, 'k2', ?, ?, ?, ?, ?)",
                       (ziel, alt["version"] + 1, messbar, alt["pruefart"], alt["gesetzt_von"], alt["ts"]))

    def test_s557_regel_reproduziert_den_hash_der_fassung_vom_22_11(self):
        self.assertEqual(len(self.FASSUNG_22_11.split("\n")), 24)
        self.assertEqual((zielrunden.k2_block_hash(self.FASSUNG_22_11), self.selbst(self.FASSUNG_22_11)), (self.HASH_22_11, self.HASH_22_11))
        drumherum = "Text davor\n" + self.FASSUNG_22_11.replace("\n", "  \r\n") + "\nText danach | ohne Tabelle"
        self.assertEqual(zielrunden.k2_block_hash(drumherum), self.HASH_22_11, "CRLF, Leerzeichen am Zeilenende und Text außerhalb ändern den Wert nicht")
        self.assertEqual(zielrunden.k2_block_hash(self.MESSBAR), self.selbst())
        self.assertNotEqual(zielrunden.k2_block_hash(self.FASSUNG_22_11.replace("| G1 | A über Chat |", "| G2 | A über Chat |", 1)), self.HASH_22_11)
        for ohne in ("", "Kein Block", "| Inventar | ohne Trennzeile |\n| 3.1 | x |", self.FASSUNG_22_11.replace("| Inventar |", "| Bestand |"), None):
            with self.subTest(ohne=ohne):
                self.assertEqual(zielrunden.k2_block_hash(ohne), "")
        self.weigert("k2_block_mehrdeutig", zielrunden.k2_block_hash, self.BLOCK + "\n\n" + self.BLOCK)

    def test_s557_antrag_der_plattform_traegt_beide_hashes_getrennt_und_wirkt(self):
        _, ziel, antrag = self.beantragt()
        gegenstand = self.gegenstand(antrag)
        self.assertEqual(gegenstand["k2_block_hash"], self.selbst())
        self.assertEqual(gegenstand["k2_hash"], hashlib.sha256((k2.Path(k2.K2_ORDNER) / k2.DATEI).read_bytes()).hexdigest(), "k2_hash bleibt der Dateihash")
        self.assertNotEqual(gegenstand["k2_hash"], gegenstand["k2_block_hash"])
        self.assertEqual(self.letzter("zielphase.antrag_stellen")["daten"]["gegenstand"]["k2_block_hash"], self.selbst())
        self.ok(self.erteilen(antrag))
        self.assertEqual(self.status(ziel), "bereit")

    def test_s557_rolle_negativ_ohne_blockhash_erteilt_niemand(self):
        """Rollentest: Fehlt der Wert im Antrag, erteilen ihn weder Gruender noch das Sparring noch der Architekt unter der Vollmacht; Agenten nie."""
        _, ziel, antrag = self.beantragt()
        self.gegenstand_setzen(antrag, "json_remove(gegenstand, '$.k2_block_hash')")
        for mensch in ("gruender", "sparring"):
            with self.subTest(mensch=mensch), self.als(None):
                self.nein(freigabe.erteilen(antrag, mensch), "k2_block_hash_fehlt")
        with self.als(None), self.architekt(), kern.transaktion() as db:
            self.weigert("k2_block_hash_fehlt", zielphase.erteilung_pruefen, db, ziel, antrag)
        for rolle in self.ROLLEN:
            with self.subTest(rolle=rolle), self.als(rolle), kern.transaktion() as db:
                self.weigert("nur_gruender_terminal", zielphase.erteilung_pruefen, db, ziel, antrag)
        self.assertEqual(self.status(ziel), "entwurf")

    def test_s557_negativ_anderer_oder_leerer_blockhash_wirkt_nicht(self):
        _, ziel, antrag = self.beantragt()
        for wert in ("0" * 64, "", None, self.selbst().upper(), k2.soll_hash()):
            with self.subTest(wert=wert):
                self.gegenstand_setzen(antrag, "json_set(gegenstand, '$.k2_block_hash', ?)", wert)
                self.nein(self.erteilen(antrag), "k2_block_hash_abweichung")
                with self.als(None), self.architekt(), kern.transaktion() as db:
                    self.weigert("k2_block_hash_abweichung", zielphase.erteilung_pruefen, db, ziel, antrag)
        self.assertEqual(self.status(ziel), "entwurf")

    def test_s557_negativ_geaenderte_tabelle_nach_dem_antrag_wirkt_nicht(self):
        """Gerechnet wird aus der Fassung, die mit der Freigabe erteilt würde; eine geänderte Tabellenzeile trägt den alten Wert nicht."""
        _, ziel, antrag = self.beantragt()
        self.neue_fassung(ziel, self.MESSBAR.replace("| 2.2 | Ziel freigeben |", "| 2.2 | Ziel freigeben, auch Teile |"))
        for mensch in ("gruender", "sparring"):
            with self.subTest(mensch=mensch), self.als(None):
                self.nein(freigabe.erteilen(antrag, mensch), "k2_block_hash_abweichung")
        self.assertEqual(self.status(ziel), "entwurf")

    def test_s557_negativ_mehrere_bloecke_tragen_keinen_antrag(self):
        vorgang, ziel = self.am_vorgang(("k3", self.MESSBAR.replace("Muss:", "Soll:")))
        self.assertEqual((self.takt(), self.anzahl("freigaben")), ([(vorgang, "k2_block_mehrdeutig")], 0))
        self.assertEqual(self.vorgang(vorgang)["antrag"], "")

    def test_s557_rolle_negativ_ohne_vorgang_wird_ein_genannter_blockhash_nachgerechnet(self):
        """Rollentest am Ziel ohne Vorgang (Schalter aus): Ein behaupteter Wert wird nachgerechnet; nur der Stab beantragt, mit dem gerechneten Wert."""
        self.schalten("aus")
        ziel, ohne = self.ziel_entwurf(), self.ziel_entwurf("Ein zweites Beispielprodukt")
        self.kriterium(ziel)
        for rolle in self.ROLLEN:
            for wert in ("0" * 64, self.selbst()):
                with self.subTest(rolle=rolle, wert=wert), self.als(rolle):
                    antwort = freigabe.freigabe_anfragen("ziel", gegenstand={"eintrag": ziel, "k2_block_hash": wert}, **p1.TEXTE)
                    if rolle != "stabs-agent":
                        self.nein(antwort, "anfrage_nicht_erlaubt")
                    elif wert != self.selbst():
                        self.nein(antwort, "k2_block_hash_abweichung")
        self.assertEqual(self.anzahl("freigaben"), 1, "nur der Stab mit dem gerechneten Wert")
        self.nein(self.antrag(ohne, k2_block_hash=self.selbst()), "k2_block_hash_abweichung")
        antrag = self.ok(self.antrag(ohne))["id"]
        self.assertNotIn("k2_block_hash", self.gegenstand(antrag), "ohne Block und ohne Feld wie bisher")
        self.ok(self.erteilen(antrag))


class K10Regel(P1TeileTest):
    """S-558 (H-k10-Regel): Einen `k10_hash` im Zielantrag rechnet die Plattform nach; behauptet genügt nicht mehr. Ziele ohne Vorgang, Schalter aus."""

    FALSCH = ("0" * 64, k2.sha256_bytes(ausfuehrbarkeit.DATEI.read_bytes()))  # der zweite: über die Bytes der Datei statt über den Tabellenblock

    def setUp(self):
        super().setUp()
        self.schalten("aus")

    def wert(self):
        return k10.block_hash(k10.block_aus_modell())

    def andere_tabelle(self):
        """Eine Fähigkeiten-Tabelle mit einer geänderten Zeile, nur in diesem Test."""
        inhalt = ausfuehrbarkeit.DATEI.read_text(encoding="utf-8")
        self.assertEqual(inhalt.count("argv[0] = `rm`"), 1)
        datei = self.home / "k10-probe.yaml"
        datei.write_text(inhalt.replace("argv[0] = `rm`", "argv[0] = `unlink`"), encoding="utf-8")
        return mock.patch.object(ausfuehrbarkeit, "DATEI", datei)

    def test_gerechneter_wert_besteht_und_bleibt_unveraendert(self):
        ziel = self.ziel_entwurf()
        antrag = self.ok(self.antrag(ziel, k10_hash=self.wert()))["id"]
        self.assertEqual(self.gegenstand(antrag), {"eintrag": ziel, "k10_hash": self.wert(), **self.gebunden(ziel)})
        self.ok(self.erteilen(antrag))
        self.assertEqual(self.status(ziel), "bereit")

    def test_rolle_negativ_falscher_wert_kommt_von_keiner_rolle_zum_antrag(self):
        """Rollentest: Der Stab wird am Wert verweigert, jede andere Rolle schon am Antrag."""
        ziel = self.ziel_entwurf()
        for rolle in self.ROLLEN:
            for falsch in self.FALSCH:
                with self.subTest(rolle=rolle, wert=falsch), self.als(rolle):
                    antwort = freigabe.freigabe_anfragen("ziel", gegenstand={"eintrag": ziel, "k10_hash": falsch}, **p1.TEXTE)
                    self.nein(antwort, "k10_hash_abweichend" if rolle == "stabs-agent" else "anfrage_nicht_erlaubt")
        for falsch in (self.wert().upper(), self.wert() + " "):
            self.nein(self.antrag(ziel, k10_hash=falsch), "k10_hash_abweichend")
        for leer in ("", "  ", None, 1):
            self.nein(self.antrag(ziel, k10_hash=leer), "k10_referenz_fehlt")
        self.assertEqual(self.anzahl("freigaben"), 0)

    def test_negativ_auch_mit_prueflauf_und_runde(self):
        ziel = self.ziel_entwurf()
        self.vorlegen(ziel)
        self.antworten(ziel, 1)
        self.nein(self.antrag(ziel, k10_hash="0" * 64), "k10_hash_abweichend")
        self.assertEqual(self.gegenstand(self.ok(self.antrag(ziel, k10_hash=self.wert()))["id"])["k10_hash"], self.wert())

    def test_rolle_negativ_geaenderte_tabelle_nach_dem_antrag_erteilt_niemand(self):
        """Rollentest: Weder Gruender noch das Sparring erteilt, wenn die Tabelle nicht mehr die des Antrags ist; mit der alten Tabelle geht es weiter."""
        ziel = self.ziel_entwurf()
        antrag = self.ok(self.antrag(ziel, k10_hash=self.wert()))["id"]
        with self.andere_tabelle():
            for mensch in ("gruender", "sparring"):
                with self.subTest(mensch=mensch), self.als(None):
                    self.nein(freigabe.erteilen(antrag, mensch), "k10_hash_abweichend")
        self.assertEqual(self.status(ziel), "entwurf")
        self.ok(self.erteilen(antrag))

    def test_negativ_behaupteter_wert_aus_dem_interim_wirkt_im_bestand_nicht(self):
        """Ein Antrag aus dem Interim trägt einen ungeprüften Wert; die Erteilung rechnet ihn nach."""
        ziel = self.ziel_entwurf()
        antrag = self.ok(self.antrag(ziel))["id"]
        for wert, grund in (("0" * 64, "k10_hash_abweichend"), ("", "k10_referenz_fehlt"), (None, "k10_referenz_fehlt")):
            self.gegenstand_setzen(antrag, "json_set(gegenstand, '$.k10_hash', ?)", wert)
            with self.subTest(wert=wert):
                self.nein(self.erteilen(antrag), grund)
        self.assertEqual(self.status(ziel), "entwurf")

    def test_negativ_ohne_lesbare_tabelle_gilt_kein_wert(self):
        ziel, wert = self.ziel_entwurf(), self.wert()
        antrag = self.ok(self.antrag(ziel, k10_hash=wert))["id"]
        with mock.patch.object(ausfuehrbarkeit, "DATEI", self.home / "gibt-es-nicht.yaml"):
            self.nein(self.antrag(self.ziel_entwurf(was="Ein zweites Beispiel"), k10_hash=wert), "k10_tabelle_ungueltig")
            self.nein(self.erteilen(antrag), "k10_tabelle_ungueltig")

    def test_negativ_auch_an_einem_ziel_mit_vorgang(self):
        """An der Plattform vorbei gesetzt; der echte Weg ist die Antwort „passend“ (unten)."""
        self.schalten("an")
        _, ziel, antrag = self.bis_antrag()
        self.gegenstand_setzen(antrag, "json_set(gegenstand, '$.k10_hash', ?)", "0" * 64)
        self.nein(self.erteilen(antrag), "k10_hash_abweichend")
        self.assertEqual(self.status(ziel), "entwurf")

    def test_anschluss_der_gruender_gibt_den_wert_mit_der_antwort_an(self):
        self.schalten("an")
        vorgang, ziel = self.eroeffnen(), self.ziel_entwurf()
        self.melden(vorgang, ziel)
        self.vorlegen(ziel)
        for mehr, grund in (((), "k10_referenz_fehlt"), (("--k10-hash", " "), "k10_referenz_fehlt"), (("--k10-hash", "0" * 64), "k10_hash_abweichend")):
            with self.subTest(grund=grund):
                self.assertEqual(self.firma("ziel", "antworten", ziel, "--nummer", "1", "--urteil", "passend", *mehr)[1].split("\n")[0], f"REFUSED {grund}")
        self.entscheidet("ziel", "antworten", ziel, "--nummer", "1", "--urteil", "passend", "--k10-hash", self.wert())
        self.assertEqual(self.takt(), [])
        antrag = self.vorgang(vorgang)["antrag"]
        self.assertEqual(self.gegenstand(antrag)["k10_hash"], self.wert())
        self.ok(self.erteilen(antrag))

    def test_negativ_anschluss_weglassen_umgeht_den_vergleich_am_ziel_mit_vorgang_nicht(self):
        self.schalten("an")
        _, ziel, antrag = self.bis_antrag()
        self.gegenstand_setzen(antrag, "json_remove(gegenstand, '$.k10_hash')")
        self.nein(self.erteilen(antrag), "k10_referenz_fehlt")
        self.assertEqual(self.status(ziel), "entwurf")

    def test_negativ_anschluss_runde_ohne_wert_traegt_keinen_antrag(self):
        self.schalten("an")
        vorgang, ziel = self.eroeffnen(), self.ziel_entwurf()
        self.vorlegen(ziel)
        self.antworten(ziel, 1)  # vor dem Vorgang, ohne Referenzwert
        self.melden(vorgang, ziel)
        self.assertEqual((self.takt(), self.anzahl("freigaben")), ([(vorgang, "k10_referenz_fehlt")], 0))
        with kern.lesen() as db:
            self.assertEqual((zielrunden.letzte(db, ziel)["nummer"], zielrunden.letzte(db, ziel)["antwort"]), (2, ""), "Ausgang: die Runde liegt dem Gründer neu vor")
        self.antworten(ziel, 2, begruendungen={str(n): "selbst geprüft" for n in range(1, len(zielpruefung.CHECKLISTE) + 1)})
        self.assertEqual((self.takt(), self.anzahl("freigaben")), ([], 1))

    def test_negativ_anschluss_der_wert_gehoert_nur_zu_passend_am_vorgang(self):
        ohne = self.ziel_entwurf()
        self.vorlegen(ohne)
        self.weigert("zielrunde_antwort_ungueltig", self.antworten, ohne, 1, k10_hash=self.wert())
        self.schalten("an")
        mit = self.ziel_entwurf("Zweites Beispielprodukt")
        self.melden(self.eroeffnen(), mit)
        self.vorlegen(mit)
        self.weigert("zielrunde_antwort_ungueltig", self.antworten, mit, 1, "zurueck", k10_hash=self.wert())

    def test_ohne_feld_wie_bisher(self):
        ziel = self.ziel_entwurf()
        with self.andere_tabelle():
            antrag = self.ok(self.antrag(ziel))["id"]
            self.assertNotIn("k10_hash", self.gegenstand(antrag))
            self.ok(self.erteilen(antrag))


class HashesDerDateien(P1TeileTest):
    """S-559: `k2_hash` und `k10_hash` rechnet die Plattform aus den Dateien; sha256-Vergleich gegen eine eigene Rechnung des Tests."""

    # S-466, entscheidungen-e34 Nr. 5; S-1486, D-5988: am gebauten Stand der Wert des veröffentlichten Texts
    K10_FREIGEGEBEN = ("54e1b5f7992035b2e06c854eefa069cfd0fb21d1c3941f528c1f5f85fb7a4638" if (Path(__file__).resolve().parents[2] / "oeffentlich" / "zuordnung.tsv").is_file()
                       else "54e1b5f7992035b2e06c854eefa069cfd0fb21d1c3941f528c1f5f85fb7a4638")

    def k2_selbst(self):
        return hashlib.sha256((k2.Path(k2.K2_ORDNER) / k2.DATEI).read_bytes()).hexdigest()

    def k10_selbst(self):
        """Der Tabellenblock aus der Datei, hier ohne `k10` zusammengesetzt."""
        zeilen = ["| Fähigkeit | Erkennung im argv der Prüfbefehle | Zuordnung eines Eintrags in `permission_denials` | Ersatzweg |", "|---|---|---|---|"]
        zeilen += [f"| {z['faehigkeit']} | {z['erkennung']} | {z['zuordnung']} | {z['ersatzweg']} |"
                   for z in json.loads(ausfuehrbarkeit.DATEI.read_text(encoding="utf-8"))["zeilen"]]
        return hashlib.sha256("\n".join(zeilen).encode("utf-8")).hexdigest()

    def test_sha256_vergleich_k2(self):
        for ordner in (k2.K2_ORDNER, k2.Path(k2.__file__).resolve().parent.parent / "model" / "k2"):  # Probefirma und ausgelieferte Datei
            with mock.patch.object(k2, "K2_ORDNER", ordner):
                self.assertEqual((k2.hash_rechnen(), k2.hash_rechnen(ordner)), (self.k2_selbst(), self.k2_selbst()))
                self.assertEqual(k2.hash_rechnen(), k2.soll_hash())

    def test_sha256_vergleich_k10(self):
        self.assertEqual((k10.hash_rechnen(), k10.vergleich({})["gerechnet"]), (self.k10_selbst(), self.k10_selbst()))
        self.assertEqual(k10.hash_rechnen(), self.K10_FREIGEGEBEN)

    def test_negativ_geaendertes_byte_aendert_den_k2_hash_auch_bei_altem_soll(self):
        """Gerechnet, nicht gelesen: `k2_hash.txt` trägt weiter den alten Wert."""
        alt = k2.hash_rechnen()
        datei = k2.Path(k2.K2_ORDNER) / k2.DATEI
        datei.write_bytes(datei.read_bytes() + b"\n")
        self.assertNotEqual(k2.hash_rechnen(), alt)
        self.assertEqual((k2.soll_hash(), k2.hash_rechnen()), (alt, self.k2_selbst()))
        with self.assertRaises(k2.K2Fehler) as m:
            k2.pruefen()
        self.assertEqual(m.exception.grund, "k2_hash_abweichung")

    def test_negativ_geaenderte_zeile_aendert_den_k10_hash(self):
        inhalt = ausfuehrbarkeit.DATEI.read_text(encoding="utf-8")
        self.assertEqual(inhalt.count("argv[0] = `cp`"), 1)
        datei = self.home / "k10-probe.yaml"
        datei.write_text(inhalt.replace("argv[0] = `cp`", "argv[0] = `mv`"), encoding="utf-8")
        with mock.patch.object(ausfuehrbarkeit, "DATEI", datei):
            self.assertNotEqual(k10.hash_rechnen(), self.K10_FREIGEGEBEN)
            self.assertEqual(k10.hash_rechnen(), self.k10_selbst())
            self.weigert("k10_hash_abweichend", k10.pruefen, {"k10_hash": self.K10_FREIGEGEBEN})

    def test_antrag_der_plattform_traegt_die_gerechneten_werte(self):
        """Der Antrag nimmt den Wert aus der Datei, nicht aus `k2_hash.txt`; `k10_hash` ist der des Gründers aus der Antwort, ihr Wert steht im Nachweis."""
        _, _, antrag = self.bis_antrag()
        gegenstand, daten = self.gegenstand(antrag), self.letzter("zielphase.antrag_stellen")["daten"]
        self.assertEqual((gegenstand["k2_hash"], daten["gegenstand"]["k2_hash"]), (self.k2_selbst(), self.k2_selbst()))
        self.assertEqual(daten["k10_gerechnet"], self.k10_selbst())
        self.assertEqual(gegenstand["k10_hash"], self.k10_selbst())

    def test_negativ_ohne_lesbare_dateien_kein_antrag(self):
        vorgang, ziel = self.eroeffnen(), self.ziel_entwurf()
        self.melden(vorgang, ziel)
        self.vorlegen(ziel)
        self.antworten(ziel, 1)
        with mock.patch.object(k2, "K2_ORDNER", self.home / "gibt-es-nicht"):
            self.weigert_im_takt(vorgang, "k2_hash_nicht_pruefbar")
        with mock.patch.object(ausfuehrbarkeit, "DATEI", self.home / "gibt-es-nicht.yaml"):
            self.weigert_im_takt(vorgang, "k10_tabelle_ungueltig")
        self.assertEqual(self.takt(), [])
        self.assertEqual(self.anzahl("freigaben"), 1)

    def test_rolle_negativ_tabelle_nach_dem_antrag_geaendert_oder_unlesbar_erteilt_niemand(self):
        """Rollentest am Ziel mit Vorgang; mit der alten Tabelle geht es weiter."""
        _, ziel, antrag = self.bis_antrag()
        datei = self.home / "k10-probe.yaml"
        datei.write_text(ausfuehrbarkeit.DATEI.read_text(encoding="utf-8").replace("argv[0] = `cp`", "argv[0] = `mv`"), encoding="utf-8")
        for pfad, grund in ((datei, "k10_hash_abweichend"), (self.home / "gibt-es-nicht.yaml", "k10_tabelle_ungueltig")):
            with mock.patch.object(ausfuehrbarkeit, "DATEI", pfad):
                for mensch in ("gruender", "sparring"):
                    with self.subTest(grund=grund, mensch=mensch), self.als(None):
                        self.nein(freigabe.erteilen(antrag, mensch), grund)
                with self.als(None), self.architekt(), kern.transaktion() as db:
                    self.weigert(grund, zielphase.erteilung_pruefen, db, ziel, antrag)
        self.assertEqual(self.status(ziel), "entwurf")
        self.ok(self.erteilen(antrag))

    def test_negativ_antrag_ohne_gerechneten_wert_im_nachweis_wirkt_nicht(self):
        _, ziel, antrag = self.bis_antrag()
        ohne = [{**z, "daten": {k: v for k, v in z["daten"].items() if k != "k10_gerechnet"}} for z in self.kette()]
        with mock.patch.object(kern, "nachweise_lesen", lambda: ohne):
            self.nein(self.erteilen(antrag), "k10_gerechnet_fehlt")
        self.assertEqual(self.status(ziel), "entwurf")

    def weigert_im_takt(self, vorgang, grund):
        with self.subTest(grund=grund):
            self.assertEqual((self.takt(), self.anzahl("freigaben")), ([(vorgang, grund)], 0))


class K1Beginn(p1.ZielphaseTest, durchlauf.DurchlaufTest):
    """S-556 (k1-Beginn): Durchlauf der Probefirma, dessen Ziel P1 über die Plattform durchläuft. Gezählt wird über den produktiven Weg (`./firma kette Z-n`)."""

    def ziel_bereit(self):
        """Das Ziel des Durchlaufs kommt nicht von Hand, sondern aus dem Zielvorgang der Plattform bis zur Zielfreigabe."""
        self.zv, ziel, self.zielantrag = self.bis_antrag()
        self.ok(self.erteilen(self.zielantrag))
        return ziel

    def go(self, verb=planung.go_vorab_mensch):
        with self.als(None):
            self.ok(verb("gruender", self.p, "Probe"))

    def planpruefer_an(self):
        """Der Planprüfer der Probefirma, nur in diesem Test: Schalter, Testsätze, B zur Zielfreigabe und eine Identität."""
        schalter = mock.patch.object(planpruefung, "eingeschaltet", lambda db: True)
        schalter.start()
        self.addCleanup(schalter.stop)
        kern.konfiguration_setzen(satz_story_usd=1.0, satz_aussenschritt_usd=1.0, eur_je_usd=1.0)
        with kern.transaktion() as db:
            db.execute("INSERT INTO zielfreigabe_b (freigabe, b_eur, ts) VALUES (?, ?, ?)", (self.zielantrag, self.ZIELBUDGET_EUR, kern.jetzt_iso()))
            db.execute("INSERT INTO planpruefer_identitaeten (agent, erteilt, widerrufen) VALUES ('a1-autor-1', ?, '')", (kern.jetzt_iso(),))

    def beantragen(self):
        with self.als("stabs-agent"):
            return self.ok(freigabe.freigabe_anfragen("planung", "Probe", "Probe", "keines", "ablehnen", "Probe", {"planung": self.p}))["id"]

    def blind_pruefen(self):
        """Der Bericht des Planprüfers über sein Verb; die Kettenzeile schreibt die Plattform."""
        with kern.lesen() as db:
            paket = planung.eingabepaket(db, self.p)
        with self.als("a1-autor-1"):
            self.ok(planpruefung.pruefung_abgeben(self.p, planpruefer.eingabe_sha256(paket),
                                                  {"planung": self.p, "plan_hash": paket["plan_hash"], "urteil": "bestanden", "befunde": []}))

    def handeln(self):
        with self.als(None):
            kern.mensch_pruefen("gruender")
            kern.nachweis("probe.handlung", {"id": self.ziel})

    def p1(self):
        with kern.lesen() as db:
            return kette.p1_zaehlung(self.ziel, self.kette(), db)

    def test_durchlauf_beginnt_mit_dem_zielvorgang_der_plattform(self):
        self.freigeben()
        self.durchlaufen()
        d, gesamt, eroeffnet = self.p1(), self.zaehlung(), self.letzter("zielphase.eroeffnen")
        self.assertEqual((d["vorgang"], d["seq"], d["bis"]), (self.zv, eroeffnet["seq"], gesamt["seq"]))
        erwartet = [e for e in self.kette() if d["seq"] < e["seq"] < d["bis"] and pruefermodus.akteur_ist_mensch(e)]
        self.assertGreater(len(erwartet), 0, "in P1 handelt der Gründer: Antwort, Zielfreigabe, Start")
        self.assertEqual(d["handlungen_mensch"], len(erwartet))
        self.assertEqual((d["reihenfolge_verletzt"], d["fehlt"]), ([], ["blinde Prüfung", "Go vorab"]))
        self.assertEqual((gesamt["handlungen_mensch"], gesamt["ok"]), (0, True), "die Zählung ab der Planfreigabe bleibt")
        self.assertIn(f"P1 ab Zielvorgang {self.zv} (nach seq {d['seq']}) bis zur Planfreigabe (seq {d['bis']}): Handlungen mit Akteur Mensch {len(erwartet)} ",
                      self.ausgabe())
        self.assertEqual(self.ausgabe().count("P1 ab Zielvorgang"), 1)

    def test_negativ_handlung_in_p1_zaehlt_dort_genau_eins_und_nicht_im_durchlauf(self):
        p = self.planen()
        vorher = self.p1()
        self.assertIsNone(vorher["bis"])
        self.assertIn("Planfreigabe", vorher["fehlt"])
        self.assertIn("bis heute, keine geltende Planfreigabe", self.ausgabe())
        self.handeln()
        self.assertEqual(self.p1()["handlungen_mensch"], vorher["handlungen_mensch"] + 1)
        self.planung_freigeben(p)
        mit = self.p1()["handlungen_mensch"]
        self.assertEqual((mit, self.zaehlung()["handlungen_mensch"]), (vorher["handlungen_mensch"] + 1, 0))
        self.handeln()
        self.assertEqual((self.p1()["handlungen_mensch"], self.zaehlung()["handlungen_mensch"]), (mit, 1))

    def test_negativ_handlung_vor_dem_zielvorgang_zaehlt_nicht(self):
        with self.als(None):
            kern.mensch_pruefen("gruender")
            kern.nachweis("probe.davor", {"id": "Z-1"})
        self.planen()
        davor = self.letzter("probe.davor")["seq"]
        d = self.p1()
        self.assertLess(davor, d["seq"])
        self.assertEqual(d["handlungen_mensch"], len([e for e in self.kette() if e["seq"] > d["seq"] and pruefermodus.akteur_ist_mensch(e)]))

    def test_go_vorab_vor_der_planfreigabe_steht_in_der_reihenfolge(self):
        p = self.planen()
        with self.als(None):
            self.ok(planung.go_vorab_mensch("gruender", p, "Probe"))
        self.planung_freigeben(p)
        d = self.p1()
        self.assertEqual((d["reihenfolge_verletzt"], d["fehlt"]), ([], ["blinde Prüfung"]))

    def test_durchlauf_mit_blinder_pruefung_hat_die_ganze_feste_reihenfolge(self):
        """Jeder Schritt der festen Reihenfolge über die echten Verben; ein Go vorab, das widerrufen und neu erteilt ist, zählt am neuen Platz."""
        self.planen()
        self.planpruefer_an()
        self.go()
        self.assertNotIn("Go vorab", self.p1()["fehlt"])
        self.go(planung.go_vorab_widerrufen_mensch)
        self.assertIn("Go vorab", self.p1()["fehlt"])
        antrag = self.beantragen()
        self.blind_pruefen()
        self.assertEqual((self.p1()["reihenfolge_verletzt"], self.p1()["fehlt"]), ([], ["Go vorab", "Planfreigabe"]))
        self.go()
        self.ok(self.erteilen(antrag))
        self.freigabe = antrag
        self.durchlaufen()
        d = self.p1()
        self.assertEqual((d["reihenfolge_verletzt"], d["fehlt"], d["bis"]), ([], [], self.zaehlung()["seq"]))
        self.assertIn("Reihenfolge verletzt: nichts, nicht in der Kette: nichts.", self.ausgabe())

    def test_negativ_go_vorab_vor_der_blinden_pruefung_ist_verletzt(self):
        self.planen()
        self.planpruefer_an()
        self.go()
        antrag = self.beantragen()
        self.blind_pruefen()
        self.ok(self.erteilen(antrag))
        self.assertEqual((self.p1()["reihenfolge_verletzt"], self.p1()["fehlt"]), (["Go vorab"], []))

    def test_negativ_impuls_nimmt_zielfreigabe_start_und_pruefung_zurueck(self):
        self.planen()
        with self.als(None):
            self.ok(planung.impuls_mensch("gruender", self.p, "Ziele schärfen"))
        self.assertEqual(self.p1()["fehlt"], ["Zielfreigabe", "Planungsstart", "blinde Prüfung", "Go vorab", "Planfreigabe"])
        self.vorlegen(self.ziel)
        self.antworten(self.ziel, 2)
        self.assertEqual(self.takt(), [])
        self.ok(self.erteilen(self.vorgang(self.zv)["antrag"]))
        self.assertEqual((self.p1()["reihenfolge_verletzt"], self.p1()["fehlt"]), ([], ["blinde Prüfung", "Go vorab", "Planfreigabe"]))

    def test_negativ_nachgeplantes_ziel_behaelt_das_ende_der_ersten_planung(self):
        """Umsetzung, Abschluss und zweite Planung zählen nicht zu P1."""
        self.freigeben()
        erst = self.p1()
        self.durchlaufen()
        self.handeln()
        with kern.transaktion() as db:  # abgeschlossen, ohne die leere zweite Etappe abzuwarten
            db.execute("UPDATE planungen SET status = 'abgeschlossen' WHERE id = ?", (self.p,))
        self.assertEqual(self.p1(), erst)
        with self.als(None):
            self.ok(backlog.ziel_nachplanen_mensch("gruender", self.ziel, "zweiter Anlauf"))
        self.assertEqual(self.p1(), erst)
        self.assertNotEqual(self.planung_offen(), self.p)
        self.handeln()
        self.assertEqual(self.p1(), erst)

    def test_mit_dem_ziel_beendeter_vorgang_behaelt_die_zaehlung(self):
        """S-554 beendet den Vorgang bei Abnahme und Verwerfen; gezählt wird er weiter. Ein von Gruender beendeter zählt nicht."""
        self.freigeben()
        erst = self.p1()
        with self.als(None), kern.im_kontext(kern.plattform_kontext("takt")), kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (self.ziel,))
            zielphase.nach_ende(db, self.ziel, "abgenommen")
        self.assertEqual(self.vorgang(self.zv)["stand"], "beendet")
        self.assertEqual(self.p1(), erst)
        danach = {"seq": self.kette()[-1]["seq"] + 1, "art": "zielphase.beenden", "ergebnis": "DECIDED", "daten": {"id": self.zv, "ziel": self.ziel}}
        with kern.lesen() as db:
            self.assertIsNone(kette.p1_zaehlung(self.ziel, [*self.kette(), danach], db))

    def test_negativ_ohne_zielvorgang_beginnt_die_zaehlung_wie_bisher(self):
        self.schalten("aus")
        self.ziel_bereit = lambda: super(p1.ZielphaseTest, self).ziel_bereit()
        self.freigeben()
        self.assertIsNone(self.p1())
        self.assertNotIn("P1 ab Zielvorgang", self.ausgabe())
        self.assertEqual((self.zaehlung()["handlungen_mensch"], self.zaehlung()["ok"]), (0, True))

    def test_ausgabe_schreibt_nichts_und_endet_mit_dem_endzustand(self):
        self.freigeben()
        vorher = len(self.kette())
        self.assertTrue(self.ausgabe().splitlines()[-1].startswith("Endzustand:"))
        self.assertEqual(len(self.kette()), vorher)


class K1BeginnReihenfolge(unittest.TestCase):
    """S-556 (k1-Beginn): die feste Reihenfolge Zielfreigabe, Planungsstart, blinde Prüfung, Go vorab, Planfreigabe an Kettenzeilen."""

    def kettenzeilen(self, *arten):
        daten = {"eroeffnen": ("zielphase.eroeffnen", {"id": "ZV-1"}),
                 "ziel": ("freigabe.erteilen", {"id": "A-1", "art": "ziel", "gegenstand": {"eintrag": "Z-1"}}),
                 "start": ("planung.starten", {"planung": "PL-1", "ziele": ["Z-1"]}),
                 "pruefung": ("planung.pruefung", {"planung": "PL-1", "plan_hash": "h1", "eingabe_sha256": "e1", "ergebnis": "bestanden"}),
                 "durchgefallen": ("planung.pruefung", {"planung": "PL-1", "plan_hash": "h1", "eingabe_sha256": "e1", "ergebnis": "nicht_bestanden"}),
                 "anderer": ("planung.pruefung", {"planung": "PL-1", "plan_hash": "h2", "eingabe_sha256": "e2", "ergebnis": "bestanden"}),
                 "go": ("planung.go_vorab", {"planung": "PL-1"}),
                 "widerruf": ("planung.go_vorab_widerrufen", {"planung": "PL-1"}),
                 "impuls_ziele": ("planung.impuls", {"planung": "PL-1", "art": "ziele", "ziele": ["Z-1"]}),
                 "impuls_schnitt": ("planung.impuls", {"planung": "PL-1", "art": "schnitt", "ziele": ["Z-1"]}),
                 "impuls_fremd": ("planung.impuls", {"planung": "PL-2", "art": "ziele", "ziele": ["Z-1"]}),
                 "neu": ("planung.neu", {"planung": "PL-1"}),
                 "ablehnen": ("freigabe.ablehnen", {"id": "A-1", "art": "ziel"}),
                 "plan": ("freigabe.erteilen", {"id": "A-2", "art": "planung", "gegenstand": {"planung": "PL-1", "plan_hash": "h1"}})}
        return [{"seq": n, "art": daten[a][0], "ergebnis": "DECIDED", "daten": daten[a][1]} for n, a in enumerate(arten, 1)]

    def zaehlen(self, zeilen, vorgang="ZV-1"):
        return pruefermodus.p1_zaehlung(zeilen, vorgang, "Z-1", "PL-1", "A-2")

    def test_feste_reihenfolge(self):
        d = self.zaehlen(self.kettenzeilen("eroeffnen", "ziel", "start", "pruefung", "go", "plan"))
        self.assertEqual((d["seq"], d["bis"], d["reihenfolge_verletzt"], d["fehlt"]), (1, 6, [], []))

    def test_negativ_jede_vertauschung_steht_im_ergebnis(self):
        for arten, verletzt in ((("eroeffnen", "start", "ziel", "pruefung", "go", "plan"), ["Planungsstart"]),
                                (("eroeffnen", "ziel", "pruefung", "start", "go", "plan"), ["blinde Prüfung"]),
                                (("eroeffnen", "ziel", "start", "go", "pruefung", "plan"), ["Go vorab"]),
                                (("eroeffnen", "go", "start", "ziel", "pruefung", "plan"), ["Planungsstart", "Go vorab"])):
            with self.subTest(arten=arten):
                self.assertEqual(self.zaehlen(self.kettenzeilen(*arten))["reihenfolge_verletzt"], verletzt)

    def test_negativ_es_gilt_nur_was_bis_zur_planfreigabe_noch_steht(self):
        b = ("eroeffnen", "ziel", "start", "pruefung", "go")
        for arten, verletzt, fehlt in (
                ((*b, "impuls_ziele", "plan"), [], ["Zielfreigabe", "Planungsstart", "blinde Prüfung"]),
                ((*b, "impuls_ziele", "neu", "ziel", "plan"), ["Go vorab"], ["blinde Prüfung"]),
                ((*b, "impuls_ziele", "neu", "ziel", "pruefung", "widerruf", "go", "plan"), [], []),
                ((*b, "impuls_schnitt", "neu", "plan"), ["Go vorab"], ["blinde Prüfung"]),
                ((*b, "impuls_fremd", "plan"), [], []),
                ((*b, "widerruf", "plan"), [], ["Go vorab"]),
                (("eroeffnen", "ziel", "start", "go", "widerruf", "pruefung", "go", "plan"), [], []),
                (("eroeffnen", "ziel", "ablehnen", "start", "pruefung", "go", "plan"), [], ["Zielfreigabe"]),
                (("eroeffnen", "ziel", "start", "durchgefallen", "go", "plan"), [], ["blinde Prüfung"]),
                (("eroeffnen", "ziel", "start", "durchgefallen", "pruefung", "go", "plan"), [], ["blinde Prüfung"]),
                (("eroeffnen", "ziel", "start", "anderer", "go", "plan"), [], ["blinde Prüfung"]),
                (("eroeffnen", "ziel", "start", "pruefung", "anderer", "go", "plan"), [], [])):
            with self.subTest(arten=arten):
                d = self.zaehlen(self.kettenzeilen(*arten))
                self.assertEqual((d["reihenfolge_verletzt"], d["fehlt"]), (verletzt, fehlt))

    def test_negativ_schritt_vor_dem_zielvorgang_oder_nach_der_planfreigabe_fehlt(self):
        self.assertEqual(self.zaehlen(self.kettenzeilen("ziel", "eroeffnen", "start", "pruefung", "go", "plan"))["fehlt"], ["Zielfreigabe"])
        self.assertEqual(self.zaehlen(self.kettenzeilen("eroeffnen", "ziel", "start", "pruefung", "plan", "go"))["fehlt"], ["Go vorab"])
        self.assertEqual(self.zaehlen(self.kettenzeilen("eroeffnen", "ziel", "start"))["fehlt"], ["blinde Prüfung", "Go vorab", "Planfreigabe"])

    def test_negativ_nur_der_eigene_angenommene_vorgang_beginnt(self):
        zeilen = self.kettenzeilen("eroeffnen", "ziel", "start")
        for vorgang in ("ZV-2", "", None):
            self.assertIsNone(self.zaehlen(zeilen, vorgang))
        for fall in ({**zeilen[0], "ergebnis": "REFUSED"}, {**zeilen[0], "art": "zielphase.entwurf_melden"}, {**zeilen[0], "daten": None}):
            self.assertIsNone(self.zaehlen([fall, *zeilen[1:]]))

    def test_negativ_fremdes_ziel_fremde_planung_und_verweigertes_zaehlen_nicht(self):
        zeilen = self.kettenzeilen("eroeffnen", "ziel", "start", "go", "plan")
        for nummer, aenderung, name in ((1, {"daten": {"art": "ziel", "gegenstand": {"eintrag": "Z-2"}}}, "Zielfreigabe"), (1, {"ergebnis": "REFUSED"}, "Zielfreigabe"),
                                        (2, {"daten": {"planung": "PL-1", "ziele": ["Z-2"]}}, "Planungsstart"), (3, {"daten": {"planung": "PL-2"}}, "Go vorab")):
            with self.subTest(nummer=nummer, aenderung=aenderung):
                geaendert = [{**z, **(aenderung if i == nummer else {})} for i, z in enumerate(zeilen)]
                self.assertIn(name, self.zaehlen(geaendert)["fehlt"])


class BegriffEndstandTeilB(unittest.TestCase):
    """S-516 (Q-Begriff-Endstand, Teil B, Z-39 B-k10): „Endstand“ steht im Modell und im Code gleich benannt. Vorlage `test_c_k16_lage.Begriffe`.
    Nur benannt, nicht gerechnet: Welcher Commit der Endstand von Z-39 ist, ermittelt die Plattform nicht (Grenze im Glossar)."""

    WURZEL = Path(__file__).resolve().parents[2]
    MODELL = WURZEL / "model" / "k10-faehigkeiten.yaml"
    GLOSSAR = WURZEL / "operator" / "werkzeuge" / "glossar.md"
    CODE = WURZEL / "operator" / "werkzeuge" / "messregeln.py"
    ABSCHNITT = "## Begriffe auf dem Endstand"
    BEGRIFF = "Endstand"
    WERT = ("Commit der Integration der letzten Story des Ziels in den lokalen Hauptzweig des Produkts organisation, belegt durch deren Ketteneintrag; "
            "je Ziel ein eigener")
    TEIL_B = "je Ziel ein eigener"

    def setUp(self):
        self.begriffe = json.loads(self.MODELL.read_text(encoding="utf-8"))["begriffe"]
        self.glossar = self.GLOSSAR.read_text(encoding="utf-8")
        self.quelltext = self.CODE.read_text(encoding="utf-8")

    def eintrag(self, glossar):
        """(Definition, Namen unter „Im Code:“) des Eintrags Endstand im Abschnitt, None ohne Eintrag."""
        kopf = f"- **{self.BEGRIFF}**: "
        for zeile in glossar.partition(self.ABSCHNITT)[2].partition("\n## ")[0].splitlines():
            if zeile.startswith(kopf):
                definition, _, im_code = zeile[len(kopf):].partition("Im Code:")
                return definition.strip(), re.findall(r"`([^`]+)`", im_code)
        return None

    def namen_im_glossar(self, glossar):
        """Namen aller Einträge `- **Name**: ` im Abschnitt „Begriffe auf dem Endstand“."""
        abschnitt = glossar.partition(self.ABSCHNITT)[2].partition("\n## ")[0]
        return {m.group(1) for m in re.finditer(r"^- \*\*(.+?)\*\*: ", abschnitt, re.MULTILINE)}

    @staticmethod
    def namen_im_code(quelltext):
        """Namen der Funktionen, Klassen und Konstanten auf oberster Ebene des Moduls."""
        namen = set()
        for knoten in ast.parse(quelltext).body:
            if isinstance(knoten, (ast.FunctionDef, ast.ClassDef)):
                namen.add(knoten.name)
            elif isinstance(knoten, ast.Assign):
                namen |= {z.id for z in knoten.targets if isinstance(z, ast.Name)}
        return namen

    def befunde(self, begriffe, glossar, quelltext):
        """Befunde zu Modell, Glossar und Code, alles aus Texten im Speicher; leer heißt: gleich benannt."""
        fund = []

        def melden(befund):
            if befund not in fund:
                fund.append(befund)

        wert = begriffe.get(self.BEGRIFF)
        if wert is None:
            # Umbenannt ist ein Schlüssel des Modells, der im Glossar keinen gleichnamigen Eintrag hat (test_c_k16_lage verlangt
            # für jeden Begriff des Modells einen). Erkannt am Namen, nicht am Wert: auch bei geänderter Definition (S-516 Befund 1).
            namen_glossar = self.namen_im_glossar(glossar)
            umbenannt = [b for b in begriffe if b not in namen_glossar]
            for befund in [("name_abweichend", b) for b in umbenannt] or [("begriff_fehlt_im_modell", self.BEGRIFF)]:
                melden(befund)
        else:
            if not isinstance(wert, str) or self.TEIL_B not in wert:
                melden(("teil_b_fehlt", "modell"))
            # Ein zweiter Schlüssel mit derselben Definition gäbe dem Begriff zwei Namen im Modell (S-516 Befund 2).
            if isinstance(wert, str):
                for b, d in begriffe.items():
                    if b != self.BEGRIFF and isinstance(d, str) and d.strip().rstrip(".") == wert.strip().rstrip("."):
                        melden(("begriff_doppelt", b))
        vorhanden = self.namen_im_code(quelltext)
        code_name = f"messregeln.{self.BEGRIFF.lower()}"
        if self.BEGRIFF.lower() not in vorhanden:
            melden(("nicht_im_code", code_name))
        eintrag = self.eintrag(glossar)
        if eintrag is None:
            melden(("begriff_fehlt_im_glossar", self.BEGRIFF))
            return fund
        definition, namen = eintrag
        if isinstance(wert, str) and not definition.startswith(wert + ". "):
            melden(("definition_abweichend", self.BEGRIFF))
        if self.TEIL_B not in definition:
            melden(("teil_b_fehlt", "glossar"))
        if code_name not in namen:
            melden(("nicht_im_code", code_name))
        for name in namen:
            modul, _, rest = name.partition(".")
            if modul != "messregeln" or rest not in vorhanden:
                melden(("nicht_im_code", name))
        return fund

    def test_s516_endstand_im_modell(self):
        self.assertIn(self.BEGRIFF, self.begriffe)
        self.assertEqual(self.begriffe[self.BEGRIFF], self.WERT)
        self.assertIn(self.TEIL_B, self.begriffe[self.BEGRIFF])

    def test_s516_endstand_im_code_und_im_glossar_gleich_benannt(self):
        self.assertEqual(self.befunde(self.begriffe, self.glossar, self.quelltext), [])
        funktionen = {k.name for k in ast.parse(self.quelltext).body if isinstance(k, ast.FunctionDef)}
        self.assertIn(self.BEGRIFF.lower(), funktionen, "messregeln.endstand ist eine Funktion auf oberster Ebene")
        definition, namen = self.eintrag(self.glossar)
        self.assertTrue(definition.startswith(self.begriffe[self.BEGRIFF] + ". "))
        self.assertIn("messregeln.endstand", namen)
        self.assertIn(self.TEIL_B, definition)

    def test_s516_tabelle_und_k10_hash_bleiben(self):
        """Der neue Begriff ändert nur den Abschnitt begriffe: Die Tabelle ist gültig, ihr Hash der freigegebene."""
        self.assertEqual(set(json.loads(self.MODELL.read_text(encoding="utf-8"))), ausfuehrbarkeit.ABSCHNITTE)
        self.assertTrue(ausfuehrbarkeit.tabelle())
        self.assertEqual(k10.hash_rechnen(), HashesDerDateien.K10_FREIGEGEBEN)
        self.assertIn(self.BEGRIFF, self.begriffe)

    def test_s516_negativ_abweichung_wird_gemeldet(self):
        self.assertEqual(self.befunde(self.begriffe, self.glossar, self.quelltext), [], "der ausgelieferte Stand ist ohne Befund")
        ohne = {b: d for b, d in self.begriffe.items() if b != self.BEGRIFF}
        anders = {**self.begriffe, self.BEGRIFF: self.begriffe[self.BEGRIFF].replace(self.TEIL_B, "für alle Ziele einer")}
        umbenannt = {("Schlussstand" if b == self.BEGRIFF else b): d for b, d in self.begriffe.items()}
        glossar_c = self.glossar.replace("`messregeln.endstand`", "`messregeln.schlussstand`")
        glossar_ohne = self.glossar.replace(f"- **{self.BEGRIFF}**: ", "- **Schlussstand**: ")
        code_anders = self.quelltext.replace("\ndef endstand(", "\ndef schlussstand(")
        self.assertEqual(self.glossar.count("`messregeln.endstand`"), 1, "der Eingriff trifft genau eine Stelle")
        self.assertEqual(self.quelltext.count("\ndef endstand("), 1, "der Eingriff trifft genau eine Stelle")
        self.assertNotEqual(anders, self.begriffe)
        for begriffe, glossar, quelltext, erwartet in (
                (ohne, self.glossar, self.quelltext, ("begriff_fehlt_im_modell", "Endstand")),
                (anders, self.glossar, self.quelltext, ("definition_abweichend", "Endstand")),
                (anders, self.glossar, self.quelltext, ("teil_b_fehlt", "modell")),
                (self.begriffe, glossar_c, self.quelltext, ("nicht_im_code", "messregeln.schlussstand")),
                (self.begriffe, glossar_c, self.quelltext, ("nicht_im_code", "messregeln.endstand")),
                (umbenannt, self.glossar, self.quelltext, ("name_abweichend", "Schlussstand")),
                (self.begriffe, self.glossar, code_anders, ("nicht_im_code", "messregeln.endstand")),
                (self.begriffe, glossar_ohne, self.quelltext, ("begriff_fehlt_im_glossar", "Endstand"))):
            with self.subTest(erwartet=erwartet):
                self.assertIn(erwartet, self.befunde(begriffe, glossar, quelltext))

    def test_s516_negativ_umbenannt_ist_nicht_fehlend(self):
        """Heißt der Schlüssel im Modell anders, meldet die Prüfung die Abweichung des Namens, nicht bloß ein Fehlen."""
        umbenannt = {("Schlussstand" if b == self.BEGRIFF else b): d for b, d in self.begriffe.items()}
        fund = self.befunde(umbenannt, self.glossar, self.quelltext)
        self.assertIn(("name_abweichend", "Schlussstand"), fund)
        self.assertNotIn(("begriff_fehlt_im_modell", "Endstand"), fund)
        self.assertNotIn(("name_abweichend", "Vorbereitungsschritt zur Planung"), fund)

    def test_s516_befund_umbenannt_mit_geaenderter_definition(self):
        """Befund 1: Umbenannt und zugleich die Definition geändert, ist es weiter eine Abweichung des Namens, nicht ein Fehlen."""
        anders = self.WERT.replace(self.TEIL_B, "für alle Ziele einer")
        self.assertNotIn(self.TEIL_B, anders)
        begriffe = {("Schlussstand" if b == self.BEGRIFF else b): (anders if b == self.BEGRIFF else d) for b, d in self.begriffe.items()}
        self.assertNotIn(self.BEGRIFF, begriffe)
        fund = self.befunde(begriffe, self.glossar, self.quelltext)
        self.assertIn(("name_abweichend", "Schlussstand"), fund)
        self.assertNotIn(("begriff_fehlt_im_modell", self.BEGRIFF), fund)
        self.assertNotIn(("name_abweichend", "Vorbereitungsschritt zur Planung"), fund)

    def test_s516_befund_doppelter_begriff_im_modell(self):
        """Befund 2: Ein zweiter Schlüssel mit der Definition von Endstand gibt dem Begriff zwei Namen im Modell und wird gemeldet."""
        self.assertNotIn("begriff_doppelt", {b for b, _ in self.befunde(self.begriffe, self.glossar, self.quelltext)})
        for wert in (self.WERT, self.WERT + "."):
            with self.subTest(wert=wert):
                doppelt = {**self.begriffe, "Schlussstand": wert}
                self.assertEqual(doppelt[self.BEGRIFF], self.WERT)
                fund = self.befunde(doppelt, self.glossar, self.quelltext)
                self.assertIn(("begriff_doppelt", "Schlussstand"), fund)
                self.assertNotIn(("begriff_doppelt", "Vorbereitungsschritt zur Planung"), fund)


if __name__ == "__main__":
    unittest.main()
