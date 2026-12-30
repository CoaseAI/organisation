"""S-1501 (F-328 k5): vertraulicher Weg für Sicherheitsmeldungen, Bestätigungsfrist, Weitergabe an Q3 und Architekt, Entwurf nur durch Q3.

Checked by: S-1501:k1, S-1501:k2."""
import contextlib
import io
import json
import unittest
from datetime import datetime, timedelta
from unittest import mock

import test_anfrage_eingang as eingang  # als Modul, damit dessen Testklassen hier nicht noch einmal laufen
import test_anfrage_weiterleitung as weiter
import test_sicherung
from hilfe import aufruf_anmelden

import anfrage_eingang
import anfrage_schalter
import anfrage_vertraulich as vertraulich
import anfrage_weiterleitung as weiterleitung
import bus
import cli
import detail
import guard
import kern
import launcher
import mcp_stdio
import sicherung
import takt

MARKE = "Pruefmarke4K2"  # steht nur im Text der Anfrage
RUMPF = f"Die Sperre lässt sich umgehen, der Schritt dazu heißt {MARKE}."
ENTWURF = "Eingang bestätigt. Wir melden uns."
Q3 = ("q3-po", "q3-plattform-entwickler-1")
ARCHITEKT = "unternehmensarchitekt"


class Vertraulich(weiter.Weiterleitung):
    def setUp(self):
        super().setUp()
        modell = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        agenten = {a["id"]: a for a in modell["agents"]}
        modell["teams"].append({"id": "Q3", "unit": "Q", "po_agent": Q3[0], "teamcoach_agent": "q3-teamcoach", "umsetzung": [Q3[1]]})
        for kennung, vorlage in ((Q3[0], "q1-po"), (Q3[1], "a1-autor-1"), ("q3-teamcoach", "q1-po")):
            modell["agents"].append({**agenten[vorlage], "id": kennung, "team": "Q3", "unit": "Q"})
        if ARCHITEKT not in agenten:
            modell["agents"].append({**agenten["stabs-agent"], "id": ARCHITEKT})
        kern.modell_pfad().write_text(json.dumps(modell), encoding="utf-8")

    def herein(self, rumpf=RUMPF, nummer=77):
        return anfrage_eingang.annehmen("github_issues", eingang.issue(rumpf, nummer=nummer))["ticket"]

    def gemeldet(self, rumpf=RUMPF, nummer=77):
        """Eine nicht zurückgehaltene, als sicherheit klassifizierte Meldung."""
        kennung = self.herein(rumpf, nummer)
        self.ok(self.klassifizieren(kennung, "sicherheit"))
        return kennung

    def zurueck(self):
        return self.herein(f"{eingang.ANWEISUNG} {RUMPF}")

    def lesen(self, agent, kennung=""):
        with self.als(agent):
            return vertraulich.anfrage_vertraulich_lesen(kennung)

    def entwurf(self, agent, kennung, text=ENTWURF):
        with self.als(agent):
            return vertraulich.anfrage_entwurf_anlegen(kennung, text)

    def kennzeichnen(self, kennung):
        aus = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(aus), contextlib.redirect_stderr(aus):
            return vertraulich.kennzeichnen_mensch("gruender", kennung)

    def post(self, an=None):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT * FROM nachrichten ORDER BY rowid") if an is None or z["an"] == an]

    def stand(self, kennung):
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM anfrage_vertraulich WHERE ticket = ?", (kennung,)).fetchone()
        return dict(zeile) if zeile else None

    def frist_14_tage(self, kennung):
        eingangszeit = datetime.fromisoformat(self.zeile(kennung)["erstellt"])
        self.assertEqual(datetime.fromisoformat(self.stand(kennung)["frist"]), eingangszeit + timedelta(days=14))

    def andere_rollen(self):
        return sorted(set(kern.modell()["agents"]) - {*Q3, ARCHITEKT})


