# Herkunft: test_nachpruefung_0140_r2.py (S-685: nach Version benannte Datei aufgelöst, Klassen und Methoden unverändert übernommen).
# Geprüfte Module: nachweis (FassungEinsNachGrenze, Korrektur), detail (Loeschen, VeraenderteTagesdatei, Uhr), takt (Retry).
"""Nachprüfung 0.14.0, R2 (Kette und Datenverlust): je Befund der blinden Prüfung ein Test, der am Stand davor rot war.

Gruenders Vorgabe: Die Kette bleibt dauerhaft, Detaildaten bleiben mindestens 30 Tage und werden danach gelöscht, alte Zeilen bleiben unverändert.
R2-1 Quittung für eine Zeile der Fassung 1 ab der Grenze · R2-2 keine Korrektur einer Zeile aus einem Lauf · R2-3 Löschen nur mit Nachweis (Absicht, Abschluss)
· R2-4 retry ohne `auftrag.md` · R2-5 Idempotenz nur gegen die geltende Korrektur · R2-6 veränderte Tagesdatei bleibt rot bis zur Quittung · R2-7 vorgestellte Uhr.
"""
import contextlib
import hashlib
import io
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from hilfe import FirmaTest
from test_altbestand_k4 import alt

import cli
import detail
import kern
import nachweis
import sicherung
import takt

NACH_GRENZE, TAGESDATEI = "fassung1_nach_grenze", "tagesdatei_veraendert"


class Basis(FirmaTest):
    def setUp(self):
        super().setUp()
        self.beginn = datetime(2026, 11, 14, 12, 0, tzinfo=timezone.utc)  # Mittag UTC, damit „heute“ nicht über Mitternacht läuft

    def csv(self, *zeilen):
        datei = self.home / f"k-{len(list(self.home.glob('k-*.csv'))) + 1}.csv"
        datei.write_text("\n".join(["seq,klasse", *zeilen]) + "\n", encoding="utf-8")
        return str(datei)

    def korrektur(self, *zeilen, grund="Zuordnung"):
        with self.als(None):
            return nachweis.korrektur_mensch("gruender", self.csv(*zeilen), grund)

    def rufe(self, *argumente):
        ausgabe = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(ausgabe):
            code = cli.main(list(argumente))
        text = ausgabe.getvalue()
        return code, text.split("\n", 1)[0], json.loads(text.split("\n", 1)[1]) if "\n" in text.strip() else {}

    def neu_schreiben(self, art="cli.probe"):
        with kern.im_kontext(kern.plattform_kontext("cli")):
            return kern.nachweis(art, {})

    def spaeter(self, **zeit):
        return mock.patch.object(kern, "jetzt", return_value=self.beginn + timedelta(**zeit))

    def pflegen(self, kette=None):
        """Ein Durchgang. Ohne Angabe ist die Kette so weit wie die Uhr (der Betrieb: Der Takt schreibt je Durchgang)."""
        with kern.im_kontext(kern.plattform_kontext("takt", herkunft="takt:test")):
            return detail.pflegen(kern.jetzt() if kette is None else kette)

    def arten(self, art):
        return [e for e in self.kette() if e["art"] == art]

    def satz(self):
        detail.satz_schreiben("Read", "pre", "erlaubt", eingabe={}, tool_use_id="toolu_1", kontext={"agent": "a1-autor-1"})

    def lauf_anlegen(self, run, ende):
        ordner = kern.laufzeit() / "laeufe" / run
        ordner.mkdir(parents=True)
        (ordner / "auftrag.md").write_text(f"Auftrag {run}\n", encoding="utf-8")
        (ordner / "ergebnis.json").write_text("{}\n", encoding="utf-8")
        self.lauf_buchen(run=run, ende=ende.isoformat())
        return ordner


