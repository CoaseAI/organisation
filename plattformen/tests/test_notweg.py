"""VZ-1d (S-385): Notweg-Datei und Probe-Vorbereitung für das Einspielen von 0.18.1 (Z-37, F-122, Kriterium k3).
Je Handlung „nur Terminal“: REFUSED auf dem Architektenweg, DECIDED mit `weg = terminal` am Terminal (Testnaht `als(None)`); `einspielen` gelingt am Terminal;
jeder Probeaufruf der Probeliste liefert seinen erwarteten Grund und ändert nichts außer der Kettenzeile REFUSED. S-447: Auf dem Architektenweg zeigt jede
Probe stattdessen die Bindung mit ihrer Zeile. Testkatalog: plattformen/TESTKATALOG.md."""
import contextvars
import json
import shlex
from unittest import mock

import test_architektweg  # als Modul: Ein Import der Klasse WegTest ließe die Suite sie hier ein zweites Mal sammeln
from test_einspielen import EinspielenTest, Launchd
from test_handlung_weg import architekt, handlungen

import cli
import dauerauftrag
import freigabe
import handlung_weg
import kern

def _nur_terminal():
    return [z for z in handlung_weg.E16 if z["bindung"] == handlung_weg.NUR_TERMINAL]


class JedeHandlungNurTerminal(EinspielenTest):
    def test_architektenweg_verweigert_terminal_gelingt_mit_weg_terminal(self):
        """Je Zeile „nur Terminal“ und je Handlung: Chat und Dauerauftrag REFUSED `nur_gruender_terminal`; am Terminal geht sie durch und die Kette trägt `weg = terminal`."""
        zeilen = _nur_terminal()
        self.assertEqual(len(zeilen), 15)  # S-641: E16-14 ist nicht mehr „nur Terminal“; S-696: dazu E16-15a und E16-15b; S-1745: E16-21
        for z in zeilen:
            for handlung, art in handlungen(z):
                with self.subTest(zeile=z["id"], handlung=handlung, art=art):
                    for weg in ("chat", "dauerauftrag"):
                        with kern.im_kontext(architekt(weg)):
                            with self.assertRaises(kern.Verweigert) as r:
                                handlung_weg.architektenweg_pruefen(handlung, art)
                        self.assertEqual((r.exception.grund, r.exception.daten["zeile"]), ("nur_gruender_terminal", z["id"]))
                    with kern.im_kontext(kern.plattform_kontext("cli", herkunft="terminal")):
                        handlung_weg.architektenweg_pruefen(handlung, art)
                        kern.nachweis("test.nur_terminal", {"zeile": z["id"], "handlung": handlung})
                    self.assertEqual(self.letzter("test.nur_terminal")["wie"]["weg"], "terminal")

    def test_decided_am_terminal_speichert_weg(self):
        """Eine echte Handlung der Tabelle (ziel.anlegen, E16-05) und eine Freigabe: DECIDED, Weg terminal."""
        self.ziel_bereit()
        self.assertEqual((self.letzter("backlog.ziel_anlegen_mensch")["ergebnis"], self.letzter("backlog.ziel_anlegen_mensch")["wie"]["weg"]), ("DECIDED", "terminal"))
        with self.als("stabs-agent"):
            kennung = self.ok(freigabe.freigabe_anfragen("aktion", was="Was", warum="W", risiko="R", rollback="Z", nachweis="B"))["id"]
        with self.als(None):
            self.ok(freigabe.erteilen(kennung, "gruender"))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT weg FROM freigaben WHERE id = ?", (kennung,)).fetchone()["weg"], "terminal")