class Frist(Vertraulich):
    def test_klassifizierte_meldung_ist_vertraulich_mit_frist_und_weckt_q3(self):
        kennung = self.gemeldet()
        self.frist_14_tage(kennung)
        for an in ("gruender", "q3-po", ARCHITEKT):
            self.assertEqual([n["vorgang"] for n in self.post(an)], [kennung], an)
        with self.als("q3-po"):
            self.assertIn(kennung, json.dumps(self.ok(bus.eingang())))
        arbeit, uebersprungen = takt.faellige_arbeit()
        self.assertIn("q3-po", [a["agent"] for a in arbeit if a["art"] == "eingang"], repr(uebersprungen))

    def test_zurueckgehaltene_meldung_hat_frist_und_wartet_auf_den_gruender(self):
        kennung = self.zurueck()
        self.frist_14_tage(kennung)
        self.assertEqual(self.stand(kennung)["weitergegeben"], "")
        self.assertEqual([n["an"] for n in self.post()], ["gruender"])
        for agent in (*Q3, ARCHITEKT):
            self.nein(self.lesen(agent, kennung), "anfrage_nicht_weitergegeben")
            self.assertEqual(self.ok(self.lesen(agent))["tickets"], [])
        self.nein(self.entwurf("q3-po", kennung), "anfrage_nicht_weitergegeben")

    def test_drohende_ueberschreitung_geht_einmal_an_den_gruender(self):
        kennung = self.gemeldet()
        beginn = datetime.fromisoformat(self.zeile(kennung)["erstellt"])
        m = kern.modell()
        vorher = len(self.post("gruender"))
        self.assertEqual(vertraulich.fristen_takt(m, beginn + timedelta(days=6)), [])
        self.assertEqual(vertraulich.fristen_takt(m, beginn + timedelta(days=8)), [kennung])
        self.assertEqual(vertraulich.fristen_takt(m, beginn + timedelta(days=15)), [])
        self.assertEqual(len(self.post("gruender")), vorher + 1)

    def test_takt_holt_ein_zurueckgehaltenes_ticket_ohne_eintrag_nach(self):
        kennung = self.zurueck()
        with kern.transaktion() as db:
            db.execute("DELETE FROM anfrage_vertraulich")
        vertraulich.fristen_takt(kern.modell())
        self.frist_14_tage(kennung)

    def test_keine_andere_klasse_wird_vertraulich(self):
        kennung = self.herein()
        self.ok(self.klassifizieren(kennung, "fehler"))
        self.assertIsNone(self.stand(kennung))
        self.nein(self.entwurf("q3-po", kennung), "anfrage_nicht_vertraulich")
        self.nein(self.lesen("q3-po", kennung), "anfrage_nicht_vertraulich")

    def test_bei_ausgeschaltetem_eingang_wird_nichts_angenommen(self):
        with self.als(None):
            self.ok(anfrage_schalter.ausschalten_mensch("gruender", "eingang", "Probe"))
        with self.assertRaises(kern.Verweigert) as fehler:
            self.herein()
        self.assertEqual(fehler.exception.grund, "anfrage_eingang_aus")
        self.assertEqual(self.post(), [])