class FassungEinsNachGrenze(Basis):
    """R2-1: Ein Prozess mit dem Code von 0.13.0 (alter Takt-Dienst, offener MCP-Server, Rückweg) schreibt Fassung 1 hinter die Grenze."""

    def setUp(self):
        super().setUp()
        alt("takt.einmal", {"gestartet": 0}, "takt")
        alt("sicherung.update", {"alt": "a" * 40, "neu": "b" * 40}, "mensch:gruender")
        self.vor_grenze = 2
        self.neu_schreiben()  # erster Eintrag eines neuen Prozesses: Grenzeintrag
        self.alt_takt = alt("takt.einmal", {"gestartet": 0}, "takt")
        self.assertGreater(self.alt_takt["seq"], kern.grenze())

    def test_ohne_quittung_rot_mit_quittung_gruen(self):
        code, kopf, daten = self.rufe("pruefen", "--nachweis")
        self.assertEqual((code, kopf, daten["nachweis"]["ab_grenze"]["unbekannt"]), (1, "REFUSED pruefung_fehlgeschlagen", 1), "ohne Quittung bleibt es rot")
        antwort = self.ok(self.korrektur(f"{self.alt_takt['seq']},{NACH_GRENZE}", grund="alter Takt-Dienst lief beim Update noch"))
        self.assertTrue(antwort["neu"])
        code, kopf, daten = self.rufe("pruefen", "--nachweis")
        self.assertEqual((code, kopf), (0, "DECIDED"), daten)
        ab = daten["nachweis"]["ab_grenze"]
        self.assertEqual((ab["unbekannt"], ab["quittiert"], ab["quittiert_liste"], ab["liste"]), (0, 1, [self.alt_takt["seq"]], []))
        self.assertIn(f"1 der Fassung 1 quittiert ({self.alt_takt['seq']})", next(e for e in daten["ergebnisse"] if e["pruefung"] == "nachweis")["info"])
        sicht = nachweis.auskunft(self.kette()[self.alt_takt["seq"] - 1])
        self.assertEqual((sicht["quittiert"], sicht["quelle"], sicht["regel"], sicht["wer"]["identitaet"], sicht["wer"]["eingetragen"]),
                         (True, "nicht_belegbar", f"korrektur:{NACH_GRENZE}", "nicht_belegbar", "takt"))
        self.assertEqual(sicht["nicht_belegbar"]["wer.identitaet"], f"korrektur:{NACH_GRENZE}")
        self.assertEqual(nachweis.unbekannt_ab_grenze(), [])
        self.assertEqual(self.kette()[self.alt_takt["seq"] - 1], self.alt_takt, "die alte Zeile bleibt unverändert")
        self.assertTrue(kern.kette_pruefen()["ok"])
        # Die nächste Zeile eines alten Prozesses ist wieder rot, bis auch sie quittiert ist.
        noch_eine = alt("takt.einmal", {"gestartet": 0}, "takt")
        code, _, daten = self.rufe("pruefen", "--nachweis")
        self.assertEqual((code, [p["seq"] for p in daten["nachweis"]["ab_grenze"]["liste"]], daten["nachweis"]["ab_grenze"]["quittiert"]), (1, [noch_eine["seq"]], 1))

    def test_nur_befugt_nur_mit_grund_nur_dieses_ziel(self):
        seq = self.alt_takt["seq"]
        self.nein(self.korrektur(f"{seq},{NACH_GRENZE}", grund=""), "pflichtfeld_leer:grund")
        with self.als("stabs-agent"):
            with self.assertRaises(kern.Verweigert) as fehler:
                nachweis.korrektur_anhaengen([{"seq": seq, "klasse": NACH_GRENZE}], "Zuordnung")
            self.assertEqual(fehler.exception.grund, "korrektur_nur_mensch")
        for ziel, klasse, ursache in ((seq, "nicht_zugeordnet", "nicht_altbestand"), (self.vor_grenze, NACH_GRENZE, "nicht_fassung1_nach_grenze"),
                                      (kern.grenze(), NACH_GRENZE, "nicht_fassung1_nach_grenze")):
            antwort = self.nein(self.korrektur(f"{ziel},{klasse}"), "korrektur_ziel_ungueltig")
            self.assertEqual(antwort["daten"]["ursache"], ursache, (ziel, klasse))
        self.assertEqual(self.arten(nachweis.KORREKTUR_ART), [])
        self.assertFalse(nachweis.altbestand_zaehlen()["ok"])

    def test_zeile_aus_einem_lauf_nach_der_grenze_ist_quittierbar(self):
        """Ein offener MCP-Server mit altem Code schreibt mit `run`. Die Quittung deutet nichts um, deshalb gilt die Sperre `lauf_zeile` für sie nicht."""
        server = alt("backlog.bericht_abgeben", {"id": "S-1"}, "a1-autor-1", run="L-4")
        self.ok(self.korrektur(f"{self.alt_takt['seq']},{NACH_GRENZE}", f"{server['seq']},{NACH_GRENZE}", grund="alte Prozesse beim Update"))
        z = nachweis.altbestand_zaehlen()
        self.assertEqual((z["ok"], z["ab_grenze"]["quittiert"]), (True, 2))
        self.assertEqual(nachweis.auskunft(server)["wer"], {"identitaet": "nicht_belegbar", "art_akteur": "nicht_belegbar", "eingetragen": "a1-autor-1", "behauptet": "a1-autor-1"})


