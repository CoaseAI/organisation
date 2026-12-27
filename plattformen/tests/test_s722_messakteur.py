"""S-722 (Z-38 A-k5, SV-14, Träger k5-Messakteur; Feature F-176; R2a, Reststory aus S-445): Rechte des Architekten am Messakteur, ausgeliefert aus.

k1, je Teil (Zitate aus Zielentwurf 20261122T1700): (a) Standard-Messakteur Architekt (Z. 417, 1448): `S722Standard`; (b) Verb `ziel akteur` ändert nur den
Akteur, ohne das Ziel anzuhalten (Z. 418): `S722ZielAkteur`; (c) Feld `kriterium` nachträglich (Z. 419, 1449): `S722Kriterium`; (d) Zwecke bei einem Impuls
überarbeitbar (Z. 419, Lesart L-d nach Entscheidung E1 des Gründers): `S722Zweck`. Rechte-Teil (Entscheidung des Gründers 03.12.): Je Befugnis ein eigener
Schalter des Gründers (`messakteur.BEFUGNISSE`), ausgeliefert aus, `S722Schalter`; eingeschaltet wird nur in der Fixture über den Weg des Gründers im eigenen
Terminal. Die Widerrufstests (`test_s722_<teil>_widerruf`) stehen im Register k11-widerruf (internes Dokument), `ziel akteur` als
k11-33 Nr. 23 und in der Handlungsliste (tests/test_kette_felder.py). Am alten Stand fehlt `messakteur`: Jeder Test dieser Datei ist dort rot."""
import contextlib
import contextvars
import io
import json
import os
from contextlib import contextmanager
from unittest import mock

from hilfe import FirmaTest
from test_handlung_weg import architekt

import aussen
import backlog
import cli
import ergebnisse
import kern
import messakteur
import nachweis
import planung

STAB = "stabs-agent"
ARCHITEKT = "unternehmensarchitekt"
GRUND = "Entscheidung des Gründers 03.12., Rechte am Messakteur (S-722)"
TEXT = dict(was="Ziel", fuer_wen="Kunden", wozu="Nutzen", konsequenz="kein Umsatz", qualitaet="hoch")
AGENTEN = (STAB, ARCHITEKT, "einheit-a-po", "a1-po", "a1-autor-1")
FELDER_GLEICH = ("eintrag", "schluessel", "messbar", "pruefart", "pruefung", "stufe", "messung", "messzeitpunkt", "ausnahme", "werte_von")


