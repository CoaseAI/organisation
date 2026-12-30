"""S-1506 (F-329): das Freigabe-Tor für Antworten an Externe. Je Umgehungsweg ein Negativtest mit eigenem Code.

Checked by: S-1506:k1, S-1506:k2."""
import contextlib
import io
import json
import os
import shutil
import unittest
from datetime import timedelta
from unittest import mock

import test_anfrage_eingang as eingang  # als Modul, damit dessen Testklassen hier nicht noch einmal laufen
import test_anfrage_vertraulich as vertraulich_test
import test_go as go_test

import anfrage_eingang
import anfrage_schalter
import anfrage_vertraulich
import antwort_tor
import aussen
import backlog
import cli
import kern
import takt

TEXT = "Danke für die Meldung. Wir sehen uns das an."
TRIAGE, BERATUNG = "q7-triage-1", "q8-antwort-1"


def architekt(art):
    return {"agent": "unternehmensarchitekt", "art_akteur": "agent", "fuer": "mensch:gruender", "herkunft": "chat", "beleg": "umgebung", "prozess": "cli",
            "lauf": "", "sitzung": "", "mensch": "", "auftrag": {"art": art}, "architekt_weg": "x"}


class Tor(vertraulich_test.Vertraulich):
    def setUp(self):
        super().setUp()
        self.gesendet = []

    def ticket(self, klasse="fehler", nummer=77):
        kennung = self.herein("Der Start bricht ab.", nummer)
        self.ok(self.klassifizieren(kennung, klasse, vertraulich_test.weiter.SATZ if klasse == "beratung" else ""))
        return kennung

    def entwerfen(self, kennung, agent=TRIAGE, text=TEXT):
        with self.als(agent):
            return antwort_tor.anfrage_entwurf_anlegen(kennung, text)

    def ansehen(self, kennung):
        with self.als(None):
            return antwort_tor.antwort_mensch("gruender", kennung)

    def freigeben(self, kennung, summe=None):
        summe = summe or self.ok(self.ansehen(kennung))["pruefsumme"]
        with self.als(None):
            return antwort_tor.freigeben_mensch("gruender", kennung, summe)

    def versand_an(self):
        with self.als(None):
            self.ok(anfrage_schalter.einschalten_mensch("gruender", "versand", "Probe"))

    def senden(self, kennung):
        with self.als(None):
            return antwort_tor.senden(kennung, lambda *a: self.gesendet.append(a))

    def refused(self, kennung, grund):
        with self.assertRaises(kern.Verweigert) as fehler:
            self.senden(kennung)
        self.assertEqual(fehler.exception.grund, grund)
        self.assertEqual(self.gesendet, [])

    def freigaben(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT * FROM anfrage_freigaben")]

    def entworfen(self):
        kennung = self.ticket()
        self.ok(self.entwerfen(kennung))
        return kennung


class Freigabe(Tor):
    def test_nach_der_freigabe_geht_genau_dieser_text_einmal_an_den_empfaenger(self):
        kennung = self.entworfen()
        sicht = self.ok(self.ansehen(kennung))
        self.assertEqual((sicht["text"], sicht["empfaenger"]), (TEXT, "https://github.invalid/o/r/issues/77"))
        self.ok(self.freigeben(kennung, sicht["pruefsumme"]))
        self.versand_an()
        self.senden(kennung)
        self.assertEqual(self.gesendet, [("github_issues", sicht["empfaenger"], TEXT)])
        with self.assertRaises(kern.Verweigert) as fehler:
            self.senden(kennung)
        self.assertEqual(fehler.exception.grund, "anfrage_schon_gesendet")
        self.assertEqual(len(self.gesendet), 1)
        self.nein(self.freigeben(kennung, sicht["pruefsumme"]), "anfrage_schon_gesendet")
        kette = json.dumps([e for e in self.kette() if e["art"].startswith("anfrage.")], ensure_ascii=False)
        self.assertNotIn(TEXT, kette)
        self.assertNotIn(sicht["empfaenger"], kette)

    def test_bei_mail_ist_reply_to_der_empfaenger(self):
        kennung = anfrage_eingang.annehmen("email", {"roh": eingang.mail("Der Start bricht ab.")})["ticket"]
        self.ok(self.klassifizieren(kennung, "frage"))
        self.ok(self.entwerfen(kennung))
        self.assertEqual(self.ok(self.ansehen(kennung))["empfaenger"], f"{eingang.MARKE.lower()}.antwort@absender.invalid")

    def test_versand_ohne_freigabe(self):
        kennung = self.entworfen()
        self.versand_an()
        self.refused(kennung, "anfrage_freigabe_fehlt")

    def test_versandschalter_bleibt_ausgeliefert_aus(self):
        kennung = self.entworfen()
        self.ok(self.freigeben(kennung))
        self.assertFalse(anfrage_schalter.offen("versand"))
        self.refused(kennung, "anfrage_versand_aus")

    def test_versand_nach_geaendertem_text(self):
        kennung = self.entworfen()
        self.ok(self.freigeben(kennung))
        self.versand_an()
        anfrage_vertraulich._entwurf_pfad(kennung, 1).write_text(json.dumps({"text": "Wir sagen zu."}), encoding="utf-8")
        self.refused(kennung, "anfrage_text_geaendert")

    def test_versand_nach_geaendertem_empfaenger(self):
        kennung = self.entworfen()
        self.ok(self.freigeben(kennung))
        self.versand_an()
        pfad = anfrage_eingang._satz_pfad(kennung)
        satz = json.loads(pfad.read_text(encoding="utf-8"))
        satz["absender"]["link"] = "https://github.invalid/o/r/issues/99"
        pfad.write_text(json.dumps(satz), encoding="utf-8")
        self.refused(kennung, "anfrage_empfaenger_geaendert")

    def test_alter_pruefsummenstand(self):
        kennung = self.entworfen()
        alt = self.ok(self.ansehen(kennung))["pruefsumme"]
        self.ok(self.freigeben(kennung, alt))
        self.ok(self.entwerfen(kennung, text="Neuer Stand."))
        self.versand_an()
        self.refused(kennung, "anfrage_pruefsumme_veraltet")
        self.nein(self.freigeben(kennung, alt), "anfrage_pruefsumme_veraltet")
        self.ok(self.freigeben(kennung))
        self.senden(kennung)
        self.assertEqual([g[2] for g in self.gesendet], ["Neuer Stand."])

    def test_agent_stab_sitzung_vollmacht_und_ablauf_ohne_terminal_geben_nicht_frei(self):
        kennung = self.entworfen()
        summe = self.ok(self.ansehen(kennung))["pruefsumme"]
        for agent in (TRIAGE, "q7-po", kern.STAB_AGENT, "unternehmensarchitekt"):
            with self.subTest(agent=agent), self.als(agent):
                self.nein(antwort_tor.freigeben_mensch("gruender", kennung, summe), "anfrage_freigabe_agent")
        with self.als(None), mock.patch.dict(os.environ, {"COASE_SITZUNG": "S-1"}):
            self.nein(antwort_tor.freigeben_mensch("gruender", kennung, summe), "anfrage_freigabe_sitzung")
        for art in ("chat", "dauerauftrag", "vollmacht"):
            with self.subTest(art=art), kern.im_kontext(architekt(art)):
                self.nein(antwort_tor.freigeben_mensch("gruender", kennung, summe), "anfrage_freigabe_vollmacht")
        with self.als(None), mock.patch.object(kern, "terminal_fehlt", return_value="kein_tty"):
            self.nein(antwort_tor.freigeben_mensch("gruender", kennung, summe), "anfrage_freigabe_ohne_terminal")
        with self.als(None):
            self.nein(antwort_tor.freigeben_mensch("sparring", kennung, summe), "nur_gruender_terminal")
        self.assertEqual(self.freigaben(), [])

    def test_zeitablauf_gibt_nichts_frei(self):
        kennung = self.entworfen()
        self.versand_an()
        spaeter = kern.jetzt() + timedelta(days=400)
        with mock.patch.object(kern, "jetzt", return_value=spaeter):
            anfrage_vertraulich.fristen_takt(kern.modell(), spaeter)
            takt.faellige_arbeit()
            self.refused(kennung, "anfrage_freigabe_fehlt")
        self.assertEqual(self.freigaben(), [])

    def test_ein_agent_versendet_auch_nach_der_freigabe_nicht(self):
        kennung = self.entworfen()
        self.ok(self.freigeben(kennung))
        self.versand_an()
        with self.als(TRIAGE), self.assertRaises(kern.Verweigert) as fehler:
            antwort_tor.senden(kennung, lambda *a: self.gesendet.append(a))
        self.assertEqual(fehler.exception.grund, "anfrage_versand_gesperrt")
        self.assertEqual(self.gesendet, [])

    def test_befehl(self):
        kennung = self.entworfen()
        summe = self.ok(self.ansehen(kennung))["pruefsumme"]
        aus = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(aus), contextlib.redirect_stderr(aus):
            for argumente in (["antwort", kennung], ["freigeben", kennung, "--summe", summe]):
                with contextlib.suppress(SystemExit):
                    cli.main(["anfrage", *argumente])
        self.assertIn(summe, aus.getvalue())
        self.assertEqual([f["pruefsumme"] for f in self.freigaben()], [summe])


class Entwurf(Tor):
    def test_vertrauliche_tickets_nur_q3(self):
        kennung = self.gemeldet()
        for agent in (TRIAGE, "q7-po", BERATUNG, "q8-po", "unternehmensarchitekt"):
            with self.subTest(agent=agent):
                self.nein(self.entwerfen(kennung, agent), "anfrage_entwurf_nur_q3")
        self.ok(self.entwerfen(kennung, "q3-po"))
        self.ok(self.freigeben(kennung))

    def test_q8_nur_bei_zugewiesener_beratung(self):
        fehler, beratung = self.ticket(), self.ticket("beratung", 78)
        self.nein(self.entwerfen(fehler, BERATUNG), "anfrage_nicht_zugewiesen")
        self.ok(self.entwerfen(beratung, BERATUNG))
        self.ok(self.entwerfen(beratung, TRIAGE))

    def test_vor_der_klassifikation_entwirft_niemand_und_andere_rollen_nie(self):
        kennung = self.herein()
        self.nein(self.entwerfen(kennung), "anfrage_nicht_klassifiziert")
        self.ok(self.klassifizieren(kennung, "frage"))
        self.nein(self.entwerfen(kennung, "a1-po"), "anfrage_entwurf_nur_q3")

    def test_zwischen_pruefung_und_ablage_vertraulich_geworden(self):
        kennung, ablegen = self.herein("Der Start bricht ab."), antwort_tor._ablegen

        def dazwischen(*args):
            self.ok(self.klassifizieren(kennung, "sicherheit"))
            return ablegen(*args)
        with mock.patch.object(antwort_tor, "_ablegen", dazwischen):
            self.nein(self.entwerfen(kennung), "anfrage_entwurf_nur_q3")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM anfrage_entwuerfe").fetchone()[0], 0)
        self.assertFalse(anfrage_vertraulich._entwurf_pfad(kennung, 1).exists())


class Aussenschritt(Tor):
    def anlegen(self, zweck, wirkung="kundenkontakt", agent=kern.STAB_AGENT):
        with self.als(agent):
            return aussen.aussenschritt_anlegen(art="sonstiges", bezug=self.ziel, zweck=zweck, erwartet="Notiz", bediener="gruender", wirkung=wirkung,
                                                faellig=(kern.jetzt() + timedelta(days=3)).isoformat(timespec="seconds"), ablauf="wecken",
                                                rueckzug="anleger", ergebnis_typ="befund")

    def test_kein_kundenkontakt_zum_anfrageticket_am_tor_vorbei(self):
        kennung = self.ticket()
        with self.als(kern.STAB_AGENT):
            self.ziel = self.ok(backlog.eintrag_anlegen(ebene="ziel", was="W", fuer_wen="F", wozu="Z", konsequenz="K", qualitaet="Q"))["id"]
        self.nein(self.anlegen(f"Antwort zu {kennung} per Mail schicken"), "anfrage_aussenschritt_am_tor_vorbei")
        self.nein(self.anlegen(f"Antwort zu {kennung.lower()} schicken"), "anfrage_aussenschritt_am_tor_vorbei")
        self.ok(self.anlegen(f"Stand zu {kennung} intern prüfen", "keine"))

    def test_anfrageteams_haben_auch_ohne_ticketkennung_keinen_kundenkontakt(self):
        zweck = "Der Person aus Issue 77 antworten"
        eintrag = {"id": "F-0", "team": None}
        with kern.lesen() as db:
            for von, team in (("q7-po", None), (TRIAGE, None), (BERATUNG, None), ("q3-po", None), (kern.STAB_AGENT, "Q7")):
                with self.subTest(von=von, team=team), self.assertRaises(kern.Verweigert) as fehler:
                    antwort_tor.aussenschritt_pruefen(db, "kundenkontakt", (zweck,), von, {**eintrag, "team": team})
                self.assertEqual(fehler.exception.grund, "anfrage_aussenschritt_am_tor_vorbei")
            antwort_tor.aussenschritt_pruefen(db, "kundenkontakt", (zweck,), kern.STAB_AGENT, eintrag)
            antwort_tor.aussenschritt_pruefen(db, "keine", (zweck,), TRIAGE, eintrag)

    def test_anfrageteams_beim_anlegen(self):
        """Über das Werkzeug, je Merkmal für sich: der Bezug gehört Q7 (Anleger Stab), der Anleger gehört Q7 (Bezug bei A1)."""
        zweck = "Der Person aus Issue 77 antworten"
        self.ziel, _ = self.story_gezogen("a1-autor-1")
        self.ok(self.anlegen(zweck))
        for spalte, wert, agent in (("claim_agent", TRIAGE, TRIAGE), ("team", "Q7", kern.STAB_AGENT)):
            with self.subTest(spalte=spalte):
                with kern.transaktion() as db:
                    db.execute(f"UPDATE eintraege SET {spalte} = ? WHERE id = ?", (wert, self.ziel))
                self.nein(self.anlegen(f"{zweck}, {spalte}", agent=agent), "anfrage_aussenschritt_am_tor_vorbei")


class Beginnen(go_test.GoTest, eingang.Eingang):
    """Altschritte: angelegt, bevor das Tor sie sah; die Wirkung steht darum erst nachträglich in der Tabelle."""

    def setUp(self):
        super().setUp()
        self.ticket = anfrage_eingang.annehmen("github_issues", eingang.issue("Der Start bricht ab."))["ticket"]

    def altschritt(self, art, inhalt="Guten Tag\n", name="README.md", zweck="Antwort hinausgeben"):
        quelle = self.paket(self.story, "antwort", inhalt)
        os.rename(self.home / quelle / "README.md", self.home / quelle / name)
        kennung = self.ok(self.anlegen("a1-po", self.story, zweck=zweck, art=art, paket=quelle))["id"]
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET wirkung = 'kundenkontakt' WHERE id = ?", (kennung,))
        return kennung

    def test_der_gruender_beginnt_keinen_altschritt_am_tor_vorbei(self):
        for nummer, fall in enumerate(({"zweck": f"Antwort zu {self.ticket}"}, {"inhalt": f"Zu {self.ticket}: erledigt\n"}, {"name": f"{self.ticket}.md"})):
            with self.subTest(**fall):
                kennung = self.altschritt("sonstiges", **{"zweck": f"Antwort {nummer}", **fall})
                self.nein(self.mensch(aussen.beginnen_mensch, "gruender", kennung), "anfrage_aussenschritt_am_tor_vorbei")
                self.assertEqual(self.zeile(kennung)["status"], "anfrage")
            shutil.rmtree(self.home / "werkstatt" / self.story / "web" / "antwort")
        self.ok(self.mensch(aussen.beginnen_mensch, "gruender", self.altschritt("sonstiges")))

    def test_go_pruefung_des_stabs_beginnt_keinen_altschritt_am_tor_vorbei(self):
        self.ok(self.go_vorab())
        kennung = self.altschritt("go", f"Zu {self.ticket}: erledigt\n")
        self.nein(self.vermerk(kennung), "anfrage_aussenschritt_am_tor_vorbei")
        zeile = self.zeile(kennung)
        self.assertEqual((zeile["status"], zeile["go_sha256"], zeile["go_pruefung"]), ("anfrage", "", ""))
        self.ok(self.vermerk(kennung, "einwand"))  # ein Befund bleibt möglich

    def test_go_pruefung_ohne_ticket_beginnt(self):
        self.ok(self.go_vorab())
        self.assertEqual(self.ok(self.vermerk(self.altschritt("go")))["status"], "in_arbeit")

    def test_dateiname_im_paketordner_nennt_das_ticket(self):
        quelle = self.paket(self.story, "antwort")
        os.rename(self.home / quelle / "README.md", self.home / quelle / f"{self.ticket}.md")
        self.nein(self.anlegen("a1-po", self.story, art="sonstiges", paket=quelle, wirkung="kundenkontakt"), "anfrage_aussenschritt_am_tor_vorbei")


if __name__ == "__main__":
    unittest.main()