class Korrektur(Basis):
    def setUp(self):
        super().setUp()
        self.annahme = alt("launcher.lauf_angenommen", {"run": "L-5", "agent": "a1-autor-1", "instanz": "I-5", "tiefe": 0}, "stabs-agent", "")
        self.wrapper = alt("freigabe.erteilen", {"id": "A-1", "art": "budget"}, "mensch:gruender")
        # 0.13.0, kern.py:982-988: Die REFUSED-Hülle schreibt `mensch:<Argument>` auch im Lauf eines Agenten (COASE_RUN gesetzt, --mensch Standard gruender)
        self.huelle = alt("freigabe.erteilen_mensch", {"grund": "nur_mensch_im_eigenen_terminal"}, "mensch:gruender", run="L-5", ergebnis="REFUSED")
        self.huelle_ohne = alt("freigabe.erteilen_mensch", {"grund": "nur_mensch_im_eigenen_terminal"}, "mensch:gruender", run="L-77", ergebnis="REFUSED")  # Lauf ohne Begleitzeile

    def sicht(self, zeile):
        return nachweis.auskunft(self.kette()[zeile["seq"] - 1])

    def test_zeile_aus_einem_lauf_ist_nie_ziel(self):
        """R2-2: Der Wrapper lief nie mit COASE_RUN. Die Zeile bleibt, was sie ist: der Agent des Laufs, der Name nur behauptet."""
        for klasse in ("architekt_wrapper_gruender_wort", "architekt_wrapper_meldung", "nicht_zugeordnet"):
            antwort = self.nein(self.korrektur(f"{self.huelle['seq']},{klasse}"), "korrektur_ziel_ungueltig")
            self.assertEqual(antwort["daten"]["ursache"], "lauf_zeile")
        self.assertEqual(self.arten(nachweis.KORREKTUR_ART), [])
        sicht = self.sicht(self.huelle)
        self.assertEqual((sicht["quelle"], sicht["regel"], sicht["wer"], sicht["fuer_wen"]["herkunft"], sicht["wie"]["lauf"]),
                         ("abgeleitet", "agent_im_lauf", {"identitaet": "a1-autor-1", "art_akteur": "agent", "eingetragen": "mensch:gruender", "behauptet": "mensch:gruender"}, "lauf:L-5", "L-5"))
        sicht = self.sicht(self.huelle_ohne)
        self.assertEqual((sicht["quelle"], sicht["nicht_belegbar"]["wer.identitaet"]), ("nicht_belegbar", "lauf_ohne_begleitzeile"))

    def test_korrektur_einer_lauf_zeile_gilt_auch_beim_lesen_nicht(self):
        """Ein Eintrag, den ein Stand ohne die Sperre geschrieben hätte: Er gilt nicht, die Sicht bleibt, `pruefen` nennt ihn ungültig."""
        with mock.patch.object(nachweis, "_ziel_ursache", return_value=None):
            eintrag = self.ok(self.korrektur(f"{self.huelle['seq']},architekt_wrapper_gruender_wort"))
        self.assertEqual(self.sicht(self.huelle)["regel"], "agent_im_lauf")
        z = nachweis.altbestand_zaehlen()
        self.assertEqual((z["ok"], z["korrekturen"]["ungueltig"]), (False, [eintrag["seq"]]))

    def test_a_b_a_schreibt_a_neu_und_a_gilt(self):
        """R2-5: Idempotent ist nur, was schon gilt."""
        seq = self.wrapper["seq"]
        a = self.ok(self.korrektur(f"{seq},architekt_wrapper_gruender_wort"))
        b = self.ok(self.korrektur(f"{seq},nicht_zugeordnet"))
        zurueck = self.ok(self.korrektur(f"{seq},architekt_wrapper_gruender_wort", grund="zurück auf A"))
        self.assertEqual((a["neu"], b["neu"], zurueck["neu"]), (True, True, True))
        self.assertGreater(zurueck["seq"], b["seq"])
        sicht = self.sicht(self.wrapper)
        self.assertEqual((sicht["regel"], sicht["wer"]["identitaet"], sicht["korrektur"]["seq"]), ("korrektur:architekt_wrapper_gruender_wort", "unternehmensarchitekt", zurueck["seq"]))
        laenge = len(self.kette())
        nochmal = self.ok(self.korrektur(f"{seq},architekt_wrapper_gruender_wort", grund="anderer Grund"))
        self.assertEqual((nochmal["neu"], nochmal["seq"], len(self.kette())), (False, zurueck["seq"], laenge), "was gilt, schreibt nichts")
        self.assertEqual(nachweis.altbestand_zaehlen()["korrekturen"], {"eintraege": [a["seq"], b["seq"], zurueck["seq"]], "ungueltig": []})