class Aufbau(FirmaTest):
    def firma(self, *argumente):
        """Ein Aufruf der CLI im selben Prozess, in einer eigenen Kopie des Kontexts (wie test_architektweg.WegTest). Liefert (Exit, Ausgabe)."""
        ausgabe = io.StringIO()
        with contextlib.redirect_stdout(ausgabe):
            code = contextvars.copy_context().run(cli.main, list(argumente))
        return code, ausgabe.getvalue()

    @contextmanager
    def architekt_sitzung(self):
        """Die Session des Architekten: Claude Code außerhalb der Firma, ohne Agentenvariable der Firma und ohne Terminal (wie test_architektweg)."""
        werte = {k: v for k, v in os.environ.items() if k not in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ", "COASE_SITZUNG")}
        with mock.patch.dict(os.environ, {**werte, "CLAUDECODE": "1"}, clear=True), kern.im_kontext(None):
            yield

    def chat(self):
        return ["--als", "architekt", "--chat-klausel", "Stell den Messakteur um.", "--chat-zeit", kern.jetzt_iso(), "--chat-sitzung", "s-722"]

    def schalten(self, befugnis, an=True, grund=GRUND, mensch="gruender"):
        with self.als(None):
            return (messakteur.einschalten_mensch if an else messakteur.ausschalten_mensch)(mensch, befugnis, grund)

    def ein(self, befugnis):
        return self.ok(self.schalten(befugnis))["id"]

    def aus(self, befugnis):
        return self.ok(self.schalten(befugnis, an=False, grund="Befund"))["id"]

    def schalter(self, befugnis):
        with kern.lesen() as db:
            return messakteur.schalter(db, befugnis)

    def wert(self, befehl, *werte):
        with kern.lesen() as db:
            zeile = db.execute(befehl, werte).fetchone()
        return zeile[0] if zeile is not None else None

    def kriterium(self, eintrag, schluessel="k1"):
        with kern.lesen() as db:
            return dict(backlog._kriterium_aktuell(db, eintrag, schluessel))

    def pruefe_eintrag(self, art, agent=ARCHITEKT):
        eintrag = self.letzter(art)
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"]), ("DECIDED", agent))
        self.assertEqual(nachweis.auskunft_luecken(eintrag), [])
        return eintrag

    def decided(self, art):
        return [e for e in self.kette() if e["art"] == art and e["ergebnis"] == "DECIDED"]

    def ziel_entwurf(self):
        with self.als(STAB):
            return self.ok(backlog.eintrag_anlegen("ziel", **TEXT))["id"]

    def setzen(self, ziel, schluessel="k1", pruefart="urteil", **mehr):
        with self.als(STAB):
            return backlog.kriterium_setzen(ziel, schluessel, "Muss: Umsatz im Quartal über null", pruefart, **mehr)

    def akteur(self, ziel, misst, schluessel="k1", weg="chat"):
        with kern.im_kontext(architekt(weg)):
            return messakteur.ziel_akteur_mensch("gruender", ziel, schluessel, misst)

    def gruender(self, ziel, misst, schluessel="k1", mensch="gruender"):
        with self.als(None):
            return messakteur.ziel_akteur_mensch(mensch, ziel, schluessel, misst)

    def misst_setzen(self, ziel, misst, ort="aussenschritt", schluessel="k1"):
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET misst = ?, ort = ? WHERE eintrag = ? AND schluessel = ?", (misst, ort, ziel, schluessel))

    def messschritt(self, bezug, art="messung", zweck="Sichtbarkeit der Seite messen", kriterium=""):
        with self.als(STAB):
            return self.ok(aussen.aussenschritt_anlegen(art, bezug, zweck, "Zahl der Aufrufe", wirkung="keine", kriterium=kriterium))["id"]

    def schritt(self, kennung):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM aussenschritte WHERE id = ?", (kennung,)).fetchone())


class S722Schalter(Aufbau):
    def test_s722_aus_bleibt_aus(self):
        """Ausgeliefert: keine Zeile je Befugnis, also aus. Der Architekt bekommt je Befugnis `<befugnis>_aus` mit ihrem Namen, vor jeder anderen Prüfung (auch
        mit Angaben, die es nicht gibt); der Standard-Messakteur greift nicht. Nichts ändert sich, die Kette trägt kein DECIDED der Befugnisse."""
        self.assertEqual(messakteur.BEFUGNISSE, ("standard_messakteur", "ziel_akteur", "kriterium_nachtragen", "zweck_impuls"))
        self.assertEqual(self.wert("SELECT COUNT(*) FROM messakteur_schalter"), 0)
        for befugnis in (*messakteur.BEFUGNISSE, "gibt_es_nicht"):
            self.assertIsNone(self.schalter(befugnis))
        with kern.im_kontext(architekt("chat")):
            for antwort, befugnis in ((messakteur.ziel_akteur_mensch("gruender", "Z-99", "k9", "Architekt"), "ziel_akteur"),
                                      (messakteur.kriterium_nachtragen_architekt("AS-99", "Z-99:k9"), "kriterium_nachtragen"),
                                      (messakteur.zweck_ueberarbeiten_architekt("AS-99", "Neu", "IM-99"), "zweck_impuls")):
                with self.subTest(befugnis=befugnis):
                    self.assertEqual(self.nein(antwort, f"{befugnis}_aus")["daten"]["befugnis"], befugnis)
        ziel = self.ziel_entwurf()
        self.ok(self.setzen(ziel))
        self.assertEqual((self.kriterium(ziel)["misst"], self.kriterium(ziel)["ort"]), ("", ""))
        self.assertNotIn("standard_messakteur", self.letzter("backlog.kriterium_setzen")["daten"])
        self.assertEqual([e for e in self.kette() if e["art"].startswith("messakteur.") and e["ergebnis"] == "DECIDED"], [])

    def test_s722_gruender_schaltet_ein_und_aus(self):
        """Nur der Gründer im eigenen Terminal schaltet, mit Grund; der Grund steht nicht in der Kette. Die Schalter sind getrennt. Ein Stand, der nicht genau
        `an` ist, gilt als aus."""
        kennung = self.ein(messakteur.ZIEL_AKTEUR)
        self.assertTrue(kennung.startswith("MAS-"))
        self.assertEqual(self.schalter(messakteur.ZIEL_AKTEUR), kennung)
        for andere in (messakteur.STANDARD, messakteur.KRITERIUM, messakteur.ZWECK):
            self.assertIsNone(self.schalter(andere), "die Schalter sind getrennt")
        eintrag = self.letzter("messakteur.einschalten")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["id"], eintrag["daten"]["befugnis"], eintrag["daten"]["stand"]),
                         ("mensch:gruender", kennung, "ziel_akteur", "an"))
        self.assertNotIn(GRUND, json.dumps(eintrag["daten"], ensure_ascii=False))
        self.assertEqual(nachweis.auskunft_luecken(eintrag), [])
        self.aus(messakteur.ZIEL_AKTEUR)
        self.assertIsNone(self.schalter(messakteur.ZIEL_AKTEUR))
        self.assertEqual(self.letzter("messakteur.ausschalten")["agent"], "mensch:gruender")
        for grund in ("", "  ", None):
            with self.subTest(grund=grund):
                self.nein(self.schalten(messakteur.ZIEL_AKTEUR, grund=grund), "pflichtfeld_leer:grund")
        self.nein(self.schalten(messakteur.ZIEL_AKTEUR, grund="x" * (messakteur.GRUND_MAX + 1)), "text_zu_lang:grund")
        self.nein(self.schalten("alles"), "schalter_unbekannt")
        self.ein(messakteur.ZWECK)
        for stand in ("AN", "an ", "ein", ""):
            with self.subTest(stand=stand), kern.transaktion() as db:
                db.execute("INSERT INTO messakteur_schalter (id, befugnis, stand, grund, mensch, ts) VALUES (?, ?, ?, 'g', 'gruender', ?)",
                           (f"MAS-9{len(stand)}{stand.strip()}", messakteur.ZWECK, stand, kern.jetzt_iso()))
            self.assertIsNone(self.schalter(messakteur.ZWECK))

    def test_s722_einschalten_ueber_die_cli_im_eigenen_terminal(self):
        with self.als(None):
            code, text = self.firma("messakteur", "schalten", "kriterium_nachtragen", "an", "--grund", GRUND, "--mensch", "gruender")
        self.assertEqual(code, 0, text)
        self.assertIsNotNone(self.schalter(messakteur.KRITERIUM))
        with self.als(None):
            self.assertEqual(self.firma("messakteur", "schalten", "kriterium_nachtragen", "aus", "--grund", "Befund", "--mensch", "gruender")[0], 0)
            self.assertEqual(self.firma("messakteur", "schalten", "kriterium_nachtragen", "--grund", "g", "--mensch", "gruender"), (2, "REFUSED stand_noetig\n"))
        self.assertIsNone(self.schalter(messakteur.KRITERIUM))

    def test_s722_kein_agentenweg_setzt_den_schalter(self):
        """Weder der Weg des Architekten (Chat, Dauerauftrag, Vollmacht, auch an der CLI) noch ein Agent der Firma, die Stab-Sitzung, das Sparring oder ein Wert
        in der Konfiguration schalten ein oder aus: `nur_gruender_terminal`, vor jeder anderen Prüfung."""
        for aufruf in (messakteur.einschalten_mensch, messakteur.ausschalten_mensch):
            for befugnis in messakteur.BEFUGNISSE:
                for art in ("chat", "dauerauftrag", "vollmacht"):
                    with self.subTest(aufruf=aufruf.__name__, befugnis=befugnis, art=art), kern.im_kontext(architekt(art)):
                        self.assertEqual(self.nein(aufruf("gruender", befugnis, GRUND), "nur_gruender_terminal")["daten"]["weg"], "architektenweg")
                for agent in AGENTEN:
                    with self.subTest(aufruf=aufruf.__name__, befugnis=befugnis, agent=agent), self.als(agent):
                        self.assertEqual(self.nein(aufruf("gruender", befugnis, GRUND), "nur_gruender_terminal")["daten"]["weg"], "agent")
                with self.als_sitzung(STAB), mock.patch.dict(os.environ, {"COASE_SITZUNG": "s-722"}):
                    self.assertEqual(self.nein(aufruf("gruender", befugnis, GRUND), "nur_gruender_terminal")["daten"]["weg"], "sitzung")
                with self.als(None):
                    self.nein(aufruf("sparring", befugnis, GRUND), "nur_gruender_terminal")
        with self.architekt_sitzung():
            code, text = self.firma("messakteur", "schalten", "ziel_akteur", "an", "--grund", GRUND, "--mensch", "gruender", *self.chat())
        self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
        kern.konfiguration_setzen(messakteur_schalter="an", **{befugnis: "an" for befugnis in messakteur.BEFUGNISSE}, standard_messakteur_an=True)
        for befugnis in messakteur.BEFUGNISSE:
            self.assertIsNone(self.schalter(befugnis))
        self.assertEqual(self.wert("SELECT COUNT(*) FROM messakteur_schalter"), 0)
        self.assertEqual(self.decided("messakteur.einschalten"), [])