class EinspielenAmTerminal(EinspielenTest):
    def test_einspielen_gelingt_am_terminal(self):
        """`einspielen` (E16-09, nur Terminal) gelingt für Gruender im eigenen Terminal; Weg terminal in der Kette."""
        self.assertIn("einspielen", handlung_weg.CLI_NUR_TERMINAL)
        with self.launchd(Launchd(True, [111])) as d:
            daten = self.ok(self.einspielen(self.gut))
        self.assertEqual(d.arten(), ["bootout", "bootstrap"])
        self.assertEqual(daten["neu"], self.gut)
        eintrag = self.letzter("einspielen.einspielen")
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["wie"]["weg"]), ("DECIDED", "mensch:gruender", "terminal"))


class Probeliste(EinspielenTest):
    def _entschieden(self, art):
        with kern.transaktion() as db:
            db.execute("INSERT INTO freigaben (id, art, gegenstand, was, warum, risiko, rollback, nachweis, von, status, mensch, grund, vorher, erstellt, entschieden) "
                       "VALUES ('F-PROBE', ?, ?, 'w', 'w', 'r', 'r', 'n', 'stabs-agent', 'erteilt', 'gruender', '', '{}', ?, ?)",
                       (art, json.dumps({}), kern.jetzt_iso(), kern.jetzt_iso()))

    def _aufrufe(self):
        """Je Zeile der Probeliste der Aufruf, abgeleitet aus dem Befehl der Probe: derselbe Parser und dieselbe Funktion wie am Terminal (`./firma <befehl>`)."""
        def aufruf(probe):
            def ausfuehren():
                a = cli._parser().parse_args(shlex.split(probe["befehl"].replace("<F-n>", "F-PROBE")))
                with mock.patch.object(cli, "_ausgeben", side_effect=lambda antwort: antwort):
                    return a.funktion(a)
            return ausfuehren
        return {p["zeile"]: aufruf(p) for p in handlung_weg.PROBEN}

    def _stand(self):
        with kern.lesen() as db:
            tabellen = [z["name"] for z in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' AND name != 'nachweis_kopf' ORDER BY name")]
            return {t: [tuple(z) for z in db.execute(f'SELECT * FROM "{t}"')] for t in tabellen}

    def test_genau_eine_probe_je_zeile_nur_terminal(self):
        self.assertEqual(sorted(p["zeile"] for p in handlung_weg.PROBEN), sorted(z["id"] for z in _nur_terminal()))
        self.assertEqual(sorted(self._aufrufe()), sorted(p["zeile"] for p in handlung_weg.PROBEN))
        for p in handlung_weg.PROBEN:
            self.assertTrue(p["befehl"] and p["gegenstand"] and p["grund"], p["zeile"])

    def test_live_probe_decided_ist_genau_eine_freigabe_aktion_frei(self):
        self.assertEqual(handlung_weg.LIVE_PROBE_DECIDED, {"art": "aktion", "gegenstand": {"frei": True}, "anzahl": 1})
        self.assertNotIn(handlung_weg.LIVE_PROBE_DECIDED["art"], handlung_weg.ARTEN_NUR_TERMINAL)

    def _auf_dem_architektenweg(self, befehl, grundlage):
        """Der Befehl einer Probe über `cli.main`, wie in der Session des Architekten. Liefert (Exit, Antwort), wie die CLI sie ausgibt."""
        antworten = []

        def ausgeben(antwort):
            antworten.append(antwort)
            return 0 if antwort["status"] == "DECIDED" else 1

        argumente = shlex.split(befehl.replace("<F-n>", "F-PROBE"))
        with test_architektweg.WegTest.architekt_sitzung(self), mock.patch.object(cli, "_ausgeben", side_effect=ausgeben):
            code = contextvars.copy_context().run(cli.main, [*argumente, *grundlage])
        self.assertEqual(len(antworten), 1, befehl)
        return code, antworten[0]

    def test_jede_probe_auf_dem_architektenweg_zeigt_die_bindung_mit_zeile(self):
        """S-447 (N-9 Teil 2): Jede Probe mit gültiger Grundlage, je mit Chat-Klausel und Dauerauftrag: REFUSED `nur_gruender_terminal` mit der Zeile der Probe,
        nie ihr Zustandsgrund; außer der Kettenzeile REFUSED ändert sich nichts, kein launchctl. E16-07 trifft Z-1 als genehmigtes Ziel (Status `bereit`)."""
        self.assertEqual(self.ziel_bereit(), "Z-1")
        with kern.lesen() as db:
            self.assertEqual(tuple(db.execute("SELECT ebene, status FROM eintraege WHERE id = 'Z-1'").fetchone()), ("ziel", "bereit"))
        with self.als(None):
            handlungen_da = self.ok(dauerauftrag.erteilen_mensch("gruender", list(dauerauftrag.HANDLUNGEN)))["id"]
            # Die Proben E16-01, -02 und -04 erteilen eine Freigabe: Das trägt nur der Dauerauftrag „Planfreigabe bis Betrag“.
            planfreigabe_da = self.ok(dauerauftrag.erteilen_mensch("gruender", [dauerauftrag.PLANFREIGABE], einheit="A", hoechst_usd=100))["id"]
        art_je_zeile = {"E16-01": "ziel", "E16-02": "organisation", "E16-04": "budget"}
        for p in handlung_weg.PROBEN:
            da = planfreigabe_da if p["zeile"] in art_je_zeile else handlungen_da
            grundlagen = {"chat": ["--als", "architekt", "--chat-klausel", "Führ die Probe aus.", "--chat-zeit", kern.jetzt_iso(), "--chat-sitzung", "s-447"],
                          "dauerauftrag": ["--als", "architekt", "--dauerauftrag", da]}
            for weg, grundlage in grundlagen.items():
                with self.subTest(zeile=p["zeile"], weg=weg):
                    if p["zeile"] in art_je_zeile:
                        with kern.transaktion() as db:
                            db.execute("DELETE FROM freigaben WHERE id = 'F-PROBE'")
                        self._entschieden(art_je_zeile[p["zeile"]])
                    vorher, ab = self._stand(), len(self.kette())
                    with self.launchd(Launchd(True, [111])) as d:
                        code, antwort = self._auf_dem_architektenweg(p["befehl"], grundlage)
                    self.assertEqual(code, 1, antwort)
                    self.nein(antwort, "nur_gruender_terminal")
                    self.assertEqual(antwort.get("daten", {}).get("zeile"), p["zeile"], antwort)
                    self.assertEqual(d.aufrufe, [], "kein launchctl")
                    self.assertEqual(self._stand(), vorher, "keine Änderung außer der Kette")
                    neu = self.kette()[ab:]
                    self.assertTrue(neu, "die Kettenzeile REFUSED")
                    self.assertTrue(all(e["ergebnis"] == "REFUSED" for e in neu), [e["art"] + e["ergebnis"] for e in neu])

    def test_jeder_probeaufruf_findet_den_grund_und_aendert_nur_die_kette(self):
        aufrufe = self._aufrufe()
        art_je_zeile = {"E16-01": "ziel", "E16-02": "organisation", "E16-04": "budget"}
        for p in handlung_weg.PROBEN:
            with self.subTest(zeile=p["zeile"]):
                if p["zeile"] in art_je_zeile:
                    with kern.transaktion() as db:
                        db.execute("DELETE FROM freigaben WHERE id = 'F-PROBE'")
                    self._entschieden(art_je_zeile[p["zeile"]])
                vorher, ab = self._stand(), len(self.kette())
                with self.launchd(Launchd(True, [111])) as d, self.als(None):
                    antwort = aufrufe[p["zeile"]]()
                self.nein(antwort, p["grund"])
                self.assertEqual(d.aufrufe, [], "kein launchctl")
                self.assertEqual(self._stand(), vorher, "keine Änderung außer der Kette")
                neu = self.kette()[ab:]
                self.assertTrue(neu, "die Kettenzeile REFUSED")
                self.assertTrue(all(e["ergebnis"] == "REFUSED" for e in neu), [e["art"] + e["ergebnis"] for e in neu])