class Loeschen(Basis):
    """R2-3: erst die Absicht in der Kette, dann die Dateien, dann der Abschluss."""

    def test_sigterm_mitten_im_block(self):
        """launchctl bootout schickt SIGTERM; cli._sigterm macht daraus KeyboardInterrupt. Hier beim dritten unlink im Block."""
        ordner = kern.laufzeit() / "laeufe"
        with self.spaeter():
            for run in ("L-1", "L-2", "L-3"):
                self.lauf_anlegen(run, self.beginn)
        summen = {name: hashlib.sha256((ordner / "L-1" / name).read_bytes()).hexdigest() for name in detail.LAEUFE_DATEIEN}
        echt, zaehler = Path.unlink, {"n": 0}

        def unlink(pfad, *a, **k):
            if pfad.parent.parent == ordner:
                self.assertEqual(len(self.arten(detail.ABSICHT_ART)), 1, "keine Datei fällt, bevor die Absicht in der Kette steht")
                zaehler["n"] += 1
                if zaehler["n"] == 3:
                    raise KeyboardInterrupt
            return echt(pfad, *a, **k)

        with self.spaeter(days=31), mock.patch.object(Path, "unlink", unlink):
            with self.assertRaises(KeyboardInterrupt):
                self.pflegen()
        self.assertFalse((ordner / "L-1").exists())
        self.assertTrue((ordner / "L-3" / "auftrag.md").exists())
        absicht, = self.arten(detail.ABSICHT_ART)
        self.assertEqual((absicht["agent"], absicht["daten"]["gegenstand"], [b["run"] for b in absicht["daten"]["laeufe"]], absicht["daten"]["laeufe"][0]["sha256"]),
                         ("takt", "laeufe", ["L-1", "L-2", "L-3"], summen), "jede gelöschte Datei steht mit sha256 in der Kette")
        self.assertEqual(self.arten(detail.LAEUFE_ART), [])
        with self.spaeter(days=31):
            stand = detail.pruefung()
        self.assertEqual((stand["ok"], stand["absichten_offen"]), (True, [{"id": absicht["daten"]["id"], "seq": absicht["seq"]}]))
        self.assertIn(f"1 Löschung begonnen, nicht abgeschlossen ({absicht['daten']['id']} Zeile {absicht['seq']})", stand["info"])
        self.assertIn("nicht abgeschlossen", next(e for e in self.rufe("pruefen")[2]["ergebnisse"] if e["pruefung"] == "detail")["info"])
        with self.spaeter(days=32):
            ergebnis = self.pflegen()
            self.assertEqual((ergebnis["vollendet"], ergebnis["laeufe"]), ([absicht["daten"]["id"]], []))
            self.assertEqual(detail.pruefung()["absichten_offen"], [])
        self.assertEqual(list(ordner.iterdir()), [])
        abschluss, = self.arten(detail.LAEUFE_ART)
        self.assertEqual((abschluss["daten"]["absicht"], abschluss["daten"]["nachgeholt"], abschluss["daten"]["laeufe"], abschluss["daten"]["anzahl"]),
                         (absicht["daten"]["id"], True, absicht["daten"]["laeufe"], 3))
        self.assertEqual(len(self.arten(detail.ABSICHT_ART)), 1, "keine zweite Absicht für dieselben Läufe")
        self.assertEqual(nachweis.auskunft_luecken(absicht) + nachweis.auskunft_luecken(abschluss), [])
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_unlesbare_datei_laesst_den_lauf_stehen_und_nichts_faellt_ohne_eintrag(self):
        ordner = kern.laufzeit() / "laeufe"
        with self.spaeter():
            for run in ("L-a", "L-b", "L-c"):
                self.lauf_anlegen(run, self.beginn)
            self.lauf_anlegen("L-a2", self.beginn + timedelta(days=3))  # vor L-c sortiert, Frist läuft erst später ab
        os.chmod(ordner / "L-c" / "ergebnis.json", 0)
        self.addCleanup(os.chmod, ordner / "L-c" / "ergebnis.json", 0o600)
        fehler = io.StringIO()
        with self.spaeter(days=31), contextlib.redirect_stderr(fehler):
            self.assertEqual(self.pflegen()["laeufe"], ["L-a", "L-b"])
            self.assertEqual(self.pflegen()["laeufe"], [])
        with self.spaeter(days=35), contextlib.redirect_stderr(fehler):
            self.assertEqual(self.pflegen()["laeufe"], ["L-a2"])
        self.assertIn("detail: Lauf L-c nicht gelöscht (PermissionError)", fehler.getvalue())
        self.assertEqual(sorted(str(p.relative_to(ordner)) for p in ordner.rglob("*")), ["L-c", "L-c/auftrag.md", "L-c/ergebnis.json"], "der Lauf mit der unlesbaren Datei bleibt ganz")
        genannt = [b["run"] for e in self.arten(detail.LAEUFE_ART) for b in e["daten"]["laeufe"]]
        self.assertEqual(genannt, ["L-a", "L-b", "L-a2"], "jeder gelöschte Lauf steht in der Kette")
        self.assertEqual([e["daten"]["absicht"] for e in self.arten(detail.LAEUFE_ART)], [e["daten"]["id"] for e in self.arten(detail.ABSICHT_ART)])
        self.assertEqual(detail.pruefung()["absichten_offen"], [])

    def test_tagesdatei_abbruch_zwischen_absicht_und_loeschen(self):
        with self.spaeter():
            self.satz()
        tag = self.beginn.date().isoformat()
        with self.spaeter(days=1, hours=1):
            self.assertEqual(self.pflegen()["tage"], [tag])
        echt = Path.unlink

        def unlink(pfad, *a, **k):
            if pfad == detail.tagesdatei(tag):
                raise KeyboardInterrupt
            return echt(pfad, *a, **k)

        with self.spaeter(days=31), mock.patch.object(Path, "unlink", unlink):
            with self.assertRaises(KeyboardInterrupt):
                self.pflegen()
        absicht, = self.arten(detail.ABSICHT_ART)
        tageseintrag, = self.arten(detail.TAG_ART)
        self.assertEqual((absicht["daten"]["tag"], absicht["daten"]["sha256"], absicht["daten"]["unveraendert"]), (tag, tageseintrag["daten"]["sha256"], True))
        self.assertTrue(detail.tagesdatei(tag).exists())
        self.assertEqual(self.arten(detail.GELOESCHT_ART), [])
        with self.spaeter(days=31):
            self.assertEqual(len(detail.pruefung()["absichten_offen"]), 1)
            ergebnis = self.pflegen()
            self.assertEqual((ergebnis["vollendet"], ergebnis["geloescht"]), ([absicht["daten"]["id"]], []))
            stand = detail.pruefung()
        self.assertFalse(detail.tagesdatei(tag).exists())
        abschluss, = self.arten(detail.GELOESCHT_ART)
        self.assertEqual((abschluss["daten"]["absicht"], abschluss["daten"]["tag"], abschluss["daten"]["unveraendert"], abschluss["daten"]["nachgeholt"]), (absicht["daten"]["id"], tag, True, True))
        self.assertEqual((stand["ok"], stand["tage"]["geloescht"], stand["absichten_offen"]), (True, [tag], []))