class S722Standard(Aufbau):
    """k1 (a), Z. 417 „Standard „Architekt“ in Zielkriterien (1.3)“, Z. 1448 „Standard-Messakteur ist der Architekt“: nur neue Zielkriterien."""

    def test_s722_standard_messakteur_architekt(self):
        schalter = self.ein(messakteur.STANDARD)
        ziel = self.ziel_entwurf()
        self.ok(self.setzen(ziel))
        k = self.kriterium(ziel)
        self.assertEqual((k["misst"], k["ort"], k["gesetzt_von"]), ("Architekt", "aussenschritt", STAB))
        eintrag = self.pruefe_eintrag("backlog.kriterium_setzen", agent=STAB)
        self.assertEqual((eintrag["daten"]["misst"], eintrag["daten"]["ort"], eintrag["daten"]["standard_messakteur"]), ("Architekt", "aussenschritt", schalter))

    def test_s722_standard_aus_bleibt_leer(self):
        """Aus bleibt aus: ohne Schalter bleibt `misst` leer wie bisher; ein ausgeschalteter Schalter ebenso. Bestehende Zielkriterien ändert der Schalter nie."""
        ziel = self.ziel_entwurf()
        self.ok(self.setzen(ziel))
        self.assertEqual(self.kriterium(ziel)["misst"], "")
        self.ein(messakteur.STANDARD)
        self.assertEqual(self.kriterium(ziel)["misst"], "", "keine Migration des Bestands")
        self.aus(messakteur.STANDARD)
        self.ok(self.setzen(ziel, "k2"))
        self.assertEqual(self.kriterium(ziel, "k2")["misst"], "")

    def test_s722_standard_nur_ziel_leer_und_nicht_mechanisch(self):
        """Eingeschaltet greift der Standard nur bei leerem `misst` und `ort`: Ein genannter Akteur bleibt; ohne Datenzeile des Architekten bleibt das Feld leer;
        an Feature und Story gilt er nie."""
        self.ein(messakteur.STANDARD)
        ziel = self.ziel_entwurf()
        self.ok(self.setzen(ziel, "k1", misst="Gruender"))
        self.assertEqual(self.kriterium(ziel, "k1")["misst"], "Gruender")
        with mock.patch.object(kern, "messakteure", return_value={}):
            self.ok(self.setzen(ziel, "k2"))
        self.assertEqual(self.kriterium(ziel, "k2")["misst"], "")
        with kern.lesen() as db:
            for ebene, misst, ort, pruefart in (("feature", "", "", "urteil"), ("story", "", "", "urteil"), ("ziel", "", "", "test"),
                                                ("ziel", "", "bericht", "urteil"), ("ziel", "T-PO", "", "urteil")):
                with self.subTest(ebene=ebene, misst=misst, ort=ort, pruefart=pruefart):
                    self.assertEqual(messakteur.standard(db, ebene, misst, ort, pruefart), (misst, ""))

    def test_s722_standard_widerruf(self):
        """Widerruf: einschalten, der Standard greift; der Gründer schaltet aus, das nächste Zielkriterium bleibt ohne Messakteur."""
        self.ein(messakteur.STANDARD)
        ziel = self.ziel_entwurf()
        self.ok(self.setzen(ziel, "k1"))
        self.assertEqual(self.kriterium(ziel, "k1")["misst"], "Architekt")
        self.aus(messakteur.STANDARD)
        self.ok(self.setzen(ziel, "k2"))
        self.assertEqual(self.kriterium(ziel, "k2")["misst"], "")


