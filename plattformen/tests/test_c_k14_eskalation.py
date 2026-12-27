"""Z-40 k14: Eskalation. S-597 (H-26): das Diagnosepaket vor dem Konsequenzimpuls und vor jeder Eskalation.
S-598 (H-42, H-45 Teil C-E2): Frist je Runde, Antwortcode und Abschluss. Die Antwortcodes sind Werte der Fixture, ausgeliefert ist die Liste leer.
S-599 (D-18, F-4): Fristen ruhen bei STOP und bei Sperre der Zielmittel, ein Claim überlebt keinen STOP. Fristen und Beträge sind Werte der Fixture.

Dateiname in test_[a-j]*.py (Suite org-plattform)."""
import contextlib
import copy
import hashlib
import io
import json
import os
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from test_aussen import AussenTest
from test_c_k3_automat import AutomatTest
from test_is_alive_eskalation import Grundlage, vor
from test_staffel import Uhr

import adhoc
import aussen
import backlog
import buchung
import bus
import controlling
import dashboard
import diagnosepaket
import eskalation
import fristuhr
import is_alive
import is_alive_wecken
import kern
import launcher
import menschwarten
import planung
import rahmen
import retro_kaskade
import sicherung
import takt
import tickets
import ziel_ausgang


class Paket:
    def pakete(self, anlass=None):
        with kern.lesen() as db:
            alle = [dict(z) for z in db.execute("SELECT * FROM diagnosepakete ORDER BY rowid")]
        for z in alle:
            self.assertEqual(z["sha256"], hashlib.sha256(z["inhalt"].encode("utf-8")).hexdigest())
            z["inhalt"] = json.loads(z["inhalt"])
        return [z for z in alle if anlass in (None, z["anlass"])]

    def bauen(self, vorgang, anlass="eskalation"):
        with kern.lesen() as db:
            return diagnosepaket.bauen(db, vorgang, anlass)

    def lauf_rot(self, story, kennung, ergebnis="rot", kriterium="s1", produkt="p", version=1):
        with kern.transaktion() as db:
            db.execute("INSERT INTO prueflaeufe (id, story, runde, kriterium, version, pruefung, produkt, commit_hash, ergebnis, grund, ausgabe, dauer_ms, ts) "
                       "VALUES (?, ?, 1, ?, ?, 'unittest', ?, 'abc', ?, 'exit 1', 'geheime Ausgabe', 5, ?)",
                       (kennung, story, kriterium, version, produkt, ergebnis, kern.jetzt_iso()))


class VorImpuls(Paket, AutomatTest):
    def test_diagnosepaket_vor_impuls(self):
        """Vor dem Weckruf der Einheit, vor dem Impuls und vor der Eskalation liegt je ein Paket, entstanden vor der Nachricht bzw. dem Impuls."""
        self.einschalten()
        story = self.story_bereit()
        self.runden(story, 2)
        self.lauf_rot(story, "PR-91")
        dabei = []
        echt = bus._journal

        def beobachten(db, nachricht, ereignis, *rest):
            dabei.append(db.execute("SELECT COUNT(*) FROM diagnosepakete").fetchone()[0])
            return echt(db, nachricht, ereignis, *rest)

        with mock.patch.object(bus, "_journal", beobachten):
            self.assertEqual(self.durchgang(), [(story, "impuls")])
        self.assertEqual(dabei, [1, 1], "das Paket liegt vor jeder der zwei Nachrichten")
        (paket,) = self.pakete("impuls")
        self.assertEqual((paket["gegenstand"], paket["bezug"], paket["inhalt"]["eintrag"]["status"]), (story, "", "zurueck"))
        self.assertEqual([p["id"] for p in paket["inhalt"]["pruefungen_rot"]], ["PR-91"])
        self.assertEqual([r["art"] for r in paket["inhalt"]["rueckgaben"]], ["sonstiges", "sonstiges"])
        daten = self.letzter("konsequenz.schritt")["daten"]
        self.assertEqual((daten["diagnosepaket"], daten["paket_sha256"]), (paket["id"], paket["sha256"]))
        texte = [z[0] for z in self.zeilen("SELECT inhalt FROM nachrichten WHERE vorgang = ? AND code = 'auftrag_an' AND von = 'plattform'", story)]
        self.assertEqual([(paket["id"] in t, paket["sha256"] in t, "PR-91" in t) for t in texte], [(True, True, True)] * 2)

        echt_zum = adhoc.zum_konsequenzimpuls
        with mock.patch.object(adhoc, "zum_konsequenzimpuls", side_effect=lambda db, akteur, neu, s, tasks: (
                self.assertEqual(diagnosepaket.lesen(db, neu)["inhalt"]["gegenstand"], s), echt_zum(db, akteur, neu, s, tasks))[1]) as gerufen:
            impuls = self.impuls(story, self.ADHOC)
        gerufen.assert_called_once()
        self.assertEqual([p["bezug"] for p in self.pakete("impuls")], ["", impuls])
        self.assertEqual(self.letzter("konsequenz.impuls")["daten"]["diagnosepaket"], self.pakete("impuls")[1]["id"])

        vorher = []

        def mit_paket(db, nachricht, ereignis, *rest):
            vorher.append((nachricht, (diagnosepaket.lesen(db, nachricht) or {}).get("inhalt", {}).get("gegenstand")))
            return echt(db, nachricht, ereignis, *rest)

        with mock.patch.object(bus, "_journal", mit_paket), kern.transaktion() as db:
            nachricht = bus.systemnachricht(db, "takt", "gruender", "escalation.raise", story, "x", decke="ask")
        self.assertEqual(vorher, [(nachricht, story)], "das Paket liegt vor der Eskalation")
        (paket,) = self.pakete("eskalation")
        self.assertEqual((paket["bezug"], [p["id"] for p in paket["inhalt"]["pruefungen_rot"]]), (nachricht, ["PR-91"]))

    def test_negativ_verweigerter_impuls_und_andere_konsequenz_legen_kein_paket_an(self):
        self.einschalten()
        story = self.story_bereit()
        self.runden(story, 1)
        self.assertEqual(self.durchgang(), [(story, "iteration")])
        self.impuls_verweigert("status_falsch", story, self.ADHOC)
        self.runden(story, 1)
        self.impuls_verweigert("pflichtfeld_leer:adhoc", story)
        self.assertEqual(self.pakete(), [])

    def test_negativ_gescheiterter_weckruf_laesst_kein_paket_zurueck(self):
        self.einschalten()
        story = self.story_bereit()
        self.runden(story, 2)
        with mock.patch.object(bus, "plattform_senden", side_effect=kern.Verweigert("empfaenger_unbekannt")), self.assertRaises(kern.Verweigert):
            self.durchgang()
        self.assertEqual((self.pakete(), self.zeilen("SELECT * FROM konsequenz_schritte")), ([], []))

    def test_negativ_ausgeschaltet_kein_paket(self):
        story = self.story_bereit()
        self.runden(story, 2)
        self.assertEqual((self.durchgang(), self.pakete()), ([], []))


class Gegenmessung(Paket, Grundlage):
    """S-1337 (ADR 145, k1 c und d): Gegenmessungen (`fehler`/`nur_gegenmessung`) unter `messlaeufe_rot`."""

    def laeufe(self, stand, gezogen="gruen"):
        """Der gezogene Lauf ML-1 (Zustand `gezogen`), danach seine Gegenmessung ML-2 mit dem Stand der Stichprobe."""
        self.story()
        with kern.transaktion() as db:
            for kennung, zustand, grund in (("ML-1", gezogen, ""), ("ML-2", "fehler", "nur_gegenmessung")):
                db.execute("INSERT INTO messlaeufe (id, story, runde, team, pruefung, produkt, commit_hash, auswahl, zustand, grund, vergleich, angefordert, "
                           "angefordert_von) VALUES (?, 'S-1', 1, 'A1', 'unittest', 'p', 'abc', '', ?, ?, '', ?, 'takt')", (kennung, zustand, grund, kern.jetzt_iso()))
            db.execute("INSERT INTO messlauf_stichproben (messlauf, rechner, epoche, gezogen, ergebnis, grund, gegen, stand) "
                       "VALUES ('ML-1', 'r1', '1', 1, 'gruen', '', 'ML-2', ?)", (stand,))
        return self.bauen("S-1")["messlaeufe_rot"]

    def test_s1337_c_gleiche_stichprobe_ist_nicht_rot(self):
        self.assertEqual(self.laeufe("gleich"), [])

    def test_s1337_c_negativ_gegenmessung_verdeckt_keinen_roten_lauf(self):
        self.assertEqual([z["id"] for z in self.laeufe("gleich", gezogen="rot")], ["ML-1"])

    def test_s1337_d_abweichende_stichprobe_mit_hinweis(self):
        self.assertEqual([(z["id"], z.get("hinweis")) for z in self.laeufe("abweichend")], [("ML-2", "Gegenmessung weicht ab")])

    def test_s1337_d_negativ_ohne_vergleich_bleibt_gelistet_ohne_hinweis(self):
        self.assertEqual([(z["id"], z.get("hinweis")) for z in self.laeufe("ohne_gegenmessung")], [("ML-2", None)])


class VorEskalation(Paket, Grundlage):
    def test_is_alive_eskaliert_nur_mit_paket(self):
        self.story()
        self.lauf_rot("S-1", "PR-91")
        self.reagieren()
        self.assertEqual(self.pakete(), [], "ein Weckruf ist keine Eskalation")
        self.abstand_vergeht()
        self.reagieren()
        (paket,) = self.pakete("eskalation")
        with kern.lesen() as db:
            nachricht = db.execute("SELECT id FROM nachrichten WHERE code = 'escalation.raise'").fetchone()["id"]
        self.assertEqual((paket["bezug"], paket["gegenstand"], [p["id"] for p in paket["inhalt"]["pruefungen_rot"]]), (nachricht, "S-1", ["PR-91"]))
        with self.als("a1-po"):
            (gelesen,) = [n for n in self.ok(bus.eingang())["nachrichten"] if n["id"] == nachricht]
        self.assertEqual(gelesen["diagnosepaket"]["sha256"], paket["sha256"])

    def test_paket_auch_vor_der_eskalation_eines_agenten_und_einer_systemnachricht(self):
        self.story()
        with self.als("a1-autor-1"):
            kennung = self.ok(bus.code_senden("a1-po", "escalation.raise", "S-1"))["id"]
        with kern.transaktion() as db:
            andere = bus.systemnachricht(db, "takt", "gruender", "escalation.raise", "aussen_frist:AS-9", "x", decke="ask")
            bus.systemnachricht(db, "takt", "gruender", "info.share", "S-1", "x")
        self.assertEqual([(p["bezug"], p["gegenstand"], p["inhalt"]["eintrag"] is None) for p in self.pakete()],
                         [(kennung, "S-1", False), (andere, "AS-9", True)])

    def test_negativ_ohne_paket_keine_eskalation(self):
        self.story()
        with mock.patch.object(diagnosepaket, "vorlegen", side_effect=RuntimeError("Paket scheitert")), self.assertRaises(RuntimeError):
            with kern.transaktion() as db:
                bus.plattform_senden(db, "plattform", "T-PO", "escalation.raise", "S-1", "x")
        self.assertEqual(self.nachrichten(), [])

    def test_ein_unlesbarer_teil_wird_benannt_und_haelt_die_eskalation_nicht_auf(self):
        self.story()
        with mock.patch.dict(diagnosepaket.TEILE, {"verweigerungen": mock.Mock(side_effect=ValueError("formlos"))}), kern.transaktion() as db:
            bus.plattform_senden(db, "plattform", "T-PO", "escalation.raise", "S-1", "x")
        (paket,) = self.pakete()
        self.assertEqual((paket["inhalt"]["unlesbar"], "verweigerungen" in paket["inhalt"]), (["verweigerungen"], False))