class Retry(Basis):
    """R2-4: Die Sicherung bleibt ohne `laeufe/`; fehlt `auftrag.md`, verweigert der Takt den retry und schreibt dem Stab."""

    def test_ohne_auftrag_verweigert_mit_nachricht_an_den_stab(self):
        ordner = kern.laufzeit() / "laeufe" / "L-7"
        ordner.mkdir(parents=True)
        (ordner / "auftrag.md").write_text("Prüfe die drei Kriterien von S-1 gegen den Release-Plan und schreibe den Befund an den T-PO.\n", encoding="utf-8")
        ziel = self.home / "kopie"
        ziel.mkdir()
        sicherung._laufzeit_kopieren(ziel)
        self.assertFalse((ziel / "laeufe").exists(), "die Sicherung bleibt ohne laeufe/")
        self.lauf_buchen(run="L-7", agent="a1-autor-1", story="", ende=kern.jetzt_iso())
        with kern.transaktion() as db:
            db.execute("INSERT INTO verben VALUES ('V-1', 'retry', 'L-7', '', 'L-7', 'A', 'nochmal', '{}', 'einheit-a-po', 'I-1', 'offen', ?)", (kern.jetzt_iso(),))
        m = kern.modell()
        with kern.im_kontext(kern.plattform_kontext("takt", herkunft="takt:test")):
            self.assertEqual(takt._verben_abschliessen(m), [], "mit Auftrag bleibt das Verb offen")
            with kern.lesen() as db:
                vorher = takt._verben_als_arbeit(db, m, set())
            self.assertEqual([a["auftrag"] for a in vorher], ["Wiederholung (Verb V-1). Prüfe die drei Kriterien von S-1 gegen den Release-Plan und schreibe den Befund an den T-PO.\n"])
            (ordner / "auftrag.md").unlink()  # wie nach dem Einspielen oder nach der Frist
            with kern.lesen() as db:
                self.assertEqual(takt._verben_als_arbeit(db, m, set()), [], "nie ein Ersatztext")
            self.assertEqual(takt._verben_abschliessen(m), ["V-1"])
            self.assertEqual(takt._verben_abschliessen(m), [], "einmal")
        eintrag = self.letzter("takt.verb_geschlossen")
        with kern.lesen() as db:
            status = db.execute("SELECT status FROM verben WHERE id = 'V-1'").fetchone()["status"]
            nachrichten = kern.zeilen(db.execute("SELECT id, an, decke, inhalt FROM nachrichten WHERE vorgang = 'L-7'"))
        self.assertEqual((status, eintrag["ergebnis"], eintrag["agent"]), ("geschlossen", "REFUSED", "takt"))
        self.assertEqual(eintrag["daten"], {"id": "V-1", "verb": "retry", "grund": "retry_auftrag_fehlt", "run": "L-7", "nachricht": nachrichten[0]["id"],
                                            "handlung": "takt.verb_geschlossen", "freigabe_art": ""})
        self.assertEqual([(n["an"], n["decke"]) for n in nachrichten], [("stabs-agent", "auto")])
        for teil in ("retry_auftrag_fehlt", "L-7", "fortgesetzt", "neu geplant", "nie mit einem Ersatztext"):
            self.assertIn(teil, nachrichten[0]["inhalt"])