class Sicht(Vertraulich):
    def test_q3_und_architekt_lesen_ohne_claim_jede_andere_rolle_wird_verweigert(self):
        kennung = self.gemeldet()
        for agent in (*Q3, ARCHITEKT):
            with self.subTest(agent=agent):
                self.assertIn(MARKE, self.ok(self.lesen(agent, kennung))["text"])
                self.assertEqual([t["ticket"] for t in self.ok(self.lesen(agent))["tickets"]], [kennung])
        for agent in self.andere_rollen():
            with self.subTest(agent=agent):
                self.nein(self.lesen(agent, kennung), "anfrage_vertraulich_gesperrt")
                self.nein(self.lesen(agent), "anfrage_vertraulich_gesperrt")

    def test_nichts_erreicht_q8_nachrichten_oder_nachweise(self):
        kennung = self.gemeldet()
        self.ok(self.entwurf("q3-po", kennung, f"Entwurf {MARKE}entwurf"))
        self.assertEqual(self.ok(self.q8())["tickets"], [])
        with self.als("q7-triage-1"):
            self.nein(weiterleitung.anfrage_text_lesen(kennung), "anfrage_vertraulich")
        self.assertNotIn(MARKE.lower(), json.dumps([self.post(), self.kette()], ensure_ascii=False, default=str).lower())

    def test_nach_der_kennzeichnung_nur_nummer_und_daten_nie_der_text(self):
        kennung = self.zurueck()
        self.assertEqual(self.ok(self.kennzeichnen(kennung))["klassifikation"], "sicherheit")
        for agent in (*Q3, ARCHITEKT):
            sicht = self.ok(self.lesen(agent, kennung))
            self.assertTrue(sicht["zurueckgehalten"])
            self.assertNotIn("text", sicht)
            self.assertNotIn(MARKE, json.dumps(sicht))
        self.assertEqual([n["vorgang"] for n in self.post("q3-po")], [kennung])
        self.assertEqual([n["vorgang"] for n in self.post(ARCHITEKT)], [kennung])
        self.assertNotIn(MARKE.lower(), json.dumps([self.post(), self.kette()], ensure_ascii=False, default=str).lower())
        self.nein(self.kennzeichnen(kennung), "anfrage_schon_gekennzeichnet")

    def test_ein_agent_kann_nicht_kennzeichnen(self):
        kennung = self.zurueck()
        for agent in (*Q3, ARCHITEKT, "stabs-agent"):
            with self.als(agent):
                self.nein(vertraulich.kennzeichnen_mensch("gruender", kennung), "nur_gruender_terminal")
        self.assertTrue(self.guard_als(Q3[1], "Bash", command=f"./firma anfrage kennzeichnen {kennung} --mensch gruender"))
        self.assertEqual(self.stand(kennung)["weitergegeben"], "")

    def test_gruender_kennzeichnet_ueber_den_befehl(self):
        kennung = self.zurueck()
        aus = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(aus), contextlib.redirect_stderr(aus), contextlib.suppress(SystemExit):
            cli.main(["anfrage", "kennzeichnen", kennung, "--mensch", "gruender"])
        self.assertTrue(self.stand(kennung)["weitergegeben"], aus.getvalue())

    def test_nicht_zurueckgehaltenes_laesst_sich_nicht_kennzeichnen(self):
        self.nein(self.kennzeichnen(self.herein()), "anfrage_nicht_zurueckgehalten")


class Entwurf(Vertraulich):
    def test_q3_po_und_entwickler_legen_an_und_nichts_wird_gesendet(self):
        kennung = self.gemeldet()
        vorher = self.post()
        for nr, agent in enumerate(Q3, 1):
            with self.subTest(agent=agent):
                self.assertEqual(self.ok(self.entwurf(agent, kennung)), {"ticket": kennung, "nr": nr, "gesendet": False})
        self.assertEqual(self.ok(self.lesen("q3-po", kennung))["entwurf"]["text"], ENTWURF)
        self.assertEqual(self.post(), vorher)
        self.assertEqual(self.zeile(kennung)["status"], "triagiert")

    def test_jede_andere_rolle_wird_verweigert(self):
        kennung = self.gemeldet()
        for agent in (*self.andere_rollen(), ARCHITEKT):
            with self.subTest(agent=agent):
                self.nein(self.entwurf(agent, kennung), "anfrage_entwurf_nur_q3")

    def test_nur_an_vertraulichen_tickets_und_nicht_leer(self):
        kennung = self.gemeldet()
        anderes = self.herein("Die Installation bricht ab.", nummer=78)
        self.nein(self.entwurf("q3-po", anderes), "anfrage_nicht_vertraulich")
        self.nein(self.entwurf("q3-po", "TK-999"), "anfrage_nicht_vertraulich")
        self.nein(self.entwurf("q3-po", kennung, "  "), "pflichtfeld_leer:text")
        self.nein(self.entwurf("q3-po", kennung, "a " * 3_000), "text_zu_lang:text")