class Inhalt(Paket, Grundlage):
    def test_nur_der_letzte_lauf_und_ohne_freitext(self):
        self.story()
        self.lauf_rot("S-1", "PR-91")
        self.lauf_rot("S-1", "PR-92", kriterium="s2")
        self.lauf_rot("S-1", "PR-93", "gruen")
        paket = self.bauen("S-1")
        self.assertEqual([p["id"] for p in paket["pruefungen_rot"]], ["PR-92"])
        self.assertNotIn("geheime Ausgabe", json.dumps(paket))

    def test_nur_die_geltende_fassung_eines_kriteriums(self):
        self.story()
        self.lauf_rot("S-1", "PR-91")
        with kern.transaktion() as db:
            for version in (1, 2):
                db.execute("INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, gesetzt_von, ts) VALUES ('S-1', 's1', ?, 'm', 'ausfuehren', 'a1-po', 't')",
                           (version,))
        self.assertEqual(self.bauen("S-1")["pruefungen_rot"], [], "der rote Lauf gehört zur abgelösten Fassung")
        self.lauf_rot("S-1", "PR-92", version=2)
        self.assertEqual([p["id"] for p in self.bauen("S-1")["pruefungen_rot"]], ["PR-92"])

    def test_antrag_und_verb_fuehren_zur_sache_ohne_freitext(self):
        self.story()
        self.lauf_rot("S-1", "PR-91")
        text = "Freitext eines Agenten"
        with kern.transaktion() as db:
            for kennung, gegenstand in (("A-91", {"eintrag": "S-1", "grund": text}), ("A-92", {"regel": text}), ("A-93", {"planung": "PL-7", "grund": text})):
                db.execute("INSERT INTO freigaben (id, art, gegenstand, was, warum, risiko, rollback, nachweis, von, status, erstellt) "
                           "VALUES (?, 'kriterium', ?, 'w', 'w', 'r', 'r', 'n', 'a1-po', 'offen', 't')", (kennung, json.dumps(gegenstand)))
            for kennung, gegenstand in (("V-91", text), ("V-92", "S-1"), ("V-93", "")):
                db.execute("INSERT INTO verben (id, verb, gegenstand, kette, lauf, einheit, grund, daten, agent, instanz, status, ts) "
                           "VALUES (?, 'inform', ?, '', '', '', 'g', '{}', 'a1-po', '1', 'x', 't')", (kennung, gegenstand))
        for vorgang, sache in (("A-91", "S-1"), ("A-92", "A-92"), ("A-93", "PL-7"), ("V-91", "V-91"), ("V-92", "S-1"), ("V-93", "V-93"), ("AS-99", "AS-99"),
                               ("aussen_frist:A-91", "S-1")):
            with self.subTest(vorgang=vorgang):
                paket = self.bauen(vorgang)
                self.assertEqual((paket["gegenstand"], [p["id"] for p in paket["pruefungen_rot"]]), (sache, ["PR-91"] if sache == "S-1" else []))
                self.assertNotIn(text, json.dumps(paket))

    def test_kriterium_einwand_verweigerung_und_wartezeit(self):
        self.story()
        ts = kern.jetzt_iso()
        with kern.transaktion() as db:
            for version in (1, 2):
                db.execute("INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, gesetzt_von, ts) VALUES ('S-1', 's1', ?, 'm', 'urteil', 'a1-po', ?)",
                           (version, ts))
            for kennung, version, status in (("KE-91", 1, "nicht_erfuellt"), ("KE-92", 2, "erfuellt"), ("KE-93", 2, "nicht_erfuellt")):
                db.execute("INSERT INTO kriterium_ergebnisse (id, eintrag, schluessel, version, status, quelle, beleg, von, ts) "
                           "VALUES (?, 'S-1', 's1', ?, ?, 'abnahme', 'b', 'a1-po', ?)", (kennung, version, status, ts))
            for kennung, art, geschlossen in (("BF-91", "einwand", None), ("BF-92", "einwand", ts), ("BF-93", "hinweis", None)):
                db.execute("INSERT INTO befunde (id, eintrag, runde, art, kriterium, beleg, text, sicherheit, agent, ts, geschlossen) "
                           "VALUES (?, 'S-1', 1, ?, 's1', 'b', 'Freitext eines Agenten', 0, 'a1-teamcoach', ?, ?)", (kennung, art, ts, geschlossen))
            for run, abgelehnt in (("R-91", "[]"), ("R-92", '[{"tool_name": "Bash", "tool_input": {"command": "geheim"}}]')):
                db.execute("INSERT INTO laeufe (run, agent, instanz, modell, org_version, story, kette, ziel, topf, einheit, team, start, ende, dauer_ms, turns, kosten_usd, "
                           "is_error, permission_denials) VALUES (?, 'a1-autor-1', '1', 'm', '1', 'S-1', '', '', '', 'A', 'A1', ?, ?, 1, 1, 0, 0, ?)", (run, ts, ts, abgelehnt))
            db.execute("INSERT INTO wartezeiten (gegenstand, grund, von_durchgang, bis_durchgang, von, bis) VALUES ('S-1', 'kein_freier_ut', 1, 2, ?, ?)", (ts, ts))
        paket = self.bauen("S-1")
        self.assertEqual([k["id"] for k in paket["kriterien_verfehlt"]], ["KE-93"])
        self.assertEqual([b["id"] for b in paket["einwaende_offen"]], ["BF-91"])
        self.assertEqual(paket["verweigerungen"], [{"run": "R-92", "werkzeuge": ["Bash"], "faehigkeiten": []}])
        self.assertEqual([w["grund"] for w in paket["wartezeiten"]], ["kein_freier_ut"])
        self.assertEqual(paket["unlesbar"], [])
        for text in ("Freitext eines Agenten", "geheim"):
            self.assertNotIn(text, json.dumps(paket))

    def test_gleicher_stand_gleicher_hash_und_grenze_je_teil(self):
        self.story()
        for n in range(diagnosepaket.HOECHSTENS + 2):
            self.lauf_rot("S-1", f"PR-{100 + n}", kriterium=f"s{n}")
        with kern.transaktion() as db:
            eins, zwei = (diagnosepaket.vorlegen(db, "S-1", "eskalation") for _ in range(2))
        self.assertEqual(eins["sha256"], zwei["sha256"])
        self.assertEqual((len(eins["inhalt"]["pruefungen_rot"]), eins["inhalt"]["weitere"]), (diagnosepaket.HOECHSTENS, {"pruefungen_rot": 2}))

    def test_negativ_unbekannter_anlass(self):
        with self.assertRaises(kern.Verweigert) as r:
            self.bauen("S-1", "sonst")
        self.assertEqual(r.exception.grund, "anlass_ungueltig")


# --- S-598: Frist, Antwortcode und Abschluss ---------------------------------------

CODE, ANDERER = "delegate.task.done", "info.request.clarification"
ARCHITEKT = "unternehmensarchitekt"