class S722ZielAkteur(Aufbau):
    """k1 (b), Z. 418 „Das Verb `ziel akteur` ändert nur den Akteur, ohne das Ziel anzuhalten (3.3, OPL-44).“"""

    def setUp(self):
        super().setUp()
        self.ziel = self.ziel_bereit()

    def test_s722_ziel_akteur_aendert_nur_den_akteur(self):
        """Der Architekt stellt den Messakteur auf sich: neue Fassung, nur `misst` und `ort` anders, der Wortlaut byte-gleich; Ziel und Planung behalten ihren
        Status, keine Nachplanung, der Plan-Hash zeigt die Änderung."""
        p = self.planung_offen()
        with kern.lesen() as db:
            hash_vorher = planung.plan_hash(db, p)["sha256"]
        alt = self.kriterium(self.ziel)
        planung_vorher = self.planung_von(self.ziel)
        schalter = self.ein(messakteur.ZIEL_AKTEUR)
        daten = self.ok(self.akteur(self.ziel, "Architekt"))
        neu = self.kriterium(self.ziel)
        self.assertEqual((neu["version"], neu["misst"], neu["ort"], neu["gesetzt_von"]), (alt["version"] + 1, "Architekt", "aussenschritt", ARCHITEKT))
        self.assertEqual({f: neu[f] for f in FELDER_GLEICH}, {f: alt[f] for f in FELDER_GLEICH}, "der Wortlaut bleibt byte-gleich")
        self.assertEqual((daten["status"], daten["schalter"], daten["version"]), ("bereit", schalter, neu["version"]))
        self.assertEqual(self.wert("SELECT status FROM eintraege WHERE id = ?", self.ziel), "bereit")
        nachher = self.planung_von(self.ziel)
        self.assertEqual((nachher["id"], nachher["status"]), (planung_vorher["id"], planung_vorher["status"]), "das Ziel wird nicht angehalten")
        self.assertEqual(self.wert("SELECT COUNT(*) FROM planung_ziele_verlauf WHERE ziel = ?", self.ziel), 0, "keine Nachplanung")
        with kern.lesen() as db:
            self.assertNotEqual(planung.plan_hash(db, p)["sha256"], hash_vorher)
        eintrag = self.pruefe_eintrag("messakteur.ziel_akteur")
        self.assertEqual((eintrag["fuer"], eintrag["daten"]["misst_alt"], eintrag["daten"]["misst"], eintrag["daten"]["id"], eintrag["daten"]["schalter"]),
                         ("mensch:gruender", "", "Architekt", self.ziel, schalter))

    def test_s722_ziel_akteur_aus_bleibt_aus(self):
        """Aus bleibt aus: ohne Schalter verweigert `ziel_akteur_aus`, das Kriterium bleibt in Fassung 1."""
        self.nein(self.akteur(self.ziel, "Architekt"), "ziel_akteur_aus")
        self.ein(messakteur.STANDARD)
        self.nein(self.akteur(self.ziel, "Architekt"), "ziel_akteur_aus")
        self.assertEqual(self.kriterium(self.ziel)["version"], 1)

    def test_s722_negativ_von_und_zu_gruender(self):
        """Weg von Gruender und hin zu Gruender stellt der Architekt nie um (Z. 412); der Gründer selbst schon, ohne Schalter."""
        self.ein(messakteur.ZIEL_AKTEUR)
        for misst in ("Gruender", "Gruender"):
            with self.subTest(misst=misst):
                self.nein(self.akteur(self.ziel, misst), "misst_gruender_nur_gruender")
        self.ok(self.gruender(self.ziel, "Gruender"))
        self.assertEqual(self.kriterium(self.ziel)["misst"], "Gruender")
        self.nein(self.akteur(self.ziel, "Architekt"), "misst_gruender_nur_gruender")
        self.assertEqual(self.kriterium(self.ziel)["misst"], "Gruender")

    def test_s722_negativ_ohne_datenzeile_und_stab(self):
        """Nur Werte mit Zeile in `platforms.messakteure`; der Stab hat keine und misst nie."""
        self.ein(messakteur.ZIEL_AKTEUR)
        for misst in ("Stab", "stabs-agent", "Jemand"):
            with self.subTest(misst=misst):
                self.nein(self.akteur(self.ziel, misst), "misst_unbekannt")
        ohne = {w: z for w, z in kern.messakteure().items() if w != "T-AM"}
        with mock.patch.object(kern, "messakteure", return_value=ohne):
            self.nein(self.akteur(self.ziel, "T-AM"), "messakteur_ohne_datenzeile")
        self.nein(self.akteur(self.ziel, " "), "pflichtfeld_leer:misst")
        self.nein(self.akteur(self.ziel, "Plattform"), "ort_unpassend")
        self.assertEqual(self.kriterium(self.ziel)["version"], 1)

    def test_s722_negativ_zustand_des_ziels(self):
        """Offene Zielfreigabe (Klasse A), ein Ziel am Ende, ein anderer Eintrag, ein unbekanntes Kriterium und keine Änderung verweigern."""
        self.ein(messakteur.ZIEL_AKTEUR)
        self.nein(self.akteur(self.ziel, "Architekt", schluessel="k9"), "kriterium_unbekannt")
        self.nein(self.akteur("Z-99", "Architekt"), "eintrag_unbekannt")
        entwurf = self.ziel_entwurf()
        self.ok(self.setzen(entwurf))
        with kern.transaktion() as db:
            db.execute("INSERT INTO freigaben (id, art, gegenstand, was, warum, risiko, rollback, nachweis, von, status, mensch, grund, vorher, erstellt, entschieden) "
                       "VALUES ('F-722', 'ziel', ?, 'w', 'w', 'r', 'r', 'n', 'stabs-agent', 'offen', '', '', '{}', ?, '')",
                       (json.dumps({"eintrag": entwurf}), kern.jetzt_iso()))
        self.nein(self.akteur(entwurf, "Architekt"), "ziel_liegt_zur_freigabe")
        self.ok(self.akteur(self.ziel, "Architekt"))
        self.nein(self.akteur(self.ziel, "Architekt"), "keine_aenderung")
        for status in ("abgenommen", "verworfen"):
            with self.subTest(status=status):
                with kern.transaktion() as db:
                    db.execute("UPDATE eintraege SET status = ? WHERE id = ?", (status, self.ziel))
                self.nein(self.akteur(self.ziel, "T-PO"), "status_falsch")
        self.assertEqual(self.kriterium(self.ziel)["misst"], "Architekt")

    def test_s722_negativ_andere_wege(self):
        """Kein Dauerauftrag und keine Vollmacht tragen das Verb; kein Agent der Firma, keine Stab-Sitzung; das Sparring stellt nicht um."""
        self.ein(messakteur.ZIEL_AKTEUR)
        for art in ("dauerauftrag", "vollmacht"):
            with self.subTest(art=art):
                self.nein(self.akteur(self.ziel, "Architekt", weg=art), "grundlage_unzulaessig")
        for agent in AGENTEN:
            with self.subTest(agent=agent), self.als(agent):
                self.nein(messakteur.ziel_akteur_mensch("gruender", self.ziel, "k1", "Architekt"), "nur_mensch_im_eigenen_terminal")
        with self.als_sitzung(STAB), mock.patch.dict(os.environ, {"COASE_SITZUNG": "s-722"}):
            self.nein(messakteur.ziel_akteur_mensch("gruender", self.ziel, "k1", "Architekt"), "nur_mensch_im_eigenen_terminal")
        self.nein(self.gruender(self.ziel, "Architekt", mensch="sparring"), "nur_gruender")
        self.assertEqual(self.kriterium(self.ziel)["version"], 1)

    def test_s722_gruender_ohne_schalter(self):
        """Der Gründer im eigenen Terminal ist nie eingeschränkt: ohne Schalter, auch über die CLI, und auch von Gruender weg."""
        self.ok(self.gruender(self.ziel, "Gruender"))
        eintrag = self.pruefe_eintrag("messakteur.ziel_akteur", agent="mensch:gruender")
        self.assertNotIn("schalter", eintrag["daten"])
        with self.als(None):
            code, text = self.firma("ziel", "akteur", self.ziel, "--schluessel", "k1", "--misst", "Architekt", "--mensch", "gruender")
        self.assertEqual(code, 0, text)
        self.assertEqual((self.kriterium(self.ziel)["misst"], self.kriterium(self.ziel)["version"]), ("Architekt", 3))
        self.assertIsNone(self.schalter(messakteur.ZIEL_AKTEUR))

    def test_s722_ziel_akteur_ueber_die_cli_des_architekten(self):
        """Der Weg des Architekten an der CLI: `--als architekt` mit Gruenders Wort im Chat; ein Dauerauftrag trägt das Verb nicht."""
        self.ein(messakteur.ZIEL_AKTEUR)
        with self.architekt_sitzung():
            code, text = self.firma("ziel", "akteur", self.ziel, "--schluessel", "k1", "--misst", "Architekt", "--mensch", "gruender", *self.chat())
        self.assertEqual(code, 0, text)
        self.assertEqual(self.kriterium(self.ziel)["misst"], "Architekt")
        self.assertEqual(self.letzter("messakteur.ziel_akteur")["agent"], ARCHITEKT)
        with self.architekt_sitzung():
            code, text = self.firma("ziel", "akteur", self.ziel, "--schluessel", "k1", "--misst", "T-PO", "--mensch", "gruender", "--als", "architekt",
                                    "--dauerauftrag", "DA-1")
        self.assertNotEqual(code, 0, text)
        self.assertTrue(text.startswith("REFUSED"), text)
        self.assertEqual(self.kriterium(self.ziel)["misst"], "Architekt")

    def test_s722_ziel_akteur_widerruf(self):
        """Widerrufstest (k11-33 Nr. 23): einschalten, das Verb wirkt; der Gründer schaltet ziel_akteur aus, jeder weitere ziel akteur des Architekten
        verweigert mit Grund."""
        self.ein(messakteur.ZIEL_AKTEUR)
        self.ok(self.akteur(self.ziel, "Architekt"))
        self.aus(messakteur.ZIEL_AKTEUR)
        self.assertEqual(self.nein(self.akteur(self.ziel, "T-PO"), "ziel_akteur_aus")["daten"]["befugnis"], "ziel_akteur")
        self.assertEqual(self.kriterium(self.ziel)["misst"], "Architekt")