class VeraenderteTagesdatei(Basis):
    """R2-6: Der Löscheintrag hält fest, ob der Hash noch passte. War die Datei verändert, bleibt `pruefen` rot, bis der Löscheintrag quittiert ist."""

    def test_rot_bis_zur_quittung(self):
        with self.spaeter():
            self.satz()
        with self.spaeter(days=1):
            self.satz()
        tag, zweiter = self.beginn.date().isoformat(), (self.beginn + timedelta(days=1)).date().isoformat()
        with self.spaeter(days=2, hours=1):
            self.assertEqual(self.pflegen()["tage"], [tag, zweiter])
        detail.tagesdatei(tag).write_bytes(b"")  # Inhalt nach dem Tageseintrag ersetzt
        with self.spaeter(days=3):
            vorher = detail.pruefung()
        self.assertEqual((vorher["ok"], vorher["tage"]["veraendert"]), (False, [tag]))
        with self.spaeter(days=32):
            self.assertEqual(self.pflegen()["geloescht"], [tag, zweiter])
            nachher = detail.pruefung()
        veraendert, sauber = self.arten(detail.GELOESCHT_ART)
        tageseintrag = self.arten(detail.TAG_ART)[0]
        self.assertEqual((veraendert["daten"]["unveraendert"], sauber["daten"]["unveraendert"]), (False, True))
        self.assertNotEqual(veraendert["daten"]["sha256"], tageseintrag["daten"]["sha256"])
        self.assertEqual((nachher["ok"], nachher["tage"]["veraendert_geloescht"], nachher["tage"]["geloescht"]), (False, [f"{tag} (Zeile {veraendert['seq']})"], [zweiter]),
                         "die Löschung macht die Veränderung nicht grün")
        self.assertIn("1 vor dem Löschen verändert, nicht quittiert", nachher["info"])
        self.assertEqual(self.rufe("pruefen")[0], 1)
        for ziel in (sauber["seq"], tageseintrag["seq"]):
            antwort = self.nein(self.korrektur(f"{ziel},{TAGESDATEI}"), "korrektur_ziel_ungueltig")
            self.assertEqual(antwort["daten"]["ursache"], "kein_veraenderter_loescheintrag")
        self.nein(self.korrektur(f"{veraendert['seq']},{TAGESDATEI}", grund=""), "pflichtfeld_leer:grund")
        self.ok(self.korrektur(f"{veraendert['seq']},{TAGESDATEI}", grund="Datei beim Aufräumen am 15.11. versehentlich geleert"))
        with self.spaeter(days=32):
            quittiert = detail.pruefung()
        self.assertEqual((quittiert["ok"], quittiert["tage"]["veraendert_geloescht"], quittiert["tage"]["veraendert_quittiert"]), (True, [], [f"{tag} (Zeile {veraendert['seq']})"]))
        self.assertIn("1 vor dem Löschen verändert, quittiert", quittiert["info"])
        self.assertTrue(nachweis.altbestand_zaehlen()["ok"])