class Frist(Uhr, Grundlage):
    def setUp(self):
        super().setUp()
        self.uhr_stellen()
        self.story()

    def daten(self, **werte):
        """Die Daten der Staffel mit Werten der Fixture."""
        daten = copy.deepcopy(is_alive.laden()) | werte
        datei = Path(self.home) / "is_alive_k14.json"
        datei.write_text(json.dumps(daten), encoding="utf-8")
        ersatz = mock.patch.object(is_alive, "DATEI", datei)
        ersatz.start()
        self.addCleanup(ersatz.stop)

    def mit_codes(self, *codes):
        self.daten(eskalation_abschluss={"antwortcodes": list(codes or (CODE, "task.misdirected"))})

    def eskalieren(self, gegenstand="S-1", grund="steht"):
        with kern.transaktion() as db:
            return eskalation.eskalieren(db, gegenstand, grund, kern.modell())

    def alle(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT * FROM eskalationen ORDER BY rowid")]

    def abgelaufen(self):
        with kern.lesen() as db:
            return eskalation.abgelaufen(db)

    def abschliessen(self, kennung, ausgang="geloest", code=CODE, akteur="a1-po"):
        with kern.transaktion() as db:
            return eskalation.abschliessen(db, kennung, ausgang, code, akteur)

    def verweigert(self, grund, ruf, *args, **kwargs):
        with self.assertRaises(kern.Verweigert) as r:
            ruf(*args, **kwargs)
        self.assertEqual(r.exception.grund, grund)

    def status(self, wert, kennung="S-1"):
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = ? WHERE id = ?", (wert, kennung))

    def frist_der_nachricht(self, kennung):
        with kern.lesen() as db:
            return db.execute("SELECT frist FROM nachrichten WHERE id = ?", (kennung,)).fetchone()["frist"]

    def beim_menschen(self, gegenstand="S-1"):
        return mock.patch("menschwarten.liste", return_value=[{"bezug": gegenstand, "kennung": "AS-9"}])

    def test_frist_und_antwortcode(self):
        """Frist je Runde aus den Daten der Stufe, an Eskalation und Nachricht; beantwortet wird nur mit einem festgelegten Antwortcode.
        Erwartung geändert (Nacharbeit): Die Antwort auf die laufende Runde ist der Abschluss, sonst gäbe es im Betrieb keinen."""
        self.mit_codes()
        with self.beim_menschen():
            kennung = self.eskalieren()
        (zeile,) = self.alle()
        bis = (self.zeit.replace(microsecond=0)).isoformat()
        self.assertEqual((zeile["id"], zeile["stufe"], zeile["runde"], zeile["frist"], zeile["empfaenger"], zeile["seit"]), (kennung, 1, 1, "mensch:1440", "a1-po", bis))
        self.assertEqual((kern.zeit_lesen(zeile["frist_bis"]) - kern.zeit_lesen(zeile["seit"])).total_seconds(), 1440 * 60)
        self.assertEqual(self.frist_der_nachricht(zeile["nachricht"]), zeile["frist_bis"])
        self.um(1439)
        self.assertEqual(self.abgelaufen(), [])
        self.um(1)
        self.assertEqual(self.abgelaufen(), [kennung])
        with self.als("a1-po"):
            for code, grund in (("info.share", "antwortcode_unbekannt"), (ANDERER, "antwortcode_unbekannt")):
                self.nein(bus.erledigen(zeile["nachricht"], code), grund)
            self.assertEqual((self.alle()[0]["antwort_code"], self.eskalationen()[0]["status"]), ("", "offen"))
            self.ok(bus.erledigen(zeile["nachricht"], CODE))
        (zeile,) = self.alle()
        self.assertEqual((zeile["antwort_code"], zeile["ausgang"], bool(zeile["ende"])), (CODE, "geloest", True))
        daten = self.letzter("eskalation.abschliessen")["daten"]
        self.assertEqual((daten["id"], daten["akteur"]), (kennung, "a1-po"))

    def auftrag(self, agent="a1-po"):
        with kern.lesen() as db:
            return takt.auftrag_eingang(db, agent)

    def andere_nachricht(self, an="a1-po", code="info.share"):
        with kern.transaktion() as db:
            return bus.systemnachricht(db, "takt", an, code, "S-1")

    def test_s1335_auftrag_nennt_bei_eskalation_nur_antwortcodes(self):
        """S-1335 k1 (a): Sind nur Eskalationen offen, nennt der Auftrag zum Eingang die Antwortcodes und nicht `info.share`."""
        self.mit_codes()
        with self.beim_menschen():
            self.eskalieren()
        (nachricht,) = [z["nachricht"] for z in self.alle()]
        auftrag = self.auftrag()
        self.assertNotIn("info.share", auftrag)
        for teil in (nachricht, f"`{CODE}`", "`task.misdirected`"):
            self.assertIn(teil, auftrag)

    def test_s1335_auftrag_gemischt_laesst_info_share_nur_fuer_die_anderen(self):
        """S-1335 k1 (a), (c): Neben anderen Nachrichten bleibt `info.share` für diese, die Eskalation steht mit ihren Codes dabei; der Takt gibt den Auftrag weiter."""
        self.mit_codes()
        with self.beim_menschen():
            self.eskalieren()
        self.andere_nachricht(code=bus.AUFTRAG)  # weckt den Eingang; eine Kenntnisnachricht allein täte es nicht (S-419)
        with kern.transaktion() as db:  # der Takt liest den Ablauf jedes Claims
            db.execute("UPDATE eintraege SET claim_ablauf = ? WHERE id = 'S-1'", (kern.in_minuten(60),))
        auftrag = self.auftrag()
        self.assertIn("ohne Eskalation nichts weiter zu tun, mit Code `info.share`", auftrag)
        self.assertIn(f"einem dieser Antwortcodes: `{CODE}`", auftrag)
        self.assertEqual([a["auftrag"] for a in takt.faellige_arbeit()[0] if a["art"] == "eingang" and a["agent"] == "a1-po"], [auftrag])

    def test_s1335_eingang_nennt_nur_angenommene_codes(self):
        """S-1335 k1 (b): Der Eingang nennt an der Eskalation nur Codes, die `erledigen` dort annimmt; eine Kenntnisnahme in den Daten fällt heraus."""
        self.mit_codes("info.share", CODE)
        with self.beim_menschen():
            self.eskalieren()
        andere = self.andere_nachricht()
        with self.als("a1-po"):
            nachrichten = {n["id"]: n for n in self.ok(bus.eingang())["nachrichten"]}
            (eskaliert,) = [n for k, n in nachrichten.items() if k != andere]
            self.assertEqual(eskaliert["antwortcodes"], [CODE])
            self.assertIn(CODE, eskaliert["antwort_hinweis"])
            self.assertNotIn("info.share", eskaliert["antwort_hinweis"])
            self.assertNotIn("antwortcodes", nachrichten[andere])
            self.nein(bus.erledigen(eskaliert["id"], "info.share"), "antwortcode_keine_antwort")  # (e): die Prüfung bleibt
            self.ok(bus.erledigen(eskaliert["id"], eskaliert["antwortcodes"][0]))
        self.assertEqual(self.auftrag(), takt.AUFTRAG_EINGANG)

    def test_s1335_negativ_ohne_eskalation_oder_codes_wie_bisher(self):
        """S-1335 k1 (c): Ohne Eskalation und ohne festgelegte Codes bleiben Auftrag und Eingang wie bisher."""
        self.mit_codes()
        self.andere_nachricht()
        self.assertEqual(self.auftrag(), takt.AUFTRAG_EINGANG)
        self.daten(eskalation_abschluss={"antwortcodes": [], "onhold_code": ""})
        with self.beim_menschen():
            self.eskalieren()
        self.assertEqual(self.auftrag(), takt.AUFTRAG_EINGANG)
        with self.als("a1-po"):
            self.assertEqual([n for n in self.ok(bus.eingang())["nachrichten"] if "antwortcodes" in n or "antwort_hinweis" in n], [])

    def weiter(self):
        with kern.im_kontext(kern.plattform_kontext("takt")):
            eskalation.weiterstufen()
        (zeile,) = self.alle()
        return zeile["stufe"], zeile["runde"], zeile["empfaenger"]

    def test_nach_der_frist_geht_sie_an_die_naechste_stufe(self):
        self.mit_codes()
        with self.beim_menschen():
            self.eskalieren()
            self.um(1439)
            self.assertEqual(self.weiter(), (1, 1, "a1-po"))
            self.um(1)
            self.assertEqual(self.weiter(), (2, 2, "einheit-a-po"))
            self.assertEqual(self.weiter(), (2, 2, "einheit-a-po"), "die neue Runde hat ihre eigene Frist")
            self.um(1440)
            self.assertEqual(self.weiter(), (3, 3, "stabs-agent"))
            self.um(1440)
            self.assertEqual(self.weiter(), (3, 3, "stabs-agent"), "nach der letzten Stufe nichts")
        self.assertEqual([n["an"] for n in self.eskalationen()], ["a1-po", "einheit-a-po", "stabs-agent"])
        self.assertEqual(self.letzter("eskalation.weiterstufen")["daten"]["stufe"], 3)

    def test_negativ_ohne_antwortcodes_stuft_nichts_weiter(self):
        self.daten(eskalation_abschluss={"antwortcodes": [], "onhold_code": ""})  # S-869: ausgeliefert sind Codes gesetzt, hier der leere Fall
        with self.beim_menschen():
            self.eskalieren()
            self.um(5000)
            self.assertEqual(self.weiter(), (1, 1, "a1-po"))
        self.assertEqual((len(self.eskalationen()), self.letzter("eskalation.weiterstufen")), (1, None))

    def test_negativ_vor_den_antwortcodes_beantwortet_geht_nichts_weiter(self):
        self.daten(eskalation_abschluss={"antwortcodes": [], "onhold_code": ""})  # S-869: ausgeliefert sind Codes gesetzt, hier der leere Fall
        with self.beim_menschen():
            self.eskalieren()
            with self.als("a1-po"):
                self.ok(bus.erledigen(self.alle()[0]["nachricht"], CODE))
            self.assertEqual(self.alle()[0]["ende"], "", "ohne Codes kein Abschluss")
            self.um(1440)
            self.mit_codes()
            self.assertEqual(self.weiter(), (1, 1, "a1-po"))
        self.assertIsNone(self.letzter("eskalation.weiterstufen"))

    def test_negativ_nie_an_sich_selbst_und_kein_ersatz(self):
        zeilen = copy.deepcopy(is_alive.laden()["eskalation"])
        zeilen[1]["ziel"] = zeilen[0]["ziel"]
        self.daten(eskalation=zeilen, eskalation_abschluss={"antwortcodes": [CODE]})
        with self.beim_menschen():
            self.eskalieren()
            self.um(1440)
            with mock.patch.object(eskalation, "empfaenger", side_effect=kern.Verweigert("empfaenger_unbekannt")):
                self.assertEqual(self.weiter(), (1, 1, "a1-po"))
            self.assertEqual(self.weiter()[::2], (3, "stabs-agent"))

    def test_negativ_am_ende_des_gegenstands_geht_nichts_weiter(self):
        self.mit_codes()
        with self.beim_menschen():
            self.eskalieren()
            with kern.transaktion() as db:
                db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = 'S-1'")
            self.um(1440)
            self.assertEqual(self.weiter(), (1, 1, "a1-po"))

    def test_der_takt_stuft_weiter(self):
        self.mit_codes()
        with self.beim_menschen():
            self.eskalieren()
        self.um(1440)
        with mock.patch.object(takt, "faellige_arbeit", return_value=([], [])), mock.patch.object(takt, "_is_alive_reagieren", return_value=[]):
            self.ok(takt.einmal())
        self.assertEqual(self.alle()[0]["stufe"], 2)

    def test_eskalation_abschluss(self):
        self.mit_codes()
        kennung = self.eskalieren()
        antwort = self.abschliessen(kennung)
        (zeile,) = self.alle()
        self.assertEqual((zeile["ausgang"], zeile["antwort_code"], zeile["ende"], antwort["ende"]), ("geloest", CODE, zeile["ende"], zeile["ende"]))
        self.assertTrue(zeile["ende"])
        self.assertEqual([n["status"] for n in self.eskalationen()], ["erledigt"])
        daten = self.letzter("eskalation.abschliessen")["daten"]
        self.assertEqual((daten["id"], daten["ausgang"], daten["antwort_code"], daten["akteur"]), (kennung, "geloest", CODE, "a1-po"))
        self.verweigert("eskalation_beendet", self.abschliessen, kennung)
        neu = self.eskalieren()
        self.assertEqual([(z["id"], z["stufe"], z["runde"]) for z in self.alle()], [(kennung, 1, 1), (neu, 1, 1)], "nach dem Abschluss beginnt sie von vorn")

    def test_abschluss_in_onhold_nur_durch_die_plattform_und_nur_im_endzustand(self):
        self.mit_codes()
        kennung = self.eskalieren()
        self.verweigert("ausgang_passt_nicht", self.abschliessen, kennung, "onhold", CODE, "takt")
        self.status("onhold")
        self.verweigert("nicht_empfaenger", self.abschliessen, kennung, "onhold", CODE, "a1-po")
        self.verweigert("ausgang_passt_nicht", self.abschliessen, kennung)
        self.abschliessen(kennung, "onhold", CODE, "takt")
        self.assertEqual(self.alle()[0]["ausgang"], "onhold")

    def test_antwort_an_einem_gegenstand_in_onhold_schliesst_in_onhold(self):
        self.mit_codes()
        self.eskalieren()
        self.status("onhold")
        with self.als("a1-po"):
            self.ok(bus.erledigen(self.alle()[0]["nachricht"], CODE))
        self.assertEqual([(z["ausgang"], bool(z["ende"])) for z in self.alle()], [("onhold", True)])
        self.assertEqual(self.letzter("eskalation.abschliessen")["daten"]["akteur"], "takt")

    def test_abschluss_erledigt_die_nachrichten_aller_runden(self):
        self.mit_codes()
        kennung = self.eskalieren()
        erste = self.alle()[0]["nachricht"]
        self.eskalieren()
        with self.als("a1-po"):
            self.nein(bus.erledigen(erste, "info.share"), "antwortcode_unbekannt")
        with self.als("einheit-a-po"):
            self.ok(bus.erledigen(self.alle()[0]["nachricht"], CODE))
        self.assertEqual([(z["id"], z["ausgang"]) for z in self.alle()], [(kennung, "geloest")])
        with kern.lesen() as db:
            codes = [z[0] for z in db.execute("SELECT erledigt_code FROM nachrichten WHERE code = 'escalation.raise' AND status = 'erledigt' ORDER BY rowid")]
        self.assertEqual(codes, [bus.MITWISSEN, CODE])

    def test_negativ_antwort_auf_eine_fruehere_runde_schliesst_nichts(self):
        self.mit_codes()
        self.eskalieren()
        erste = self.alle()[0]["nachricht"]
        self.eskalieren()
        with self.als("a1-po"):
            self.ok(bus.erledigen(erste, CODE))
        self.assertEqual([(z["stufe"], z["empfaenger"], z["antwort_code"], z["ende"]) for z in self.alle()], [(2, "einheit-a-po", "", "")])

    def is_alive_eskaliert(self):
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET runde = runde + 1 WHERE id = 'S-1'")
        self.reagieren()
        self.um(11)
        self.assertEqual([r["reaktion"] for r in self.reagieren()], ["eskaliert"])

    def test_die_staffel_faellt_nie_zurueck(self):
        """Is-alive sendet immer an die erste Stufe; die laufende bleibt, auch ihre Frist, und der Abschluss bleibt beim Empfänger der laufenden."""
        self.mit_codes()
        for _ in range(2):
            self.eskalieren()
        for stufe, empfaenger in ((2, "einheit-a-po"), (3, kern.STAB_AGENT)):
            with self.subTest(stufe=stufe):
                vorher = self.alle()
                self.assertEqual([(z["stufe"], z["empfaenger"]) for z in vorher], [(stufe, empfaenger)])
                self.is_alive_eskaliert()
                self.assertEqual(self.alle(), vorher)
                daten = self.letzter("bus.plattform_senden")["daten"]
                self.assertEqual((daten["an"], daten["stufe"], daten["eskalationsrunde"], daten["ohne_runde"]), ("a1-po", stufe, stufe, True))
                self.assertEqual(self.frist_der_nachricht(daten["id"]), "")
            if stufe == 2:
                self.eskalieren()
        self.verweigert("letzte_stufe", self.eskalieren)
        self.abschliessen(vorher[0]["id"], akteur=kern.STAB_AGENT)
        self.assertEqual({n["status"] for n in self.eskalationen()}, {"erledigt"})

    def test_ungueltige_daten_werfen_die_staffel_nicht_zurueck(self):
        self.eskalieren()
        self.eskalieren()
        vorher = self.alle()
        self.daten(eskalation=[{"ziel": "T-PO", "code": "escalation.raise"}])
        with kern.transaktion() as db:
            bus.plattform_senden(db, "plattform", "T-PO", "escalation.raise", "S-1", "x")
        self.assertEqual(self.alle(), vorher)

    def test_planung_nur_ueber_stab_oder_agent(self):
        """Eine Planung kennt kein Team und keine Einheit; an ihr löst sich nur der Stab auf."""
        self.mit_codes()
        with kern.transaktion() as db:
            db.execute("INSERT INTO planungen (id, status, etappen, gestartet_von, erstellt, geaendert) VALUES ('PL-1', 'onhold', 2, 'mensch:gruender', 't', 't')")
        self.verweigert("empfaenger_unbekannt", self.eskalieren, "PL-1")
        self.assertEqual(self.alle(), [])
        with kern.transaktion() as db:
            bus.plattform_senden(db, "plattform", "Stab", "escalation.raise", "PL-1", "x")
        (zeile,) = self.alle()
        self.assertEqual((zeile["stufe"], zeile["frist"], zeile["empfaenger"]), (3, "planung:30", kern.STAB_AGENT))
        self.verweigert("ausgang_passt_nicht", self.abschliessen, zeile["id"], "geloest", CODE, kern.STAB_AGENT)
        self.abschliessen(zeile["id"], "onhold", CODE, "takt")
        self.assertEqual(self.alle()[0]["ausgang"], "onhold")

    def test_negativ_abschluss(self):
        self.mit_codes(CODE, "info.share", "decision.request.option", "gibt.es.nicht")
        kennung = self.eskalieren()
        for grund, args in (("eskalation_unbekannt", ("ES-99",)), ("ausgang_unbekannt", (kennung, "wartet_mensch")), ("ausgang_unbekannt", (kennung, "")),
                            ("nicht_empfaenger", (kennung, "geloest", CODE, "a1-autor-1")), ("nicht_empfaenger", (kennung, "geloest", CODE, "takt")),
                            ("pflichtfeld_leer:antwort_code", (kennung, "geloest", "")), ("antwortcode_unbekannt", (kennung, "geloest", ANDERER)),
                            ("antwortcode_unbekannt", (kennung, "geloest", "gibt.es.nicht")), ("antwortcode_keine_antwort", (kennung, "geloest", "info.share")),
                            ("decke_mensch_entscheidet", (kennung, "geloest", "decision.request.option"))):
            with self.subTest(args=args):
                self.verweigert(grund, self.abschliessen, *args)
        self.assertEqual([(z["ausgang"], z["ende"]) for z in self.alle()], [("", "")])

    def test_ausgeliefert_sind_antwortcodes_gesetzt(self):
        # S-869: Werte-Termin 19.12.2026 (AS-484), V-1; onhold_code bleibt leer
        # Die Fixture (Grundlage) ersetzt is_alive.DATEI und das Modell: hier die ausgelieferten Dateien direkt lesen.
        plattformen = Path(__file__).resolve().parents[1]
        abschluss = json.loads((plattformen / "is_alive.json").read_text(encoding="utf-8"))["eskalation_abschluss"]
        self.assertEqual(abschluss["antwortcodes"], ["escalation.close", "delegate.task.return", "delegate.task.done"])
        self.assertEqual(abschluss["onhold_code"], "")
        katalog = (plattformen.parent / "model" / "codes.yaml").read_text(encoding="utf-8")
        for code in abschluss["antwortcodes"]:
            zeile = next(z for z in katalog.splitlines() if f"id: {code}," in z)
            self.assertTrue("decke: auto" in zeile or "decke: ask" in zeile, code)

    def test_negativ_ohne_antwortcodes_kein_abschluss(self):
        self.daten(eskalation_abschluss={"antwortcodes": [], "onhold_code": ""})
        kennung = self.eskalieren()
        self.verweigert("antwortcode_nicht_festgelegt", self.abschliessen, kennung)
        with self.als("a1-po"):
            self.ok(bus.erledigen(self.alle()[0]["nachricht"], "info.share"))
        self.assertEqual([(z["antwort_code"], z["ende"]) for z in self.alle()], [("", "")])
        for formlos in (None, [], {"antwortcodes": CODE}, {"antwortcodes": [CODE, ""]}, {"antwortcodes": [1]}):
            with self.subTest(formlos=formlos):
                self.daten(eskalation_abschluss=formlos)
                self.verweigert("antwortcode_nicht_festgelegt", self.abschliessen, kennung)

    def test_frist_je_lage(self):
        with kern.transaktion() as db:
            stufe = eskalation.stufen()[0]
            self.assertEqual(eskalation._frist(db, stufe, "S-1"), ("umsetzung", 2))
            self.assertEqual(eskalation._frist(db, stufe, "PL-1"), ("planung", 30))
            db.execute("UPDATE eintraege SET status = 'entwurf' WHERE id = 'S-1'")
            self.assertEqual(eskalation._frist(db, stufe, "S-1"), ("planung", 30))
            with self.beim_menschen():
                self.assertEqual(eskalation._frist(db, stufe, "S-1"), ("mensch", 1440))

    def test_jede_runde_hat_ihre_frist_und_die_naechste_stufe(self):
        with self.beim_menschen():
            kennung = self.eskalieren()
            erste = self.alle()[0]["frist_bis"]
            self.um(1440)
            self.assertEqual(self.eskalieren(), kennung)
            (zeile,) = self.alle()
            self.assertEqual((zeile["stufe"], zeile["runde"], zeile["empfaenger"], zeile["frist_bis"] > erste), (2, 2, "einheit-a-po", True))
            self.assertEqual(self.abgelaufen(), [], "die Frist beginnt mit dem Auftrag der Runde")
            self.eskalieren()
            self.assertEqual(self.alle()[0]["empfaenger"], kern.STAB_AGENT)
            self.verweigert("letzte_stufe", self.eskalieren)
        self.assertEqual([n["an"] for n in self.eskalationen()], ["a1-po", "einheit-a-po", kern.STAB_AGENT])

    def test_is_alive_eroeffnet_eine_eskalation_je_gegenstand(self):
        self.reagieren()
        self.um(11)
        self.reagieren()
        (zeile,) = self.alle()
        self.assertEqual((zeile["gegenstand"], zeile["stufe"], zeile["runde"], zeile["frist"], zeile["frist_bis"]), ("S-1", 1, 1, "umsetzung:2", ""))
        daten = self.letzter("bus.plattform_senden")["daten"]
        self.assertEqual((daten["eskalation"], daten["frist"]), (zeile["id"], "umsetzung:2"))
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET runde = runde + 1 WHERE id = 'S-1'")
        self.reagieren()
        self.um(11)
        self.reagieren()
        self.assertEqual([(z["id"], z["stufe"], z["runde"]) for z in self.alle()], [(zeile["id"], 1, 2)])

    def test_ungueltige_daten_halten_die_eskalation_nicht_auf(self):
        self.daten(eskalation=[{"ziel": "T-PO", "code": "escalation.raise"}])
        with kern.transaktion() as db:
            bus.plattform_senden(db, "plattform", "T-PO", "escalation.raise", "S-1", "x")
        self.assertEqual([(z["stufe"], z["frist"], z["frist_bis"]) for z in self.alle()], [(0, "", "")])
        self.assertEqual(self.abgelaufen(), [])

    def test_ziel_als_agent_und_direkte_nachricht(self):
        with kern.transaktion() as db:
            bus.plattform_senden(db, "plattform", "a1-teamcoach", "escalation.raise", "S-1", "x")
        self.assertEqual(self.alle(), [], "nur ein Ziel der Staffel bekommt eine Runde; alles andere steht im Modulkopf unter „Nicht hier“")
        zeilen = copy.deepcopy(is_alive.laden()["eskalation"])
        zeilen[0]["ziel"] = "a1-teamcoach"
        self.daten(eskalation=zeilen)
        with self.beim_menschen():
            kennung = self.eskalieren()
        (zeile,) = self.alle()
        self.assertEqual((zeile["stufe"], zeile["empfaenger"], zeile["frist"]), (1, "a1-teamcoach", "mensch:1440"))
        self.assertTrue(zeile["frist_bis"])
        self.assertEqual(self.frist_der_nachricht(zeile["nachricht"]), zeile["frist_bis"])
        daten = self.letzter("bus.plattform_senden")["daten"]
        self.assertEqual((daten["eskalation"], daten["frist"]), (kennung, "mensch:1440"))

    def test_dasselbe_ziel_auf_zwei_stufen(self):
        zeilen = copy.deepcopy(is_alive.laden()["eskalation"])
        zeilen[1]["ziel"] = zeilen[0]["ziel"] = "a1-teamcoach"
        self.daten(eskalation=zeilen)
        self.eskalieren()
        self.eskalieren()
        self.assertEqual([(z["stufe"], z["runde"]) for z in self.alle()], [(2, 2)])

    # --- S-596 (G-37, NZ-11, k9-Eskalation Teil C-E2, R-10 Teil C-E2; Z-40 k14): Ausgang, Frist je Runde, Zeile „wartet auf Gründer“ ---------------

    def test_t43_code_mit_decke_an_agenten(self):
        """T-43 (Regression ab C-E2, H-42): Ein Code mit Decke `decke` an einen Agenten verweigert `decke_mensch_entscheidet`, auch als Antwortcode."""
        self.vorgaenge()
        with self.als("a1-autor-1"):
            self.nein(bus.code_senden("a1-po", "decision.request.option", "V-1"), "decke_mensch_entscheidet")
        self.mit_codes(CODE, "decision.request.option")
        kennung = self.eskalieren()
        self.verweigert("decke_mensch_entscheidet", self.abschliessen, kennung, "geloest", "decision.request.option")
        with self.als("a1-po"):
            self.nein(bus.erledigen(self.alle()[0]["nachricht"], "decision.request.option"), "decke_mensch_entscheidet")
        self.assertEqual([(z["ausgang"], z["ende"]) for z in self.alle()], [("", "")])

    def test_t44_eskalation_24_h_offen_naechste_stufe(self):
        """T-44: Wartet der Gegenstand auf einen Menschen, ist die Runde nach `mensch_min` (1440 min) ohne Antwort an der nächsten Stufe, mit eigener Frist."""
        self.mit_codes()
        self.assertEqual([s["mensch_min"] for s in eskalation.stufen()], [1440] * 3)
        with self.beim_menschen():
            self.eskalieren()
            self.um(1439)
            self.assertEqual(self.weiter(), (1, 1, "a1-po"))
            self.um(1)
            self.assertEqual(self.weiter(), (2, 2, "einheit-a-po"))
        (zeile,) = self.alle()
        self.assertEqual((zeile["frist"], zeile["ende"], (kern.zeit_lesen(zeile["frist_bis"]) - kern.zeit_lesen(zeile["seit"])).total_seconds()),
                         ("mensch:1440", "", 1440 * 60))
        self.assertEqual([n["an"] for n in self.eskalationen()], ["a1-po", "einheit-a-po"])

    def test_t70_t_po_an_e_po_ohne_antwort_geht_an_den_stab(self):
        """T-70 (k9-Eskalation): Die Runde beim E-PO bleibt 1440 min ohne Antwort, danach geht sie an den Stab."""
        self.mit_codes()
        with self.beim_menschen():
            self.eskalieren()
            self.um(1440)
            self.assertEqual(self.weiter(), (2, 2, "einheit-a-po"))
            self.um(1439)
            self.assertEqual(self.weiter(), (2, 2, "einheit-a-po"))
            self.um(1)
            self.assertEqual(self.weiter(), (3, 3, kern.STAB_AGENT))
        self.assertEqual([n["an"] for n in self.eskalationen()], ["a1-po", "einheit-a-po", kern.STAB_AGENT])

    def test_t70_nie_an_sich_selbst(self):
        """T-70: Ist der Empfänger der nächsten Stufe derselbe Agent, entfällt die Stufe; er bekommt keine zweite Nachricht."""
        zeilen = copy.deepcopy(is_alive.laden()["eskalation"])
        zeilen[1]["ziel"] = "a1-po"
        self.daten(eskalation=zeilen, eskalation_abschluss={"antwortcodes": [CODE]})
        with self.beim_menschen():
            self.eskalieren()
            self.um(1440)
            self.assertEqual(self.weiter(), (3, 2, kern.STAB_AGENT))
        self.assertEqual([n["an"] for n in self.eskalationen()], ["a1-po", kern.STAB_AGENT])

    def test_t45_nachricht_an_den_architekten_wird_verweigert(self):
        """T-45 (H-45; A-225, A-209): Weckweg oder Weigerung, festgelegt ist die Weigerung. Löst sich die Stufe zum Architekten auf, verweigert `eskalieren`
        `eskalationsziel_architekt`; es entsteht keine Eskalation und keine Nachricht."""
        m = copy.deepcopy(kern.modell())
        m["teams"]["A1"]["po_agent"] = ARCHITEKT
        with self.assertRaises(kern.Verweigert) as fehler, kern.transaktion() as db:
            eskalation.eskalieren(db, "S-1", "steht", m)
        self.assertEqual((fehler.exception.grund, fehler.exception.daten["stufe"]), ("eskalationsziel_architekt", 1))
        self.assertEqual((self.alle(), self.eskalationen()), ([], []))
        for ziel in ("Architekt", ARCHITEKT):  # als Ziel in den Daten (S-460), unverändert
            with self.subTest(ziel=ziel):
                zeilen = copy.deepcopy(is_alive.laden()["eskalation"])
                zeilen[0]["ziel"] = ziel
                self.verweigert("eskalationsziel_architekt", eskalation.stufen, {**is_alive.laden(), "eskalation": zeilen})

    def test_s596_weiterstufen_nie_an_den_architekten(self):
        """T-45: Löst sich die nächste Stufe zum Architekten auf, bleibt die Eskalation, wo sie ist; kein Ersatz-Empfänger, keine Nachricht an ihn."""
        self.mit_codes()
        m = copy.deepcopy(kern.modell())
        m["units"][m["teams"]["A1"]["unit"]]["tandem"]["po_agent"] = ARCHITEKT
        with self.beim_menschen():
            with mock.patch.object(kern, "modell", return_value=m):
                self.eskalieren()
                self.um(1440)
                self.assertEqual(self.weiter(), (1, 1, "a1-po"))
            self.assertEqual([n["an"] for n in self.eskalationen()], ["a1-po"])
            self.assertEqual(self.weiter(), (2, 2, "einheit-a-po"), "Gegenprobe mit dem Modell der Firma")

    def test_s596_befund_is_alive_eskaliert_nie_an_den_architekten(self):
        """Befund 1 (T-45): Is-alive eröffnet die Staffel über `bus.plattform_senden` mit der Rolle der ersten Datenzeile. Löst sich T-PO zum Architekten auf,
        verweigert die Plattform `eskalationsziel_architekt`, bevor etwas geschrieben ist: keine Eskalation, keine Runde, keine Nachricht an ihn."""
        m = copy.deepcopy(kern.modell())
        m["teams"]["A1"]["po_agent"] = ARCHITEKT
        self.reagieren()
        self.um(11)
        with mock.patch.object(kern, "modell", return_value=m), self.assertRaises(kern.Verweigert) as fehler:
            self.reagieren()
        self.assertEqual((fehler.exception.grund, fehler.exception.daten["stufe"], fehler.exception.daten["ziel"]), ("eskalationsziel_architekt", 1, ARCHITEKT))
        self.assertEqual((self.alle(), self.eskalationen()), ([], []))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nachrichten WHERE an = ?", (ARCHITEKT,)).fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM eskalation_empfaenger WHERE an = ?", (ARCHITEKT,)).fetchone()[0], 0)
        for ziel in ("T-PO", ARCHITEKT):  # unmittelbar über die Plattform, als Rolle und mit Stufe
            with self.subTest(ziel=ziel), mock.patch.object(kern, "modell", return_value=m):
                with self.assertRaises(kern.Verweigert) as fehler, kern.transaktion() as db:
                    bus.plattform_senden(db, "plattform", ziel, "escalation.raise", "S-1", "x", stufe=1)
                self.assertEqual(fehler.exception.grund, "eskalationsziel_architekt")
        self.assertEqual((self.alle(), self.eskalationen()), ([], []))
        self.assertEqual([r["reaktion"] for r in self.reagieren()], ["eskaliert"], "Gegenprobe mit dem Modell der Firma")
        self.assertEqual([(n["an"], z["stufe"]) for n, z in zip(self.eskalationen(), self.alle())], [("a1-po", 1)])

    def gruender(self, an=None):
        with kern.lesen() as db:
            return [e for e in menschwarten.liste(db, an=an) if e["grund"] == menschwarten.GRUND_GRUENDER]

    def ende_der_staffel(self):
        """Bis zum Ablauf der Stab-Stufe. Antwortcodes, Abschlusscode und der Schalter `staffel_onhold` (S-460) nur in der Fixture, wie sie der Gründer setzt."""
        self.daten(eskalation_abschluss={"antwortcodes": [CODE], "onhold_code": CODE})
        kern.konfiguration_setzen(staffel_onhold=True)
        with self.beim_menschen():
            kennung = self.eskalieren()
            for _ in range(2):
                self.um(1440)
                self.weiter()
        self.assertEqual((self.alle()[0]["empfaenger"], self.alle()[0]["ende"]), (kern.STAB_AGENT, ""))
        self.assertEqual(self.gruender(), [], "beim Stab, solange seine Runde läuft")
        self.um(1440)  # S-460, Befund 2: onhold erst, wenn kein Mensch mehr am Gegenstand wartet (`eskalation.wartet_auf_menschen`)
        self.weiter()
        return kennung

    def story_status(self, kennung="S-1"):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM eintraege WHERE id = ?", (kennung,)).fetchone()["status"]

    def test_zeile_wartet_auf_gruender(self):
        """G-37: Nach Ablauf der Stab-Stufe ist die Story onhold, die Eskalation hat den Ausgang onhold, und die Zeile „wartet auf Gründer“ steht in der Liste
        dessen, was auf einen Menschen wartet, und in der Warteschlange des Takts. Nur Anzeige: keine Nachricht an den Gründer."""
        kennung = self.ende_der_staffel()
        (zeile,) = self.alle()
        self.assertEqual((self.story_status(), zeile["ausgang"], bool(zeile["ende"])), ("onhold", "onhold", True))
        (eintrag,) = self.gruender()
        self.assertEqual({k: eintrag[k] for k in ("art", "kennung", "bezug", "an", "seit", "frist_min", "grund")},
                         {"art": "eskalation", "kennung": kennung, "bezug": "S-1", "an": "gruender", "seit": zeile["ende"], "frist_min": None,
                          "grund": "wartet auf Gründer"})
        self.assertEqual(menschwarten.GRUND_GRUENDER, "wartet auf Gründer")
        self.assertEqual([e["kennung"] for e in self.gruender("gruender")], [kennung])
        self.assertEqual(self.gruender(ARCHITEKT), [])
        self.assertIn((kennung, "S-1", "gruender", "wartet auf Gründer"), [(e["kennung"], e["bezug"], e["an"], e["grund"]) for e in takt.warteschlange_mensch()])
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nachrichten WHERE an = 'gruender'").fetchone()[0], 0, "0 Nachrichten an den Gründer")
        self.um(5000)
        with self.beim_menschen():
            self.weiter()
        self.assertEqual(([e["kennung"] for e in self.gruender()], self.story_status()), ([kennung], "onhold"), "sie steht, solange nichts endet")
        self.assertEqual(self.gruender()[0]["alter_min"], 5000)

    def test_s596_zeile_faellt_mit_feature_oder_ziel(self):
        """E1: Die Zeile fällt von selbst weg, wenn Feature oder Ziel abgenommen oder verworfen sind; sonst steht sie."""
        zeit = kern.jetzt_iso()
        with kern.transaktion() as db:
            for kennung, ebene, parent in (("Z-9", "ziel", None), ("F-9", "feature", "Z-9")):
                db.execute("INSERT INTO eintraege (id, ebene, fuer_wen, was, wozu, konsequenz, qualitaet, status, team, parent, ersteller, erstellt, geaendert) "
                           "VALUES (?, ?, 'f', 'w', 'z', 'k', 'q', 'in_arbeit', 'A1', ?, 'a1-po', ?, ?)", (kennung, ebene, parent, zeit, zeit))
            db.execute("UPDATE eintraege SET parent = 'F-9' WHERE id = 'S-1'")
        kennung = self.ende_der_staffel()
        self.assertEqual([e["kennung"] for e in self.gruender()], [kennung])
        for vorfahr, ende in (("F-9", "verworfen"), ("F-9", "abgenommen"), ("Z-9", "abgenommen"), ("Z-9", "verworfen")):
            with self.subTest(vorfahr=vorfahr, ende=ende):
                self.status(ende, vorfahr)
                self.assertEqual(self.gruender(), [])
                self.status("in_arbeit", vorfahr)
                self.assertEqual([e["kennung"] for e in self.gruender()], [kennung])

    def test_s596_negativ_keine_zeile_ohne_ablauf_der_stab_stufe(self):
        """Onhold mit offener Eskalation, ein Ausgang onhold vor der letzten Stufe und der Ausgang geloest ergeben keine Zeile."""
        self.mit_codes()
        kennung = self.eskalieren()
        self.status("onhold")
        self.assertEqual(self.gruender(), [], "onhold, die Eskalation ist offen")
        self.abschliessen(kennung, "onhold", CODE, "takt")
        self.assertEqual(self.gruender(), [], "Ausgang onhold an der ersten Stufe")
        self.status("in_arbeit")
        for _ in range(3):
            self.eskalieren()
        self.abschliessen(self.alle()[1]["id"], "geloest", CODE, kern.STAB_AGENT)
        self.status("onhold")
        self.assertEqual(self.gruender(), [], "Ausgang geloest an der letzten Stufe")

    def test_s596_aus_bleibt_aus(self):
        self.daten(eskalation_abschluss={"antwortcodes": [], "onhold_code": ""})  # S-869: ausgeliefert sind Codes gesetzt, hier der leere Fall
        """Ausgeliefert (Antwortcodes leer, kein Abschlusscode, `staffel_onhold` fehlt): Nach der letzten Stufe bleibt die Eskalation offen, die Story wird nicht
        onhold, und es gibt keine Zeile. Mit Codes, aber ohne Schalter ebenso. Kein Agentenweg setzt den Schalter: test_eskalation_ende.Ausgeliefert."""
        self.assertEqual((eskalation.antwortcodes(), eskalation.onhold_code(), eskalation.onhold_an()), ((), "", False))
        with self.beim_menschen():
            for _ in range(3):
                self.eskalieren()
            self.um(5000)
            self.weiter()
        self.assertEqual((self.story_status(), self.alle()[0]["stufe"], self.alle()[0]["ende"], self.gruender()), ("in_arbeit", 3, "", []))
        self.daten(eskalation_abschluss={"antwortcodes": [CODE], "onhold_code": CODE})
        with self.beim_menschen():
            self.um(1440)
            self.weiter()
        self.assertEqual((self.story_status(), self.alle()[0]["ende"], self.gruender()), ("in_arbeit", "", []))
        self.assertIsNone(self.letzter("eskalation.staffel_onhold"))

    # --- Nachbesserung S-596 (Sammelbefunde der blinden Prüfung) ---------------------------------------------------------------------------------------

    def weigerungen(self):
        return [e for e in kern.nachweise_lesen() if e["art"] == "eskalation.weiterstufen" and e["ergebnis"] == "REFUSED"]

    def test_s596_befund_1_weigerung_in_weiterstufen_steht_in_der_kette(self):
        """Befund 1 (T-45): Löst sich die nächste Stufe zum Architekten auf, bleibt die Eskalation, wo sie ist, und die Weigerung `eskalationsziel_architekt`
        steht als REFUSED `eskalation.weiterstufen` in der Kette, einmal je Runde und nicht in jedem Durchgang des Takts."""
        self.mit_codes()
        m = copy.deepcopy(kern.modell())
        m["units"][m["teams"]["A1"]["unit"]]["tandem"]["po_agent"] = ARCHITEKT
        with self.beim_menschen(), mock.patch.object(kern, "modell", return_value=m):
            kennung = self.eskalieren()
            self.um(1440)
            self.assertEqual(self.weiter(), (1, 1, "a1-po"))
            (eintrag,) = self.weigerungen()
            self.assertEqual({k: eintrag["daten"].get(k) for k in ("grund", "id", "gegenstand", "von", "stufe", "ziel", "eskalationsrunde", "handlung")},
                             {"grund": "eskalationsziel_architekt", "id": kennung, "gegenstand": "S-1", "von": 1, "stufe": 2, "ziel": ARCHITEKT,
                              "eskalationsrunde": 1, "handlung": "eskalation.weiterstufen"})
            for _ in range(2):
                self.um(60)
                self.assertEqual(self.weiter(), (1, 1, "a1-po"))
            self.assertEqual(len(self.weigerungen()), 1, "einmal je Runde, nicht je Durchgang")
            self.assertEqual([n["an"] for n in self.eskalationen()], ["a1-po"], "keine Nachricht an den Architekten, kein Ersatz-Empfänger")
            self.assertEqual([e for e in kern.nachweise_lesen() if e["art"] == "eskalation.weiterstufen" and e["ergebnis"] != "REFUSED"], [], "kein Weiterstufen")
        with self.beim_menschen():
            self.assertEqual(self.weiter(), (2, 2, "einheit-a-po"), "Gegenprobe mit dem Modell der Firma")
        self.assertEqual(len(self.weigerungen()), 1, "eine Stufe, die weitergeht, ist keine Weigerung")

    def test_s596_befund_2_zeile_haengt_nicht_an_der_zahl_der_stufen(self):
        """Befund 2 (E1): Die Zeile „wartet auf Gründer“ steht, solange die Story onhold ist, auch wenn die Stufen in is_alive.json danach mehr, weniger oder
        ungültig werden. Quelle ist die Marke aus `staffel_ende`; ohne sie (Ausgang onhold auf anderem Weg) gibt es keine Zeile."""
        kennung = self.ende_der_staffel()
        self.assertEqual([e["kennung"] for e in self.gruender()], [kennung])
        stufen = copy.deepcopy(is_alive.laden()["eskalation"])
        abschluss = {"antwortcodes": [CODE], "onhold_code": CODE}
        for zeilen, wie in (([*stufen, copy.deepcopy(stufen[-1])], "eine vierte Stufe"), (stufen[:2], "nur zwei Stufen"),
                            ([{"ziel": "T-PO", "code": "escalation.raise"}], "ungültige Daten")):
            with self.subTest(wie=wie):
                self.daten(eskalation=zeilen, eskalation_abschluss=abschluss)
                self.assertEqual(([e["kennung"] for e in self.gruender()], self.story_status()), ([kennung], "onhold"))
        with kern.transaktion() as db:
            db.execute("DELETE FROM takt_versuche WHERE schluessel = ?", (eskalation.STAFFEL_ENDE_MARKE + kennung,))
        self.assertEqual(self.gruender(), [], "Gegenprobe: ohne Marke keine Zeile")

    def test_s596_befund_3_entfaellt_die_letzte_stufe_hat_die_eskalation_ausgang(self):
        """Befund 3 (k1 „hat Ausgang“): Entfällt die letzte Stufe, weil ihr Empfänger der der laufenden Runde ist (nie an sich selbst), ist die laufende die
        letzte: Nach ihrem Ablauf ist die Story onhold, die Eskalation abgeschlossen, und die Zeile steht. Der E-PO bekommt keine zweite Nachricht."""
        zeilen = copy.deepcopy(is_alive.laden()["eskalation"])
        zeilen[2]["ziel"] = "einheit-a-po"
        self.daten(eskalation=zeilen, eskalation_abschluss={"antwortcodes": [CODE], "onhold_code": CODE})
        kern.konfiguration_setzen(staffel_onhold=True)
        with self.beim_menschen():
            kennung = self.eskalieren()
            self.um(1440)
            self.assertEqual(self.weiter(), (2, 2, "einheit-a-po"))
        self.um(1440)
        with mock.patch.object(eskalation, "empfaenger", side_effect=kern.Verweigert("empfaenger_unbekannt")):
            self.weiter()
        self.assertEqual((self.story_status(), self.alle()[0]["ende"], self.gruender()), ("in_arbeit", "", []),
                         "Gegenprobe: Lässt sich die folgende Stufe nicht auflösen, ist die laufende nicht die letzte (kein Ersatz-Empfänger)")
        self.weiter()
        (zeile,) = self.alle()
        self.assertEqual((self.story_status(), zeile["stufe"], zeile["ausgang"], bool(zeile["ende"])), ("onhold", 2, "onhold", True))
        self.assertEqual(self.letzter("eskalation.staffel_onhold")["daten"]["stufe"], 2)
        self.assertEqual([e["kennung"] for e in self.gruender()], [kennung])
        self.assertEqual([n["an"] for n in self.eskalationen()], ["a1-po", "einheit-a-po"])