class S722Kriterium(Aufbau):
    """k1 (c), Z. 419 „Das Feld `kriterium` ist nachträglich setzbar“, Z. 1449 „Feld kriterium nachträglich“: am bestehenden Außenschritt."""

    def setUp(self):
        super().setUp()
        self.ziel = self.ziel_bereit()
        self.misst_setzen(self.ziel, "Architekt")
        self.schritt_id = self.messschritt(self.ziel)

    def nachtragen(self, kennung=None, kriterium=None, weg="chat"):
        with kern.im_kontext(architekt(weg)):
            return messakteur.kriterium_nachtragen_architekt(kennung or self.schritt_id, f"{self.ziel}:k1" if kriterium is None else kriterium)

    def test_s722_kriterium_nachtraeglich(self):
        schalter = self.ein(messakteur.KRITERIUM)
        self.assertEqual(self.schritt(self.schritt_id)["kriterium"], "")
        daten = self.ok(self.nachtragen())
        self.assertEqual((daten["kriterium"], daten["schalter"]), (f"{self.ziel}:k1", schalter))
        zeile = self.schritt(self.schritt_id)
        self.assertEqual((zeile["kriterium"], zeile["status"], zeile["zweck"]), (f"{self.ziel}:k1", "anfrage", "Sichtbarkeit der Seite messen"))
        eintrag = self.pruefe_eintrag("messakteur.kriterium_nachtragen")
        self.assertEqual((eintrag["daten"]["id"], eintrag["daten"]["kriterium"], eintrag["daten"]["schalter"]), (self.schritt_id, f"{self.ziel}:k1", schalter))

    def test_s722_kriterium_aus_bleibt_aus(self):
        self.nein(self.nachtragen(), "kriterium_nachtragen_aus")
        self.ein(messakteur.ZIEL_AKTEUR)
        self.nein(self.nachtragen(), "kriterium_nachtragen_aus")
        self.assertEqual(self.schritt(self.schritt_id)["kriterium"], "")

    def test_s722_negativ_dieselben_pruefungen_wie_beim_anlegen(self):
        self.ein(messakteur.KRITERIUM)
        self.nein(self.nachtragen(kriterium=" "), "pflichtfeld_leer:kriterium")
        self.nein(self.nachtragen(kriterium=f"{self.ziel}:k9"), "kriterium_unbekannt")
        self.nein(self.nachtragen(kennung="AS-99"), "aussenschritt_unbekannt")
        werkzeug = self.messschritt(self.ziel, art="werkzeug", zweck="Werkzeug bedienen")
        self.nein(self.nachtragen(kennung=werkzeug), "kriterium_nur_messung")
        anderes = self.ziel_bereit()
        self.misst_setzen(anderes, "Architekt")
        self.nein(self.nachtragen(kriterium=f"{anderes}:k1"), "kriterium_ausserhalb_bezug")
        self.misst_setzen(self.ziel, "T-PO", "abnahmenotiz")
        self.nein(self.nachtragen(), "kriterium_misst_anderer")
        self.assertEqual(self.schritt(self.schritt_id)["kriterium"], "")
        self.misst_setzen(self.ziel, "Architekt")
        self.ok(self.nachtragen())
        self.nein(self.nachtragen(), "kriterium_schon_gesetzt")
        zweiter = self.messschritt(self.ziel, zweck="Zweite Messung")
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET status = 'abgelehnt' WHERE id = ?", (zweiter,))
        self.nein(self.nachtragen(kennung=zweiter), "status_falsch")
        self.assertEqual(self.schritt(zweiter)["kriterium"], "")

    def test_s722_negativ_andere_wege(self):
        self.ein(messakteur.KRITERIUM)
        for art in ("dauerauftrag", "vollmacht"):
            with self.subTest(art=art):
                self.nein(self.nachtragen(weg=art), "grundlage_unzulaessig")
        with self.als(None):
            self.nein(messakteur.kriterium_nachtragen_architekt(self.schritt_id, f"{self.ziel}:k1"), "nur_architekt")
        for agent in AGENTEN:
            with self.subTest(agent=agent), self.als(agent):
                self.nein(messakteur.kriterium_nachtragen_architekt(self.schritt_id, f"{self.ziel}:k1"), "nur_mensch_im_eigenen_terminal")
        self.assertEqual(self.schritt(self.schritt_id)["kriterium"], "")

    def test_s722_kriterium_ueber_die_cli_des_architekten(self):
        self.ein(messakteur.KRITERIUM)
        with self.architekt_sitzung():
            code, text = self.firma("aussen", "kriterium-nachtragen", self.schritt_id, "--kriterium", f"{self.ziel}:k1", "--mensch", "gruender", *self.chat())
        self.assertEqual(code, 0, text)
        self.assertEqual(self.schritt(self.schritt_id)["kriterium"], f"{self.ziel}:k1")

    def test_s722_kriterium_widerruf(self):
        """Widerrufstest: einschalten, das Nachtragen wirkt; der Gründer schaltet aus, am nächsten Schritt verweigert es."""
        self.ein(messakteur.KRITERIUM)
        self.ok(self.nachtragen())
        self.aus(messakteur.KRITERIUM)
        zweiter = self.messschritt(self.ziel, zweck="Zweite Messung")
        self.nein(self.nachtragen(kennung=zweiter), "kriterium_nachtragen_aus")
        self.assertEqual(self.schritt(zweiter)["kriterium"], "")