class Ablage(Vertraulich):
    """FR-598: Der Entwurfstext steht nur im gesperrten Ordner, nicht in Datenbank, Kette oder Detailprotokoll."""
    GEHEIM = "Entwurfsmarke7R3"
    WERKZEUG = "mcp__bus__anfrage_entwurf_anlegen"

    def pfad(self, kennung, nr=1):
        return kern.laufzeit() / "anfrage_texte" / f"{kennung}.entwurf-{nr}.json"

    def saetze(self):
        datei = detail.tagesdatei(kern.jetzt().date().isoformat())
        saetze = [json.loads(z) for z in datei.read_text(encoding="utf-8").splitlines()]
        return [s for s in saetze if s["werkzeug"] == self.WERKZEUG]

    def test_text_steht_nur_im_gesperrten_ordner(self):
        kennung = self.gemeldet()
        text = f"Eingang bestätigt. {self.GEHEIM}"
        self.ok(self.entwurf("q3-po", kennung, text))
        self.assertEqual(self.fundstellen(self.GEHEIM), [str(self.pfad(kennung).relative_to(self.home))])  # auch firma.sqlite samt WAL
        self.assertEqual(self.ok(self.lesen("q3-po", kennung))["entwurf"]["text"], text)
        self.ok(sicherung.sichern())

    def test_guard_und_sandbox_sperren_den_ort(self):
        kennung = self.gemeldet()
        self.ok(self.entwurf("q3-po", kennung, self.GEHEIM))
        relativ = self.pfad(kennung).relative_to(self.home)
        self.assertIn("anfrage_freitext_verdeckt", self.guard_als("stabs-agent", "Read", file_path=str(self.pfad(kennung))))
        self.assertIn("anfrage_freitext_verdeckt", self.guard_als("stabs-agent", "Bash", command=f"cat {relativ}"))
        self.assertIn(f"./{relativ.parent}", test_sicherung._erzeugen_laden().sandbox()["filesystem"]["denyRead"])

    def test_detailprotokoll_haelt_nur_die_summe(self):
        kennung = self.gemeldet()
        eingabe = {"ticket_id": kennung, "text": f"Entwurf {self.GEHEIM}"}
        self.assertEqual(self.guard_als("q3-po", self.WERKZEUG, **eingabe), "")
        self.assertIn("probe", self.gesperrt(eingabe))
        self.assertTrue(self.ueber_mcp(eingabe).startswith("DECIDED"))
        saetze = self.saetze()
        self.assertEqual([(s["phase"], s["status"]) for s in saetze], [("pre", "erlaubt"), ("pre", "gesperrt"), ("mcp", "DECIDED")])
        for satz in saetze:
            self.assertEqual(satz["eingabe"], {"ticket_id": kennung, "nur_summe": detail.groesse_und_hash({"text": eingabe["text"]})})
        self.assertEqual(self.fundstellen(self.GEHEIM), [str(self.pfad(kennung).relative_to(self.home))])

    def ueber_mcp(self, eingabe):
        with self.als("q3-po"):
            kern.einstieg("mcp", "bus")
            parameter = {"name": "anfrage_entwurf_anlegen", "arguments": eingabe, "_meta": aufruf_anmelden("bus", "anfrage_entwurf_anlegen")}
            antwort = mcp_stdio.verarbeiten("bus", {f.werkzeug["name"]: f for f in bus.WERKZEUGE},
                                            {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": parameter})
        return antwort["result"]["content"][0]["text"]

    def test_unbekannter_argumentname_steht_nicht_im_status(self):
        kennung = self.gemeldet()
        antwort = self.ueber_mcp({"ticket_id": kennung, "text": "Entwurf", self.GEHEIM: "x"})
        self.assertTrue(antwort.startswith("REFUSED parameter_unbekannt"), antwort)
        self.assertEqual([(s["phase"], s["status"]) for s in self.saetze()], [("mcp", "REFUSED parameter_unbekannt")])
        self.assertEqual(self.fundstellen(self.GEHEIM), [])

    def gesperrt(self, eingabe):
        with mock.patch.object(guard.Pruefung, "werkzeug", side_effect=guard.Sperre("probe")):
            return self.guard_als("q3-po", self.WERKZEUG, **eingabe)

    def test_falsch_benanntes_argument_und_falscher_server_stehen_nicht_im_klartext(self):
        for werkzeug in (self.WERKZEUG, "mcp__backlog__anfrage_entwurf_anlegen"):
            for eingabe in ({"ticket_id": "TK-1", "entwurf": self.GEHEIM}, {"ticket_id": self.GEHEIM}, {self.GEHEIM: 1}, [self.GEHEIM], self.GEHEIM):
                with self.subTest(werkzeug=werkzeug, eingabe=eingabe):
                    detail.satz_schreiben(werkzeug, "pre", "erlaubt", eingabe=eingabe, kontext={"agent": "q3-po"})
        self.assertEqual(self.fundstellen(self.GEHEIM), [])

    def test_verweigerter_aufruf_steht_im_ergebnis_des_laufs_nur_als_summe(self):
        roh = {"total_cost_usd": 0.1, "permission_denials": [
            {"tool_name": self.WERKZEUG, "tool_use_id": "toolu_1", "tool_input": {"ticket_id": "TK-1", "text": self.GEHEIM}},
            {"tool_name": "Bash", "tool_use_id": "toolu_2", "tool_input": {"command": "ls"}}]}
        denials = launcher._ergebnis_lesen(json.dumps(roh), "", 0, False, 1)["permission_denials"]
        self.assertNotIn(self.GEHEIM, json.dumps(denials))
        self.assertEqual(denials[0]["tool_input"], {"ticket_id": "TK-1", "nur_summe": detail.groesse_und_hash({"text": self.GEHEIM})})
        self.assertEqual(denials[1], roh["permission_denials"][1])

    def test_andere_werkzeuge_behalten_ihre_eingabe(self):
        detail.satz_schreiben("mcp__bus__inhalt_senden", "pre", "erlaubt", eingabe={"freitext": "offen"}, kontext={"agent": "q3-po"})
        datei = detail.tagesdatei(kern.jetzt().date().isoformat())
        self.assertEqual(json.loads(datei.read_text(encoding="utf-8").splitlines()[-1])["eingabe"], {"freitext": "offen"})

    def test_fehlende_oder_veraenderte_datei_zeigt_keinen_text(self):
        kennung = self.gemeldet()
        self.ok(self.entwurf("q3-po", kennung))
        kern.json_schreiben(self.pfad(kennung), {"text": "anderer Text"})
        self.assertIsNone(self.ok(self.lesen("q3-po", kennung))["entwurf"]["text"])
        self.pfad(kennung).unlink()
        sicht = self.ok(self.lesen("q3-po", kennung))
        self.assertEqual((sicht["entwurf"]["nr"], sicht["entwurf"]["text"]), (1, None))
        self.assertIn(MARKE, sicht["text"])

    def test_unlesbare_datei_sperrt_weder_ticket_noch_liste(self):
        kennung = self.gemeldet()
        self.ok(self.entwurf("q3-po", kennung))
        for inhalt in (b"", b'{"text": "abge', b"\xff\xfe", b"[]", b"null", b"{}", b'{"text": 1}', b'{"text": "\\ud800"}'):
            with self.subTest(inhalt=inhalt):
                self.pfad(kennung).write_bytes(inhalt)
                sicht = self.ok(self.lesen("q3-po", kennung))
                self.assertEqual((sicht["entwurf"]["nr"], sicht["entwurf"]["text"]), (1, None))
                self.assertEqual([t["ticket"] for t in self.ok(self.lesen("q3-po"))["tickets"]], [kennung])

    def test_was_die_sicherung_anhielte_wird_verweigert(self):
        kennung = self.gemeldet()
        text = f"x{self.home}"  # ohne Pfadgrenze davor: `bereinigen` lässt es stehen, `scan` findet es
        self.assertNotIn(str(self.home), json.dumps(self.nein(self.entwurf("q3-po", kennung, text), "anfrage_entwurf_befund")))
        self.assertFalse(self.pfad(kennung).exists())
        self.ok(sicherung.sichern())


if __name__ == "__main__":
    unittest.main()