class RuheTest(AussenTest):
    def setUp(self):
        super().setUp()
        self.start = kern.jetzt().replace(microsecond=0)

    def um(self, minuten):
        return mock.patch.object(kern, "jetzt", return_value=self.start + timedelta(minutes=minuten))

    def zeilen(self, sql, *werte):
        with kern.lesen() as db:
            return [tuple(z) for z in db.execute(sql, werte).fetchall()]

    def claim(self, story):
        return self.zeilen("SELECT status, claim_agent, claim_ablauf FROM eintraege WHERE id = ?", story)[0]

    def minuten(self, gegenstand, jetzt):
        with kern.lesen() as db:
            return fristuhr.verstrichen_min(db, self.start.isoformat(), self.start + timedelta(minutes=jetzt), gegenstand)

    def stoppen(self, minute):
        with self.um(minute):
            return self.ok(launcher.stoppen())

    def oeffnen(self, minute):
        with self.um(minute), self.als(None):
            return self.ok(launcher.oeffnen("gruender"))

    def ziel(self, story):
        with kern.lesen() as db:
            return buchung.ziel_von(db, story)

    def budget_ziel(self, ziel, betrag):
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "ziel", ziel, "betrieb", betrag))

    def pausen_fuehren(self, minute):
        with self.um(minute), kern.im_kontext(kern.plattform_kontext("takt")):
            return takt._pausen_fuehren()