class Uhr(Basis):
    """R2-7: Bezugszeit ist der kleinere Wert aus Uhr und Zeit des jüngsten Ketteneintrags; höchstens `TAGE_JE_DURCHGANG` Tagesdateien je Durchgang."""

    def kettenzeit(self):
        with kern.im_kontext(kern.plattform_kontext("takt", herkunft="takt:test")):
            kern.nachweis("probe.zeit", {})
        return detail.kettenzeit()

    def test_vorgestellte_uhr_loescht_nicht_in_einem_durchgang(self):
        with self.spaeter():
            self.satz()
            self.lauf_anlegen("L-1", self.beginn)
            self.assertEqual(self.kettenzeit(), self.beginn)
        tag = self.beginn.date().isoformat()
        with self.spaeter(days=45), kern.im_kontext(kern.plattform_kontext("takt", herkunft="takt:test")):  # Uhr um 45 Tage vorgestellt, ein Durchgang
            ergebnis = detail.pflegen()
        self.assertEqual((ergebnis["tage"], ergebnis["geloescht"], ergebnis["laeufe"]), ([], [], []), "die Kette ist erst am 14.11.")
        self.assertTrue(detail.tagesdatei(tag).exists())
        self.assertTrue((kern.laufzeit() / "laeufe" / "L-1" / "auftrag.md").exists())
        self.assertEqual(self.arten(detail.TAG_ART) + self.arten(detail.ABSICHT_ART), [])
        with self.spaeter(days=2):  # umgekehrt: Die Kette ist weiter als die Uhr, es gilt die Uhr
            ergebnis = self.pflegen(kette=self.beginn + timedelta(days=45))
        self.assertEqual((ergebnis["tage"], ergebnis["geloescht"], ergebnis["laeufe"]), ([tag], [], []))

    def test_takt_liest_die_kettenzeit_vor_seinem_ersten_eintrag(self):
        with self.spaeter():
            self.satz()
            self.ok(takt.einmal())
        tag = self.beginn.date().isoformat()
        with self.spaeter(days=45):
            self.ok(takt.einmal())
            self.assertEqual(self.arten(detail.TAG_ART) + self.arten(detail.ABSICHT_ART), [], "der erste Durchgang nach dem Sprung löscht und schließt nichts")
            self.assertTrue(detail.tagesdatei(tag).exists())
        with self.spaeter(hours=1):  # Uhr wieder richtig
            self.ok(takt.einmal())
            self.assertTrue(detail.tagesdatei(tag).exists())
            self.assertEqual(detail.pruefung()["tage"]["geloescht"], [])

    def test_hoechstens_drei_tagesdateien_je_durchgang_und_die_laeufe_warten_mit(self):
        self.assertEqual(detail.TAGE_JE_DURCHGANG, 3)
        tage = [(self.beginn + timedelta(days=n)).date().isoformat() for n in range(5)]
        for n in range(5):
            with self.spaeter(days=n):
                self.satz()
        with self.spaeter():
            self.lauf_anlegen("L-frueh", self.beginn + timedelta(days=1))
            self.lauf_anlegen("L-spaet", self.beginn + timedelta(days=4))
        with self.spaeter(days=6):
            self.assertEqual(self.pflegen()["tage"], tage)
        with self.spaeter(days=60):  # die Uhr steht dauerhaft falsch, oder der Takt stand lange
            erster = self.pflegen()
            self.assertEqual((erster["geloescht"], erster["laeufe"]), (tage[:3], ["L-frueh"]))
            self.assertEqual(sorted(d.name for d in detail.ordner().glob("*.jsonl")), [f"{t}.jsonl" for t in tage[3:]])
            self.assertTrue((kern.laufzeit() / "laeufe" / "L-spaet" / "auftrag.md").exists(), "Läufe ab dem ältesten wartenden Tag warten mit")
            zweiter = self.pflegen()
            self.assertEqual((zweiter["geloescht"], zweiter["laeufe"]), (tage[3:], ["L-spaet"]))
        self.assertEqual(len(self.arten(detail.GELOESCHT_ART)), 5)
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_ohne_kette_keine_loeschung(self):
        with self.spaeter():
            self.satz()
        with mock.patch.object(detail, "kettenzeit", return_value=None), self.spaeter(days=45), kern.im_kontext(kern.plattform_kontext("takt", herkunft="takt:test")):
            ergebnis = detail.pflegen()
        self.assertEqual((ergebnis["tage"], ergebnis["geloescht"]), ([], []))