class S722Zweck(Aufbau):
    """k1 (d), Z. 419 „Zwecke sind bei einem Impuls überarbeitbar (Lücke 7.2).“ Lesart L-d (Entscheidung E1 des Gründers)."""

    ALT = "Sichtbarkeit der Seite messen"
    NEU = "Sichtbarkeit der neuen Startseite messen"

    def setUp(self):
        super().setUp()
        self.ziel = self.ziel_bereit()
        self.p = self.planung_offen()
        self.schritt_id = self.messschritt(self.ziel, art="werkzeug", zweck=self.ALT)
        self.impuls = self.impuls_anlegen(self.p)

    def impuls_anlegen(self, planung_id):
        with kern.transaktion() as db:
            return planung.impuls(db, planung_id, "Der Schnitt passt nicht mehr", "mensch:gruender", "schnitt")

    def zweck(self, kennung=None, zweck=None, impuls=None, weg="chat"):
        with kern.im_kontext(architekt(weg)):
            return messakteur.zweck_ueberarbeiten_architekt(kennung or self.schritt_id, self.NEU if zweck is None else zweck,
                                                            self.impuls if impuls is None else impuls)

    def test_s722_zweck_bei_impuls(self):
        schalter = self.ein(messakteur.ZWECK)
        daten = self.ok(self.zweck())
        self.assertEqual((daten["impuls"], daten["schalter"]), (self.impuls, schalter))
        zeile = self.schritt(self.schritt_id)
        self.assertEqual((zeile["zweck"], zeile["status"]), (self.NEU, "anfrage"))
        with kern.lesen() as db:
            aenderung = dict(db.execute("SELECT * FROM aussen_zweck_aenderungen WHERE id = ?", (daten["aenderung"],)).fetchone())
        self.assertEqual((aenderung["aussenschritt"], aenderung["impuls"], aenderung["vorher"], aenderung["nachher"], aenderung["von"]),
                         (self.schritt_id, self.impuls, self.ALT, self.NEU, ARCHITEKT))
        eintrag = self.pruefe_eintrag("messakteur.zweck_ueberarbeiten")
        self.assertEqual((eintrag["daten"]["impuls"], eintrag["daten"]["planung"], eintrag["daten"]["schalter"]), (self.impuls, self.p, schalter))
        self.assertEqual(eintrag["daten"]["zweck_sha256"], {"vorher": messakteur._sha256(self.ALT), "nachher": messakteur._sha256(self.NEU)})
        self.assertNotIn(self.ALT, json.dumps(eintrag["daten"], ensure_ascii=False))
        self.assertNotIn(self.NEU, json.dumps(eintrag["daten"], ensure_ascii=False))

    def test_s722_zweck_aus_bleibt_aus(self):
        self.nein(self.zweck(), "zweck_impuls_aus")
        self.ein(messakteur.KRITERIUM)
        self.nein(self.zweck(), "zweck_impuls_aus")
        self.assertEqual(self.schritt(self.schritt_id)["zweck"], self.ALT)

    def test_s722_negativ_lesart_l_d(self):
        """Nur ein nicht begonnener Schritt, nur mit einem Impuls der Planung des Bezugs, nie ein go-Schritt, nie ein Duplikat."""
        self.ein(messakteur.ZWECK)
        self.nein(self.zweck(impuls=" "), "pflichtfeld_leer:impuls")
        self.nein(self.zweck(zweck=" "), "pflichtfeld_leer:zweck")
        self.nein(self.zweck(zweck="x" * (aussen.TEXT_MAX + 1)), "text_zu_lang:zweck")
        self.nein(self.zweck(impuls="IM-99"), "impuls_unbekannt")
        with kern.transaktion() as db:
            db.execute("INSERT INTO planung_impulse (id, planung, art, grund, von, freigabe, staende, ts, antrag) "
                       "VALUES ('IM-990', 'PL-990', 'schnitt', 'g', 'mensch:gruender', NULL, '{}', ?, NULL)", (kern.jetzt_iso(),))
        self.nein(self.zweck(impuls="IM-990"), "impuls_andere_planung")
        self.nein(self.zweck(zweck=self.ALT), "keine_aenderung")
        anderer = self.messschritt(self.ziel, art="werkzeug", zweck=self.NEU)
        self.nein(self.zweck(), "duplikat")
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET status = 'abgelehnt' WHERE id = ?", (anderer,))
        ohne_planung = self.ziel_bereit()
        fremd = self.messschritt(ohne_planung, art="werkzeug")
        self.nein(self.zweck(kennung=fremd), "bezug_ohne_planung")
        go = self.messschritt(self.ziel, art="werkzeug", zweck="Wird zum go-Schritt")
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET art = 'go' WHERE id = ?", (go,))
        self.nein(self.zweck(kennung=go), "zweck_nicht_go")
        with self.als(None):
            self.ok(aussen.beginnen_mensch("gruender", self.schritt_id))
        self.nein(self.zweck(), "status_falsch")
        self.assertEqual(self.schritt(self.schritt_id)["zweck"], self.ALT)
        self.assertEqual(self.wert("SELECT COUNT(*) FROM aussen_zweck_aenderungen"), 0)

    def test_s722_negativ_andere_wege(self):
        self.ein(messakteur.ZWECK)
        for art in ("dauerauftrag", "vollmacht"):
            with self.subTest(art=art):
                self.nein(self.zweck(weg=art), "grundlage_unzulaessig")
        with self.als(None):
            self.nein(messakteur.zweck_ueberarbeiten_architekt(self.schritt_id, self.NEU, self.impuls), "nur_architekt")
        for agent in AGENTEN:
            with self.subTest(agent=agent), self.als(agent):
                self.nein(messakteur.zweck_ueberarbeiten_architekt(self.schritt_id, self.NEU, self.impuls), "nur_mensch_im_eigenen_terminal")
        self.assertEqual(self.schritt(self.schritt_id)["zweck"], self.ALT)

    def test_s722_zweck_ueber_die_cli_des_architekten(self):
        self.ein(messakteur.ZWECK)
        with self.architekt_sitzung():
            code, text = self.firma("aussen", "zweck", self.schritt_id, "--zweck", self.NEU, "--impuls", self.impuls, "--mensch", "gruender", *self.chat())
        self.assertEqual(code, 0, text)
        self.assertEqual(self.schritt(self.schritt_id)["zweck"], self.NEU)

    def test_s722_zweck_widerruf(self):
        """Widerrufstest: einschalten, das Überarbeiten wirkt; der Gründer schaltet aus, ein weiteres verweigert."""
        self.ein(messakteur.ZWECK)
        self.ok(self.zweck())
        self.aus(messakteur.ZWECK)
        self.nein(self.zweck(zweck="Noch ein Zweck"), "zweck_impuls_aus")
        self.assertEqual(self.schritt(self.schritt_id)["zweck"], self.NEU)

    def freigabe(self, kennung, art="budget", status="erteilt"):
        with kern.transaktion() as db:
            db.execute("INSERT INTO freigaben (id, art, gegenstand, was, warum, risiko, rollback, nachweis, von, status, mensch, grund, vorher, erstellt, entschieden) "
                       "VALUES (?, ?, '{}', 'w', 'w', 'r', 'r', 'n', 'stabs-agent', ?, 'gruender', '', '{}', ?, '')", (kennung, art, status, kern.jetzt_iso()))

    def test_s722_befund_zweck_behaelt_freigabe_kennung(self):
        """Befund 3: Nennt der Zweck eine Freigabe A-n, ist sie Grundlage der Mandatsprüfung des Architekten (`aussen._mandat_pruefen`). Der Architekt nimmt
        sie nicht heraus (`freigabe_kennung_entfernt`), der Zweck bleibt; behält der neue Zweck sie, geht es. Danach verweigert sein Beginnen weiter."""
        self.freigabe("A-7722")
        mit = self.messschritt(self.ziel, art="werkzeug", zweck="Abgleich laut A-7722")
        self.ein(messakteur.ZWECK)
        self.assertEqual(self.nein(self.zweck(kennung=mit, zweck="Abgleich"), "freigabe_kennung_entfernt")["daten"]["freigaben"], ["A-7722"])
        self.assertEqual(self.schritt(mit)["zweck"], "Abgleich laut A-7722")
        self.assertEqual(self.wert("SELECT COUNT(*) FROM aussen_zweck_aenderungen"), 0)
        self.ok(self.zweck(kennung=mit, zweck="Abgleich der Zahlen laut A-7722"))
        with kern.lesen() as db:
            pruefen = kern.antwortet(lambda: aussen._mandat_pruefen(db, db.execute("SELECT * FROM aussenschritte WHERE id = ?", (mit,)).fetchone(), "aussen.beginnen"))
            self.assertEqual(self.nein(pruefen(), "ausserhalb_mandat")["daten"]["freigabe"], "A-7722")

    def test_s722_befund_zweck_nur_ohne_wirkung(self):
        """Befund 3: Die Anweisung eines Schritts mit Wirkung nach außen (zahlung, kundenkontakt, veroeffentlichung, merge, auch leer im Bestand) schreibt der
        Architekt nicht um (`zweck_mit_wirkung`)."""
        self.ein(messakteur.ZWECK)
        for wirkung in (*aussen.WIRKUNGEN[1:], ""):
            with self.subTest(wirkung=wirkung):
                with kern.transaktion() as db:
                    db.execute("UPDATE aussenschritte SET wirkung = ? WHERE id = ?", (wirkung, self.schritt_id))
                self.assertEqual(self.nein(self.zweck(), "zweck_mit_wirkung")["daten"]["wirkung"], wirkung)
        self.assertEqual(self.schritt(self.schritt_id)["zweck"], self.ALT)
        self.assertEqual(self.wert("SELECT COUNT(*) FROM aussen_zweck_aenderungen"), 0)

    def test_s722_befund_impuls_geschlossen(self):
        """Befund 4: Der nächste Antrag schließt einen Impuls (`planung.beantragt`, `antrag` gesetzt). Ein geschlossener Impuls trägt keine Zweckänderung
        mehr (`impuls_geschlossen`), auch nicht an einem später angelegten Schritt."""
        self.ein(messakteur.ZWECK)
        with kern.transaktion() as db:
            db.execute("UPDATE planung_impulse SET antrag = 'A-9' WHERE id = ?", (self.impuls,))
        spaeter = self.messschritt(self.ziel, art="werkzeug", zweck="Später angelegt")
        for kennung in (self.schritt_id, spaeter):
            with self.subTest(kennung=kennung):
                daten = self.nein(self.zweck(kennung=kennung), "impuls_geschlossen")["daten"]
                self.assertEqual((daten["impuls"], daten["antrag"]), (self.impuls, "A-9"))
        self.assertEqual((self.schritt(self.schritt_id)["zweck"], self.schritt(spaeter)["zweck"]), (self.ALT, "Später angelegt"))
        self.assertEqual(self.wert("SELECT COUNT(*) FROM aussen_zweck_aenderungen"), 0)