class FristRuht(RuheTest):
    def test_frist_ruht_bei_sperre_zielmittel(self):
        story, anderes = self.story_bereit(), self.ziel_bereit()
        ziel = self.ziel(story)
        self.ok(self.anlegen("a1-po", story))
        self.assertEqual(self.pausen_fuehren(0), [])
        self.budget_ziel(ziel, 0.01)
        self.lauf_buchen(story=story, kosten=1.0)
        self.assertEqual(self.pausen_fuehren(10), [(ziel, "begonnen")])
        self.assertEqual(self.pausen_fuehren(20), [], "idempotent")
        for gegenstand in (story, ziel, "AS-1"):
            self.assertEqual(self.minuten(gegenstand, 40), 10, gegenstand)
        self.assertEqual(self.minuten(anderes, 40), 40, "ein anderes Ziel läuft weiter")
        self.budget_ziel(ziel, 1000)
        self.assertEqual(self.pausen_fuehren(50), [(ziel, "beendet")])
        self.assertEqual(self.minuten(story, 60), 20)
        self.assertEqual(self.zeilen("SELECT COUNT(*) FROM pausen"), [(1,)])

    def test_frist_ruht_ohne_budget_der_planung(self):
        """Die andere Sperre (`zielbudget_fehlt`)."""
        story = self.story_bereit()
        ziel = self.ziel(story)
        with mock.patch.object(controlling, "zielbudget_fehlt", side_effect=lambda db, z, topf: "PL-1" if z == ziel else ""):
            self.assertEqual(self.pausen_fuehren(5), [(ziel, "begonnen")])
        self.assertEqual(self.pausen_fuehren(15), [(ziel, "beendet")])
        self.assertEqual(self.minuten(story, 30), 20)

    def test_frist_ruht_bei_stop_und_ueberlappung_zaehlt_einmal(self):
        story = self.story_bereit()
        ziel = self.ziel(story)
        self.stoppen(10)
        self.stoppen(12)  # kein zweiter Beginn
        self.assertEqual(self.zeilen("SELECT art, gegenstand, bis FROM pausen"), [("stop", "", "")])
        with self.um(15), kern.transaktion() as db:
            fristuhr.pause_beginnen(db, "zielmittel", ziel, "takt")
        self.oeffnen(20)
        self.assertEqual(self.minuten("", 30), 20)
        self.assertEqual(self.minuten(story, 30), 10)
        with self.um(25), kern.transaktion() as db:
            fristuhr.pause_beenden(db, "zielmittel", ziel, "takt")
        self.assertEqual(self.minuten(story, 30), 15)

    def test_leser_der_fristen(self):
        """Is-alive, Meldung am Außenschritt und die Fälligkeit an der Fristuhr rechnen ohne die Ruhe; ohne Ruhe unverändert."""
        story = self.story_bereit()
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
        daten = {"gruende": {"aussenschritt": {"frist_min": 30}}}
        jetzt = self.start + timedelta(minutes=40)

        def stand():
            with kern.lesen() as db, mock.patch.object(is_alive, "_wartekandidaten", return_value=[("aussenschritt", "AS-1", self.start, "")]), \
                    mock.patch.object(is_alive, "_frist", return_value=30):
                db_marke = takt._aussen_gemeldet_min(db, "AS-1", "gruender", jetzt)
                return is_alive.begruendung(db, zeile, True, self.start, jetzt, daten, {})[0] is not None, db_marke
        with kern.transaktion() as db:
            db.execute("INSERT INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES ('aussen_erinnert:AS-1:sofort', ?, 1, 0)",
                       (f"{self.start.isoformat()} gruender",))
        self.assertEqual(stand(), (False, 40))
        self.stoppen(10)
        self.oeffnen(25)
        self.assertEqual(stand(), (True, 25))

    def test_ueberfaellig_zaehlt_mit_einem_massstab(self):
        """Ob ein Außenschritt überfällig ist und wie lange: beides ruht nur bei STOP und Sperre der Zielmittel."""
        story = self.story_bereit()
        self.ok(self.anlegen("a1-po", story))
        with kern.lesen() as db:
            ende = kern.zeit_lesen(aussen.angaben(db, "AS-1")["faellig"]) + timedelta(minutes=7)
        with self.um(1), kern.transaktion() as db:
            for art in ("automat", "ticket"):
                fristuhr.pause_beginnen(db, art, story, "plattform")
        with kern.lesen() as db:
            self.assertEqual([z["ueberfaellig_min"] for z in aussen.abgelaufen(db, ende) if z["id"] == "AS-1"], [7])

    def test_meldungen_und_ablauf_ruhen_mit(self):
        """Die Erinnerung nach 24 Stunden, der Ablauf eines Außenschritts und die Retro-Frist rechnen ohne die Ruhe."""
        story = self.story_bereit()
        ziel = self.ziel(story)
        self.ok(self.anlegen("a1-po", story))
        tag = 24 * 60

        def erinnert(minute):
            with self.um(minute), kern.im_kontext(kern.plattform_kontext("takt")):
                takt._aussen_erinnern(kern.modell())
            return [z[0] for z in self.zeilen("SELECT schluessel FROM takt_versuche WHERE schluessel = 'aussen_erinnert:AS-1:bediener'")]
        with kern.lesen() as db:
            faellig = kern.zeit_lesen(aussen.angaben(db, "AS-1")["faellig"])
        bis = int((faellig - self.start).total_seconds() // 60) + 5

        def ueber(minute):
            with kern.lesen() as db:
                return [z["ueberfaellig_min"] for z in aussen.abgelaufen(db, self.start + timedelta(minutes=minute)) if z["id"] == "AS-1"]
        self.assertEqual(len(ueber(bis + 5)), 1)
        self.stoppen(10)
        self.oeffnen(130)
        self.assertEqual(ueber(bis + 5), [], "ruhte vor der Fälligkeit")
        self.assertEqual(len(ueber(bis + 125)), 1)
        self.assertEqual(erinnert(tag + 60), [])
        self.assertEqual(len(erinnert(tag + 125)), 1)
        with kern.lesen() as db:
            for minute, soll in ((retro_kaskade.FRIST_MIN + 119, False), (retro_kaskade.FRIST_MIN + 121, True)):
                with self.um(minute):
                    self.assertEqual(retro_kaskade._abgelaufen(db, ziel, self.start), soll)

    def test_ausgang_des_ziels_ruht_mit(self):
        story = self.story_bereit()
        ziel = self.ziel(story)
        with kern.lesen() as db:
            p = planung.planung_von(db, story)["id"]
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET geaendert = ? WHERE id = ?", (self.start.isoformat(timespec="seconds"), p))

        def ueberfaellig(minute):
            with kern.lesen() as db, self.um(minute), mock.patch.object(planung, "offen_nach_planung", return_value=[{"planung": p}]), \
                    mock.patch.object(backlog, "_muss_offen", return_value=[{"kriterium": f"{ziel}:k1"}]), mock.patch.object(ziel_ausgang, "frist_min", return_value=60):
                return ziel_ausgang.stand(db, ziel, kern.modell())["ueberfaellig"]
        self.assertTrue(ueberfaellig(60))
        self.stoppen(10)
        self.oeffnen(130)
        self.assertFalse(ueberfaellig(179))
        self.assertTrue(ueberfaellig(180))

    def test_planung_ruht_bei_sperre_eines_ihrer_ziele(self):
        """Barriere der P2 und Fälligkeit der Eskalation: Gegenstand ist die Planung, die Pause steht am Ziel."""
        story, anderes, m = self.story_bereit(), self.ziel_bereit(), kern.modell()
        p = self.planung_von(story)["id"]

        def stand(minute):
            with kern.lesen() as db:
                jetzt = self.start + timedelta(minutes=minute)
                faellig = tickets.eskalation_faellig(db, [(g, self.start.isoformat(), 30) for g in (p, f"{p}:A1", anderes)], jetzt=jetzt)
                return tickets.barriere_min(db, p, "team", ["A1"], self.start.isoformat(), jetzt, m), faellig
        with self.um(10), kern.transaktion() as db:
            fristuhr.pause_beginnen(db, "zielmittel", anderes, "takt")
        self.assertEqual(stand(40), (40, [p, f"{p}:A1"]), "das Ziel einer anderen Planung hält nichts an")
        with self.um(10), kern.transaktion() as db:
            fristuhr.pause_beginnen(db, "zielmittel", self.ziel(story), "takt")
        self.assertEqual(stand(40), (None, []))
        with self.um(50), kern.transaktion() as db:
            fristuhr.pause_beenden(db, "zielmittel", self.ziel(story), "takt")
        self.assertEqual(stand(69), (29, []))
        self.assertEqual(stand(70), (30, [p, f"{p}:A1"]))

    def test_lagebild_und_defer_ruhen_mit(self):
        story = self.story_bereit()
        self.ok(self.anlegen("a1-po", story))

        def stand(minute):
            with kern.lesen() as db:
                return menschwarten.stories_warten(db, self.start + timedelta(minutes=minute))[0]
        frist = stand(0)["frist_min"]

        def defer(minute, bedingung="wenn der Kunde antwortet"):
            with kern.lesen() as db:
                verb = {"ts": self.start.isoformat(), "gegenstand": story}
                daten = {"bedingung": bedingung, "frist": (self.start + timedelta(minutes=30)).isoformat()}
                return (takt._defer_faellig(db, verb, daten, self.start + timedelta(minutes=minute)) or {}).get("anlass")
        self.assertTrue(stand(frist + 2)["frist_ueberschritten"])
        self.assertEqual((defer(29), defer(30)), (None, "frist"))
        self.stoppen(10)
        self.assertEqual(defer(40), None)
        self.oeffnen(130)
        self.assertFalse(stand(frist + 2)["frist_ueberschritten"])
        self.assertGreaterEqual(stand(frist + 2)["alter_min"], frist, "das Alter bleibt die ganze Wartezeit")
        self.assertTrue(stand(frist + 122)["frist_ueberschritten"])
        self.assertEqual((defer(149), defer(150)), (None, "frist"))
        with kern.lesen() as db:
            zeitpunkt = {"bedingung": (self.start + timedelta(minutes=30)).isoformat()}
            self.assertEqual(takt._defer_faellig(db, {"ts": self.start.isoformat(), "gegenstand": story}, zeitpunkt, self.start + timedelta(minutes=31)),
                             {"geweckt": True}, "ein Zeitpunkt ist ein Termin und ruht nicht")

    def test_negativ_kontingent_und_notbremse_pausieren_nicht(self):
        story = self.story_bereit()
        kern.json_schreiben(launcher._kontingent_datei(), {"bis": (self.start + timedelta(days=1)).isoformat(), "run": "L-1", "agent": "a1-autor-1"})
        kern.json_schreiben(launcher.notbremse_datei(), {"ursache": "test", "anzahl": 3, "run": "L-1", "seit": self.start.isoformat()})
        with self.um(5):
            self.assertIsNotNone(launcher.kontingent_pause())
            self.assertIsNotNone(launcher.notbremse())
        self.pausen_fuehren(10)
        self.oeffnen(20)
        self.pausen_fuehren(25)
        self.assertEqual(self.zeilen("SELECT * FROM pausen"), [])
        self.assertEqual(self.minuten(story, 30), 30)

    def test_negativ_stop_waehrend_des_durchgangs_beendet_der_takt_nicht(self):
        self.stoppen(10)
        self.pausen_fuehren(20)
        self.assertEqual(self.zeilen("SELECT art, bis FROM pausen"), [("stop", "")])
        self.assertEqual(self.minuten("", 30), 10)

    def test_handloeschen_beendet_die_pause(self):
        """Eine von Hand gelöschte STOP-Datei lässt die Uhr nicht für immer stehen: Der nächste Durchgang beendet die Pause."""
        self.stoppen(10)
        kern.stop_pfad().unlink()
        self.pausen_fuehren(20)
        self.assertEqual(self.minuten("", 30), 20)

    def test_negativ_unbekannte_art(self):
        with kern.transaktion() as db:
            for tat in (fristuhr.pause_beginnen, fristuhr.pause_beenden):
                with self.assertRaises(kern.Verweigert) as r:
                    tat(db, "kontingent", "", "takt")
                self.assertEqual(r.exception.grund, "pause_art_unbekannt")


def diagnosepaket_der(test, nachricht):
    ((inhalt,),) = test.zeilen("SELECT inhalt FROM diagnosepakete WHERE bezug = ?", nachricht)
    return json.loads(inhalt)


class EineJeGegenstand(RuheTest):
    """S-574 (D-2): Fristen der Außenschritte und die Stab-Verben führen die Eskalation in der Tabelle, je Gegenstand eine offene."""

    def zwei_schritte(self):
        story, _ = self.story_gezogen("a1-autor-1")
        return story, [self.ok(self.anlegen("a1-autor-1", story, art=art))["id"] for art in ("werkzeug", "probe")]

    def erinnern(self, minute):
        with self.um(minute), kern.im_kontext(kern.plattform_kontext("takt")):
            takt._aussen_erinnern(kern.modell())

    def beenden(self):
        with kern.im_kontext(kern.plattform_kontext("takt")):
            eskalation.anlass_beenden()

    def offene(self, gegenstand):
        return self.zeilen("SELECT grund, stufe FROM eskalationen WHERE gegenstand = ? AND ende = ''", gegenstand)

    def an_stab(self, kennung):
        return self.zeilen("SELECT code, decke FROM nachrichten WHERE an = 'stabs-agent' AND vorgang = ?", f"aussen_frist:{kennung}")

    def test_zweiter_aussenschritt_am_selben_bezug_keine_zweite_eskalation(self):
        story, (erster, zweiter) = self.zwei_schritte()
        self.erinnern(0)
        self.assertEqual(self.offene(story), [])
        self.erinnern(1440)
        self.assertEqual(self.offene(story), [("aussen_frist", 1)])
        self.assertEqual(self.an_stab(erster), [("escalation.raise", "ask")])
        self.assertEqual(self.an_stab(zweiter), [(bus.AUFTRAG, "ask")], "der zweite geht nicht verloren und weckt nicht mehr als der erste")
        kennung = self.zeilen("SELECT id FROM nachrichten WHERE an = 'stabs-agent' AND vorgang = ?", f"aussen_frist:{erster}")[0][0]
        self.assertEqual(len(self.zeilen("SELECT 1 FROM diagnosepakete WHERE bezug = ?", kennung)), 1, "S-597: erst der Befund, dann die Eskalation")
        with kern.lesen() as db:
            (zweite,) = [n for n in bus._eingang_von(db, "stabs-agent")["nachrichten"] if n["vorgang"] == f"aussen_frist:{zweiter}"]
        self.assertEqual(zweite["diagnosepaket"]["inhalt"], diagnosepaket_der(self, kennung), "S-597 gilt auch am zweiten Anlass")

    def test_negativ_zweite_meldung_an_den_architekten_haelt_keine_eskalation(self):
        """Beide Bediener am selben Bezug: Die Marke frist des Schritts beim Architekten ist kein Anlass."""
        story, (erster, zweiter) = self.zwei_schritte()
        echt = aussen.bediener_wirksam
        with mock.patch.object(aussen, "bediener_wirksam", side_effect=lambda db, z: "unternehmensarchitekt" if z["id"] == zweiter else echt(db, z)):
            self.erinnern(0)
            self.erinnern(60)
            self.erinnern(1440)
        self.assertEqual(self.zeilen("SELECT COUNT(*) FROM takt_versuche WHERE schluessel = ?", f"aussen_erinnert:{zweiter}:frist"), [(1,)])
        self.beenden()
        self.assertEqual(len(self.offene(story)), 1, "der eskalierte Schritt wartet noch")
        self.mensch(aussen.beginnen_mensch, "gruender", erster)
        self.beenden()
        self.assertEqual(self.offene(story), [])

    def test_negativ_neue_zeile_bei_unbeantworteter_raise_keine_zweite(self):
        """Die Zeile endete mit ihrem Anlass, die `escalation.raise` liegt noch unbeantwortet beim Stab: Der nächste Schritt ist ein Auftrag."""
        story, (erster, zweiter) = self.zwei_schritte()
        self.erinnern(0)
        with kern.transaktion() as db:
            db.execute("UPDATE takt_versuche SET zustand = ? WHERE schluessel = ?",
                       (f"{(self.start + timedelta(minutes=60)).isoformat(timespec='seconds')} gruender", f"aussen_erinnert:{zweiter}:sofort"))
        self.erinnern(1440)
        self.mensch(aussen.beginnen_mensch, "gruender", erster)
        self.beenden()
        self.assertEqual(self.offene(story), [])
        self.erinnern(1500)
        self.assertEqual(self.an_stab(zweiter), [(bus.AUFTRAG, "ask")])
        self.assertEqual(len(self.offene(story)), 1)

    def test_nach_der_antwort_des_stabs_ist_der_zweite_schritt_eine_eskalation(self):
        story, (erster, zweiter) = self.zwei_schritte()
        self.erinnern(0)
        with kern.transaktion() as db:
            db.execute("UPDATE takt_versuche SET zustand = ? WHERE schluessel = ?",
                       (f"{(self.start + timedelta(minutes=60)).isoformat(timespec='seconds')} gruender", f"aussen_erinnert:{zweiter}:sofort"))
        self.erinnern(1440)
        with kern.transaktion() as db:
            db.execute("UPDATE nachrichten SET status = 'erledigt' WHERE vorgang = ? AND an = 'stabs-agent'", (f"aussen_frist:{erster}",))
        self.erinnern(1500)
        self.assertEqual(self.an_stab(zweiter), [("escalation.raise", "ask")])
        self.assertEqual(len(self.offene(story)), 1)

    def test_sie_endet_im_takt_mit_dem_anlass(self):
        story, (erster, zweiter) = self.zwei_schritte()
        self.erinnern(0)
        self.erinnern(1440)
        self.mensch(aussen.beginnen_mensch, "gruender", erster)
        self.beenden()
        self.assertEqual(len(self.offene(story)), 1, "der zweite wartet noch")
        self.mensch(aussen.beginnen_mensch, "gruender", zweiter)
        with mock.patch.object(takt, "faellige_arbeit", return_value=([], [])):  # kein Lauf, nur der Durchgang
            self.ok(takt.einmal())
        self.assertEqual(self.offene(story), [])
        self.assertEqual(self.zeilen("SELECT ausgang FROM eskalationen WHERE gegenstand = ?", story), [("anlass_beendet",)])

    def an_gruender(self, vorgang):
        return self.zeilen("SELECT code, decke, status FROM nachrichten WHERE an = 'gruender' AND vorgang = ? AND code IN ('escalation.raise', 'info.system.notice') "
                           "ORDER BY rowid", vorgang)

    def test_stab_verb_keine_zweite_am_selben_gegenstand(self):
        story = self.story_bereit()
        rahmen.festlegen("mensch:gruender")
        with self.als("stabs-agent"):
            for _ in range(2):
                self.ok(rahmen.verb("escalate.gruender", story, "Grund"))
            self.assertEqual(self.an_gruender(story), [("escalation.raise", "ask", "offen")] * 2)
            with kern.lesen() as db:
                self.assertEqual(len([p for p in dashboard.bei_dir(db) if p["art"] == "eskalation"]), 2, "jeder Fall steht in seiner Liste")
            self.ok(rahmen.verb("escalate.architect", story, "Grund", anlass="verb_fehlt"))
        self.assertEqual(self.offene(story), [("stab_verb", 2)], "ein anderer Empfänger ist die nächste Stufe")
        self.assertEqual(self.zeilen("SELECT code FROM nachrichten WHERE an = 'unternehmensarchitekt' AND vorgang = ?", story), [("escalation.raise",)])

    def test_negativ_fremde_raise_ersetzt_die_der_plattform_nicht(self):
        """Eine `escalation.raise`, die ein Agent zur selben Story gesendet hat, ist keine Eskalation der Plattform."""
        for absender, von in (("a1-po", "takt"), ("a1-po", "stabs-agent"), ("stabs-agent", "stabs-agent")):
            with self.subTest(absender=absender, von=von):
                story, an = self.story_bereit(), "unternehmensarchitekt"
                with kern.transaktion() as db:
                    bus.systemnachricht(db, absender, an, "escalation.raise", story, "fremd", decke="ask")
                    for text in ("eins", "zwei"):
                        eskalation.melden(db, von, story, "stab_verb", an, story, text)
                codes = self.zeilen("SELECT code FROM nachrichten WHERE vorgang = ? AND an = ? ORDER BY rowid", story, an)
                self.assertEqual(codes, [("escalation.raise",), ("escalation.raise",), (bus.AUFTRAG,)])

    def test_t45_stab_verb_an_den_architekten_bleibt_unveraendert(self):
        """T-45, Gegenprobe: Das Stab-Verb an den Architekten (S-574, `melden`) bleibt, wie es ist; es ist keine Runde der Staffel und kein Eskalationsziel."""
        story = self.story_bereit()
        rahmen.festlegen("mensch:gruender")
        with self.als("stabs-agent"):
            self.ok(rahmen.verb("escalate.architect", story, "Grund", anlass="verb_fehlt"))
        self.assertEqual(self.zeilen("SELECT code FROM nachrichten WHERE an = 'unternehmensarchitekt' AND vorgang = ?", story), [("escalation.raise",)])
        self.assertEqual(self.zeilen("SELECT COUNT(*) FROM eskalationen WHERE gegenstand = ? AND (nachricht != '' OR runde > 0)", story), [(0,)])

    def test_stab_verb_an_den_architekten_bleibt_eine(self):
        story = self.story_bereit()
        rahmen.festlegen("mensch:gruender")
        with self.als("stabs-agent"):
            for _ in range(2):
                self.ok(rahmen.verb("escalate.architect", story, "Grund", anlass="verb_fehlt"))
        self.assertEqual(self.zeilen("SELECT code FROM nachrichten WHERE an = 'unternehmensarchitekt' AND vorgang = ? ORDER BY rowid", story),
                         [("escalation.raise",), (bus.AUFTRAG,)])

    def test_nach_der_antwort_ist_eine_neue_moeglich(self):
        story = self.story_bereit()
        rahmen.festlegen("mensch:gruender")
        with self.als("stabs-agent"):
            self.ok(rahmen.verb("escalate.gruender", story, "Grund"))
        self.beenden()
        self.assertEqual(len(self.offene(story)), 1, "solange die Nachricht offen ist")
        with kern.transaktion() as db:
            db.execute("UPDATE nachrichten SET status = 'erledigt' WHERE vorgang = ?", (story,))
        with self.als("stabs-agent"):
            self.ok(rahmen.verb("escalate.gruender", story, "Grund"))
        self.assertEqual([z[0] for z in self.an_gruender(story)], ["escalation.raise", "escalation.raise"])

    def test_an_der_staffel_bleibt_nach_der_antwort_jede_eine_eskalation(self):
        """Ausgeliefert endet eine Zeile der Staffel nie (Antwortcodes leer): Sie stuft keinen Empfänger dauerhaft herab, auch wenn `melden` zuerst kam."""
        for zuerst in ("staffel", "melden"):
            with self.subTest(zuerst=zuerst):
                story = self.story_bereit()
                with kern.transaktion() as db:
                    if zuerst == "melden":
                        eskalation.melden(db, "takt", story, "stab_verb", "stabs-agent", story, "davor")
                    bus.plattform_senden(db, "takt", "T-PO", "escalation.raise", story, "steht")
                    for an in ("stabs-agent", "gruender", "unternehmensarchitekt"):
                        eskalation.melden(db, "takt", story, "stab_verb", an, story, "eins")
                        eskalation.melden(db, "takt", story, "stab_verb", an, story, "zwei")
                        db.execute("UPDATE nachrichten SET status = 'erledigt' WHERE vorgang = ? AND an = ?", (story, an))
                        eskalation.melden(db, "takt", story, "stab_verb", an, story, "drei")
                for an in ("stabs-agent", "gruender", "unternehmensarchitekt"):
                    codes = self.zeilen("SELECT code FROM nachrichten WHERE vorgang = ? AND an = ? AND inhalt LIKE '%drei'", story, an)
                    self.assertEqual(codes, [("escalation.raise",)], an)
                self.assertEqual(len(self.offene(story)), 1)
                self.assertEqual(self.zeilen("SELECT n.an FROM eskalation_nachrichten e JOIN nachrichten n ON n.id = e.nachricht WHERE n.vorgang = ? AND n.an = 'gruender'",
                                             story), [], "der Abschluss der Staffel erledigt nie einen Fall des Gründers")

    def test_negativ_fremder_grund_bleibt_und_endet_nicht_hier(self):
        story = self.story_bereit()
        with kern.transaktion() as db:
            eskalation.aufnehmen(db, story, "ticket_runden", "gruender", 4)
            eskalation.melden(db, "takt", story, "stab_verb", "stabs-agent", story, "Text")
        with kern.transaktion() as db:
            db.execute("UPDATE nachrichten SET status = 'erledigt' WHERE vorgang = ?", (story,))
        self.beenden()
        self.assertEqual(self.offene(story), [("ticket_runden", 2)])


class ClaimNachStop(RuheTest):
    def test_t49_stop_waehrend_eines_claims(self):
        """T-49 (D-18): STOP während eines Claims. Der Claim endet mit dem STOP, der Status bleibt, und die Frist der offenen Eskalation verlängert sich um
        die Dauer des STOP (60 min)."""
        story, _ = self.story_gezogen("a1-autor-1")
        with self.um(0), mock.patch("menschwarten.liste", return_value=[{"bezug": story, "kennung": "AS-9"}]), kern.transaktion() as db:
            kennung = eskalation.eskalieren(db, story, "steht", kern.modell())
        self.assertEqual(self.zeilen("SELECT frist FROM eskalationen WHERE id = ?", kennung), [("mensch:1440",)])
        vorher = self.claim(story)
        self.stoppen(10)
        status, agent, ablauf = self.claim(story)
        self.assertEqual((status, agent), vorher[:2], "der Status bleibt")
        self.assertEqual(kern.zeit_lesen(ablauf), self.start + timedelta(minutes=10))
        self.oeffnen(70)
        with self.um(71), self.als("a1-autor-2"):
            self.ok(backlog.ziehen(story))

        def abgelaufen(minute):
            with kern.lesen() as db:
                return eskalation.abgelaufen(db, self.start + timedelta(minutes=minute))
        self.assertEqual((abgelaufen(1441), abgelaufen(1499), abgelaufen(1501)), ([], [], [kennung]))

    def test_claim_nach_stop_frei(self):
        story, _ = self.story_gezogen("a1-autor-1")
        vorher = self.claim(story)
        with self.um(1), self.als("a1-autor-2"):
            self.nein(backlog.ziehen(story), "bereits_gezogen")
        self.stoppen(2)
        status, agent, ablauf = self.claim(story)
        self.assertEqual((status, agent), vorher[:2], "der Status bleibt")
        self.assertEqual(kern.zeit_lesen(ablauf), self.start + timedelta(minutes=2))
        self.oeffnen(3)
        with self.um(4), self.als("a1-autor-2"):
            self.ok(backlog.ziehen(story))

    def test_stop_verlaengert_keinen_claim(self):
        story, _ = self.story_gezogen("a1-autor-1")
        alt = (self.start - timedelta(hours=1)).isoformat(timespec="seconds")
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET claim_ablauf = ? WHERE id = ?", (alt, story))
        self.stoppen(2)
        self.assertEqual(self.claim(story)[2], alt)

    def test_fertiger_bericht_behaelt_seinen_stand(self):
        story = self.story_berichtet()
        vorher = self.claim(story)
        self.stoppen(2)
        self.assertEqual(self.claim(story), vorher)

    def test_ende_des_aussenschritts_belebt_den_claim_nicht(self):
        story, _ = self.story_gezogen("a1-autor-1")
        self.ok(self.anlegen("a1-autor-1", story))
        self.stoppen(2)
        self.oeffnen(3)
        with self.um(5):
            self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", "AS-1", "geht ohne"))
            with self.als("a1-autor-2"):
                self.ok(backlog.ziehen(story))

    def ruhender_claim(self, gezogen=0):
        """Claim und Außenschritt ab `gezogen`; der Claim läuft fünf Minuten später ab und ruht danach."""
        story = self.story_bereit()
        with self.um(gezogen):
            self.story_gezogen("a1-autor-1", story)
            kennung = self.ok(self.anlegen("a1-autor-1", story))["id"]
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET claim_ablauf = ? WHERE id = ?", ((self.start + timedelta(minutes=gezogen + 5)).isoformat(timespec="seconds"), story))
        return story, kennung

    def schritt_endet(self, kennung, minute):
        with self.um(minute):
            self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", kennung, "geht ohne"))

    def test_ruhender_claim_ueberlebt_keinen_stop(self):
        """Der Claim ist vor dem STOP abgelaufen und ruhte beim Warten (0.13.0): Auch er lebt nach STOP nicht wieder auf."""
        story, kennung = self.ruhender_claim()
        vorher = self.claim(story)
        self.stoppen(60)
        self.oeffnen(120)
        self.schritt_endet(kennung, 180)
        self.assertEqual(self.claim(story), vorher)
        with self.um(181), self.als("a1-autor-2"):
            self.ok(backlog.ziehen(story))

    def test_gegenprobe_ohne_stop_seit_dem_anlegen_lebt_er_auf(self):
        self.stoppen(1)
        self.oeffnen(2)
        story, kennung = self.ruhender_claim(gezogen=10)
        self.schritt_endet(kennung, 60)
        self.assertGreater(kern.zeit_lesen(self.claim(story)[2]), self.start + timedelta(minutes=60))

    def test_handloeschen_nach_gescheiterter_buchfuehrung(self):
        """Ohne `oeffnen` holt der Takt Pause und Claim nach."""
        story, _ = self.story_gezogen("a1-autor-1")
        with mock.patch.object(launcher.fristuhr, "pause_ab", side_effect=OSError("voll")):
            self.stoppen(10)
        self.pausen_fuehren(15)
        self.assertEqual(self.zeilen("SELECT * FROM pausen"), [], "unter STOP nichts")
        kern.stop_pfad().unlink()
        self.pausen_fuehren(20)
        self.assertEqual(self.minuten("", 30), 20)
        self.assertEqual(kern.zeit_lesen(self.claim(story)[2]), self.start + timedelta(minutes=20))
        with self.um(21), self.als("a1-autor-2"):
            self.ok(backlog.ziehen(story))
        vorher = self.claim(story)
        self.pausen_fuehren(25)
        self.assertEqual(self.claim(story), vorher, "einmal")

    def test_schreibt_der_zweite_stop_seine_pause_beginnt_sie_bei_ihm(self):
        """Scheiterte die Pause des ersten STOP und schreibt der zweite seine, ruht die Frist erst ab dem zweiten. Schreibt auch er keine, beginnt sie bei der Marke
        des ersten (OFFEN W6-lauf, hier nicht geprüft)."""
        for handgeloescht in (False, True):
            with self.subTest(handgeloescht=handgeloescht):
                with kern.transaktion() as db:
                    db.execute("DELETE FROM pausen")
                with mock.patch.object(launcher.fristuhr, "pause_ab", side_effect=OSError("voll")):
                    self.stoppen(10)
                if handgeloescht:
                    kern.stop_pfad().unlink()
                self.stoppen(20)
                self.assertEqual(self.minuten("", 30), 20)
                self.oeffnen(40)
                self.assertEqual(self.minuten("", 50), 30)

    def test_stop_waehrend_oeffnen_bleibt_mit_pause(self):
        """Auch in derselben Sekunde, also mit demselben Inhalt."""
        self.story_bereit()
        self.stoppen(10)
        echt, inhalt = launcher._claims_enden, kern.stop_pfad().read_text(encoding="utf-8")

        def dazwischen(db):
            kern.text_schreiben(kern.stop_pfad(), inhalt)
            echt(db)
        with mock.patch.object(launcher, "_claims_enden", dazwischen):
            self.oeffnen(20)
        self.assertTrue(kern.stop_aktiv())
        self.assertEqual(self.minuten("", 30), 10, "die Pause läuft weiter")
        self.oeffnen(40)
        self.assertFalse(kern.stop_aktiv())

    def test_marke_des_stop_kommt_nicht_ins_archiv(self):
        self.assertIn(launcher._stop_merker().name, sicherung.LAUFZEIT_OHNE)

    def test_scheitert_oeffnen_bleibt_stop(self):
        story, _ = self.story_gezogen("a1-autor-1")
        self.stoppen(10)
        with mock.patch.object(launcher.fristuhr, "pause_beenden", side_effect=OSError("voll")), self.um(15), self.als(None):
            self.nein(launcher.oeffnen("gruender"), "interner_fehler")
        self.assertTrue(kern.stop_aktiv())
        self.oeffnen(20)
        self.assertFalse(kern.stop_aktiv())
        self.assertEqual(self.minuten("", 30), 20)

    def test_stop_ohne_lesbare_zeit_zaehlt_ab_der_datei(self):
        """Eine liegen gebliebene Marke der Sicherung oder eine von Hand angelegte Datei: Pause ab ihrer letzten Änderung, der Claim endet."""
        story, kennung = self.ruhender_claim()
        kern.text_schreiben(kern.stop_pfad(), "sicherung x 1\n")
        zeit = (self.start + timedelta(minutes=30)).timestamp()
        os.utime(kern.stop_pfad(), (zeit, zeit))
        self.oeffnen(40)
        self.assertEqual(self.minuten("", 50), 40)
        vorher = self.claim(story)
        self.schritt_endet(kennung, 60)
        self.assertEqual(self.claim(story), vorher)

    def test_stop_gilt_auch_ohne_datenbank(self):
        """Der Kill-Switch hängt nicht an der Buchführung; `oeffnen` holt Pause und Claim nach."""
        story, _ = self.story_gezogen("a1-autor-1")
        with mock.patch.object(launcher.fristuhr, "pause_ab", side_effect=OSError("voll")):
            self.stoppen(10)
        self.assertTrue(kern.stop_aktiv())
        self.assertEqual(self.letzter("launcher.stoppen")["daten"]["pause_fehler"], "OSError")
        self.oeffnen(20)
        self.assertEqual(self.minuten("", 30), 20)
        self.assertEqual(kern.zeit_lesen(self.claim(story)[2]), self.start + timedelta(minutes=20))

    def von_hand(self, minute, inhalt=""):
        """Die STOP-Datei, ohne `./firma stop` angelegt."""
        kern.text_schreiben(kern.stop_pfad(), inhalt)
        zeit = (self.start + timedelta(minutes=minute)).timestamp()
        os.utime(kern.stop_pfad(), (zeit, zeit))

    def im_takt(self, minute, aufruf):
        with self.um(minute), mock.patch("time.sleep"), contextlib.redirect_stdout(io.StringIO()):
            return aufruf()

    def test_stop_von_hand_angelegt_und_geloescht(self):
        """Der Dauerlauf oder ein einzelner Durchgang sieht die Datei; danach zählt sie wie `./firma stop`."""
        self.hand_spielen(lambda: takt.dauer(0, durchgaenge=1))

    def test_stop_von_hand_im_einzelnen_durchgang(self):
        self.hand_spielen(takt.einmal)

    def hand_spielen(self, aufruf):
        story, _ = self.story_gezogen("a1-autor-1")
        vorher = self.claim(story)
        self.von_hand(10)
        self.im_takt(12, aufruf)
        self.assertEqual((self.zeilen("SELECT * FROM pausen"), self.claim(story)), ([], vorher), "unter STOP nur die Marke")
        kern.stop_pfad().unlink()
        self.pausen_fuehren(20)
        self.assertEqual(self.minuten("", 30), 20)
        self.assertNotEqual(self.claim(story)[2], vorher[2], "der Claim endet wie bei ./firma start")
        self.assertFalse(launcher._stop_merker().exists())

    def test_negativ_marke_der_sicherung_ist_kein_stop_eines_menschen(self):
        story, _ = self.story_gezogen("a1-autor-1")
        vorher = self.claim(story)
        self.von_hand(10, "sicherung x 1\n")
        self.im_takt(12, takt.einmal)
        self.assertFalse(launcher._stop_merker().exists())
        kern.stop_pfad().unlink()
        self.pausen_fuehren(20)
        self.assertEqual((self.zeilen("SELECT * FROM pausen"), self.claim(story)), ([], vorher))

    def test_negativ_oeffnen_ohne_stop_laesst_claims(self):
        story, _ = self.story_gezogen("a1-autor-1")
        vorher = self.claim(story)
        self.oeffnen(5)
        self.assertEqual(self.claim(story), vorher)


class S599IsAliveRuht(Uhr, Grundlage):
    """S-599 (D-18), Befund der Kriterienprüfung: Auch Is-alive rechnet ohne die Ruhe. Der Stillstand eines lebenden Laufs (`stillstand_min`) ruht bei STOP
    (Nachbesserung, Befund 2: nicht bei Sperre der Zielmittel, `is_alive.STILLSTAND_RUHT`), der Abstand der negativen Prüfungen (`pruefabstand_min`,
    Frist umsetzung = negativ_bis_eskalation) bei STOP und bei Sperre der Zielmittel; solange eine solche Pause offen ist, zählt keine negative Prüfung.
    Pausen und Abstände sind Werte der Fixture."""

    def setUp(self):
        super().setUp()
        self.uhr_stellen()

    def lauf(self, alt=60, run="run-s599"):
        """Eine `prozess.json` wie vom Launcher, mit dem lebenden Prozess des Tests (wie test_is_alive.IsAlive.lauf)."""
        start, genau = launcher.startzeit(os.getpid())
        kern.json_schreiben(kern.laufzeit() / "laeufe" / run / "prozess.json",
                            {"run": run, "story": "S-1", "start": vor(alt), "launcher_pid": os.getpid(), "launcher_start": start, "launcher_start_genau": genau})

    def pause(self, art, gegenstand, von, bis=None):
        """Eine Pause von `von` bis `bis` Minuten vor jetzt; ohne `bis` offen."""
        with kern.transaktion() as db:
            db.execute("INSERT INTO pausen (art, gegenstand, von, bis) VALUES (?, ?, ?, ?)", (art, gegenstand, vor(von), "" if bis is None else vor(bis)))

    def befund(self):
        with kern.lesen() as db:
            return is_alive.pruefen(db, db.execute("SELECT * FROM eintraege WHERE id = 'S-1'").fetchone())

    def unter_ziel(self):
        ziel = self.ziel_bereit()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET parent = ? WHERE id = 'S-1'", (ziel,))
        return ziel

    def test_s599_stillstand_ruht_bei_stop(self):
        """Lauf und Story seit 60 Minuten ohne Bewegung, davon 54 unter STOP: Es bleiben 6 Minuten, der Lauf hängt nicht. Eine Pause einer anderen Art
        (Ticket) zählt beim Stillstand nicht."""
        self.story(alt=60)
        self.lauf(alt=60)
        self.assertEqual(self.befund()["zustand"], "haengt")
        self.pause("ticket", "S-1", 55, 1)
        self.assertEqual(self.befund()["zustand"], "haengt", "nur STOP und Sperre der Zielmittel ruhen")
        self.pause("stop", "", 55, 1)
        befund = self.befund()
        self.assertEqual((befund["zustand"], befund["lebt"], befund["bewegt"]), ("laeuft", True, True))

    def test_s599_stillstand_ruht_bei_sperre_der_zielmittel(self):
        """Nachbesserung, Befund 2: Die Sperre der Zielmittel hält den Stillstand eines lebenden Laufs nicht an, weder am Ziel der Story noch an einem
        anderen Ziel. Sie beendet keinen Prozess; ein Lauf, der unter ihr lebt, kann arbeiten. (Vorher erwartete der Test hier `laeuft`, das war der Befund.)"""
        self.story(alt=60)
        ziel, anderes = self.unter_ziel(), self.ziel_bereit()
        self.lauf(alt=60)
        self.pause("zielmittel", anderes, 55)
        self.assertEqual(self.befund()["zustand"], "haengt", "ein anderes Ziel läuft weiter")
        self.pause("zielmittel", ziel, 55)
        befund = self.befund()
        self.assertEqual((befund["zustand"], befund["lebt"], befund["bewegt"]), ("haengt", True, False))

    def test_s599_befund_2_haengender_lauf_unter_sperre_der_zielmittel(self):
        """Befund 2: Lebender Lauf an S-1, letzte Bewegung vor 6 h, Zielmittel des Ziels seit 5 h 55 min gesperrt: Der Lauf hängt, Is-alive beendet ihn,
        und die Marke der negativen Prüfungen bleibt stehen (`_bei_steht` löscht sie nur bei `laeuft`). Gegenprobe: STOP über dieselbe Zeit ruht weiter."""
        self.story(alt=360)
        ziel = self.unter_ziel()
        self.lauf(alt=360)
        self.pause("zielmittel", ziel, 355)
        befund = self.befund()
        self.assertEqual((befund["zustand"], befund["lebt"], befund["bewegt"]), ("haengt", True, False))
        marke = {"stand": "x", "anzahl": 1, "letzte": vor(30), "eskaliert": False}
        with kern.transaktion() as db:
            is_alive_wecken._merken(db, is_alive_wecken.STEHT + "S-1", marke)
            story = db.execute("SELECT * FROM eintraege WHERE id = 'S-1'").fetchone()
            self.assertIsNone(is_alive_wecken._bei_steht(db, story, befund, is_alive.laden(), None, [], [], [], False, None))
            self.assertEqual(is_alive_wecken._lesen(db, is_alive_wecken.STEHT + "S-1"), marke, "die Zählung der Folge beginnt nicht neu")
        with kern.transaktion() as db:
            db.execute("DELETE FROM pausen")
        self.pause("stop", "", 355)
        befund = self.befund()
        self.assertEqual((befund["zustand"], befund["bewegt"]), ("laeuft", True), "Gegenprobe: STOP hält den Stillstand an")

    def test_s599_steht_zaehlt_nicht_bei_sperre_der_zielmittel(self):
        """Die gesperrte Story sammelt keine negativen Prüfungen und wird nicht eskaliert. Nach dem Ende der Sperre läuft der Prüfabstand ohne die Ruhe weiter,
        er beginnt nicht neu: Die nächste Prüfung zählt nach zehn Minuten ohne Sperre seit der ersten."""
        self.story()
        ziel = self.unter_ziel()
        self.reagieren()
        self.assertEqual([e["pruefung"] for e in self.eintraege()], [1])
        self.um(1)
        with kern.transaktion() as db:
            fristuhr.pause_beginnen(db, "zielmittel", ziel, "takt")
        self.um(60)
        self.assertEqual(self.befund()["zustand"], "steht")
        self.assertEqual(self.reagieren(), [])
        self.assertEqual((self.eskalationen(), [e["pruefung"] for e in self.eintraege()]), ([], [1]), "gesperrt zählt keine Prüfung")
        with kern.transaktion() as db:
            fristuhr.pause_beenden(db, "zielmittel", ziel, "takt")
        self.um(5)
        self.assertEqual(self.reagieren(), [])
        self.assertEqual([e["pruefung"] for e in self.eintraege()], [1], "sechs Minuten ohne Sperre seit der ersten Prüfung")
        self.um(5)
        self.assertEqual([r["reaktion"] for r in self.reagieren()], ["eskaliert"])
        self.assertEqual([e["pruefung"] for e in self.eintraege()], [1, 2])

    def test_s599_pruefabstand_ruht_nach_von_hand_geloeschtem_stop(self):
        """Eine von Hand gelöschte STOP-Datei beendet die Pause im Takt (`launcher.stop_nachholen`), die Marken von Is-alive bleiben, anders als bei
        `./firma start`. Der Prüfabstand zählt die Zeit unter STOP nicht: Unmittelbar danach zählt keine zweite Prüfung."""
        self.story()
        self.reagieren()
        self.um(1)
        with kern.transaktion() as db:
            fristuhr.pause_beginnen(db, "stop", "", "launcher")
        self.um(120)
        with kern.transaktion() as db:
            fristuhr.pause_beenden(db, "stop", "", "takt")
        self.assertEqual(self.reagieren(), [])
        self.assertEqual((self.eskalationen(), [e["pruefung"] for e in self.eintraege()]), ([], [1]))
        self.um(9)
        self.assertEqual([r["reaktion"] for r in self.reagieren()], ["eskaliert"])


del AussenTest


if __name__ == "__main__":
    unittest.main()