class S722Befund(Aufbau):
    """Befunde 1 und 2 der unabhängigen Prüfung zu `ziel akteur`."""

    def test_s722_befund_ziel_akteur_teil_eingefroren(self):
        """Befund 1 (S-546): Teilfreigabe mit k1 frei, Antrag abgelehnt, das Ziel bleibt Entwurf ohne offene Zielfreigabe. `ziel akteur` legt keine neue
        Fassung des eingefrorenen Teils an (`teil_eingefroren`, wie `kriterium_setzen`), weder der Architekt noch der Gründer."""
        ziel = self.ziel_entwurf()
        self.ok(self.setzen(ziel))
        with kern.transaktion() as db:
            db.execute("INSERT INTO ziel_teilfreigaben (ziel, schluessel, teil_sha256, art, grund, nummer, freigabe, von, ts, verbraucht) "
                       "VALUES (?, 'k1', ?, 'frei', '', 1, 'A-7723', 'mensch:gruender', ?, '')", (ziel, "0" * 64, kern.jetzt_iso()))
        self.ein(messakteur.ZIEL_AKTEUR)
        self.assertEqual(self.nein(self.akteur(ziel, "Architekt"), "teil_eingefroren")["daten"]["schluessel"], "k1")
        self.nein(self.gruender(ziel, "T-PO"), "teil_eingefroren")
        self.nein(self.setzen(ziel), "teil_eingefroren")
        self.assertEqual((self.kriterium(ziel)["version"], self.kriterium(ziel)["misst"]), (1, ""))
        self.assertEqual(self.decided("messakteur.ziel_akteur"), [])

    def test_s722_befund_ziel_akteur_ergebnis_vorhanden(self):
        """Befund 2: Trägt die aktuelle Fassung ein Ergebnis, fiele es mit der neuen Fassung auf offen (`ergebnisse_aktuell`). Der Architekt stellt dann nicht
        um (`ergebnis_vorhanden`), das nicht_erfuellt bleibt, und er kann das Kriterium danach nicht selbst messen. Der Gründer darf, der Nachweis nennt das
        Ergebnis der alten Fassung."""
        ziel = self.ziel_bereit()
        self.misst_setzen(ziel, "T-AM", backlog.MESSORTE["T-AM"])
        with kern.transaktion() as db:
            kennung = ergebnisse.ergebnis_schreiben(db, ziel, "k1", "nicht_erfuellt", "messung", "Messung des T-AM", "a1-am")["id"]
        self.ein(messakteur.ZIEL_AKTEUR)
        self.assertEqual(self.nein(self.akteur(ziel, "Architekt"), "ergebnis_vorhanden")["daten"]["ergebnis"], kennung)
        with kern.lesen() as db:
            stand = ergebnisse.ergebnisse_aktuell(db, ziel)["k1"]
        self.assertEqual((stand["version"], stand["status"], stand["ergebnis"]), (1, "nicht_erfuellt", kennung))
        self.assertEqual(self.kriterium(ziel)["misst"], "T-AM")
        self.ok(self.gruender(ziel, "Architekt"))
        eintrag = self.pruefe_eintrag("messakteur.ziel_akteur", agent="mensch:gruender")
        self.assertEqual(eintrag["daten"]["ergebnis_alt"], kennung)

    def test_s722_befund_ziel_akteur_misst_gruender_im_text(self):
        """Nachbesserung Befund 1: „misst Gruender“ bestimmt die Plattform aus Feld ODER Text (`kern.misst_aussen`, Gruender gewinnt). Nennt nur der Text Gruender, stellt
        der Architekt das Feld trotzdem nicht um (`misst_gruender_nur_gruender`), das Kriterium bleibt in Fassung 1; der Gründer darf."""
        ziel = self.ziel_bereit()
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET messbar = 'Muss: Umsatz > 0, misst Gruender', misst = '', ort = '' WHERE eintrag = ? AND schluessel = 'k1'", (ziel,))
        self.ein(messakteur.ZIEL_AKTEUR)
        for misst in ("Architekt", "T-PO"):
            with self.subTest(misst=misst):
                daten = self.nein(self.akteur(ziel, misst), "misst_gruender_nur_gruender")["daten"]
                self.assertEqual((daten["misst_alt"], daten["misst_aussen"]), ("", "Gruender"))
        self.assertEqual((self.kriterium(ziel)["version"], self.kriterium(ziel)["misst"]), (1, ""))
        self.assertEqual(self.decided("messakteur.ziel_akteur"), [])
        self.ok(self.gruender(ziel, "Architekt"))
        self.assertEqual(self.kriterium(ziel)["version"], 2)

    def test_s722_befund_kriterium_nachtragen_paket_ausgeschlossen(self):
        """Nachbesserung Befund 2 (RN-5): Ein schon begonnener Messschritt mit Paket bekommt kein Kriterium, dessen Text die Datei im Paket ausschließt
        (`paket_ausgeschlossen`, wie beim Anlegen); ohne Treffer geht es, die Kette nennt die Ausschlüsse."""
        ziel = self.ziel_bereit()
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET messbar = 'Muss: Umsatz > 0. Paket ohne: [daten/]', misst = 'Architekt', ort = 'aussenschritt' "
                       "WHERE eintrag = ? AND schluessel = 'k1'", (ziel,))
        kern.konfiguration_setzen(paket_ausschluesse_ab="2020-01-01T00:00:00+00:00")
        schritt = self.messschritt(ziel)
        dateien = [{"datei": "daten/x.csv", "bytes": 1, "sha256": "0" * 64}]
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET paket = 'werkstatt/S-9/organisation', paket_dateien = ?, paket_sha256 = ?, status = 'in_arbeit' WHERE id = ?",
                       (json.dumps(dateien), "1" * 64, schritt))
        self.ein(messakteur.KRITERIUM)
        with kern.im_kontext(architekt("chat")):
            daten = self.nein(messakteur.kriterium_nachtragen_architekt(schritt, f"{ziel}:k1"), "paket_ausgeschlossen")["daten"]
        self.assertEqual((daten["kriterium"], daten["dateien"]), (f"{ziel}:k1", ["daten/x.csv"]))
        self.assertEqual(self.schritt(schritt)["kriterium"], "")
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET paket_dateien = ? WHERE id = ?", (json.dumps([{"datei": "bericht.md", "bytes": 1, "sha256": "0" * 64}]), schritt))
        with kern.im_kontext(architekt("chat")):
            self.ok(messakteur.kriterium_nachtragen_architekt(schritt, f"{ziel}:k1"))
        self.assertEqual(self.schritt(schritt)["kriterium"], f"{ziel}:k1")
        self.assertEqual(self.pruefe_eintrag("messakteur.kriterium_nachtragen")["daten"]["paket_ausschluesse"], {f"{ziel}:k1": ["daten/"]})

    def test_s722_befund_schalter_ohne_terminal(self):
        """Nachbesserung Befund 3 (PRÜF-REGELN Nr. 1, CLI ohne Terminalbindung): Ein Prozess ohne Agentenumgebung und ohne Terminal (Skript, Takt, Hook) schaltet
        keine Befugnis, auch mit --mensch gruender: `nur_gruender_terminal` mit weg kein_terminal, vor jeder anderen Prüfung; kein Schalter, kein DECIDED."""
        for aufruf in (messakteur.einschalten_mensch, messakteur.ausschalten_mensch):
            for befugnis in messakteur.BEFUGNISSE:
                with self.subTest(aufruf=aufruf.__name__, befugnis=befugnis), self.als(None):
                    marke = kern._TESTNAHT.set({"terminal": False})
                    try:
                        daten = self.nein(aufruf("gruender", befugnis, GRUND), "nur_gruender_terminal")["daten"]
                    finally:
                        kern._TESTNAHT.reset(marke)
                    self.assertEqual(daten["weg"], "kein_terminal")
        self.assertEqual(self.wert("SELECT COUNT(*) FROM messakteur_schalter"), 0)
        self.assertEqual(self.decided("messakteur.einschalten") + self.decided("messakteur.ausschalten"), [])
