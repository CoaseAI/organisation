"""Entscheidungsprotokoll 2 (S-402, N-4 Teil Entscheidungspflicht, Z-38 A-k16): An Wahl des Wegs, Commit, Reaktion auf einen roten Messlauf und Bericht verlangt die
Plattform einen Eintrag des Agenten (`entscheidung_fehlt`); ein Platzhalter zählt nicht; aus den Einträgen entsteht das Retro-Paket, ohne Einträge keines.

Je Stelle ein Test mit Verweigerung und Erfolg, dazu die Negativfälle Bericht ohne Eintrag und Platzhalter."""
import importlib
import json
import pathlib
from unittest import mock

import yaml

from hilfe import kleines_modell, schreibe_json
from test_prueflauf import GIT_ICH, PRODUKT, PrueflaufTest

import backlog
import entscheidungspflicht
import kern
import messlauf
import nachweis
import profile
import retro
import werkstatt

AGENT = "a1-autor-1"


class PflichtTest(PrueflaufTest):
    def setUp(self):
        super().setUp()
        self.produkt()

    def pflicht(self, *schritte):
        m = kleines_modell()
        m["platforms"]["entscheidungspflicht"] = list(schritte)
        schreibe_json(kern.modell_pfad(), m)

    def eintrag_buchen(self, bezug, entscheidung="Weg A statt Weg B", begruendung="Beleg: Test rot, Ursache in Zeile 3", optionen=("Weg A", "Weg B"),
                       quellen=("lesen S-1",), agent=AGENT):
        with self.als(agent):
            return self.ok(nachweis.entscheidung_buchen("agent", "Zwischenschritt", list(optionen), entscheidung, begruendung, "Test wird grün", "2099-01-01",
                                                        list(quellen), bezug))["id"]

    def gezogen(self, mit_baum=True):
        story = self.story_bereit(pruefung="unittest")
        with self.als(AGENT):
            fence = self.ok(backlog.ziehen(story))["fence"]
            ordner = None
            if mit_baum:
                ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["ordner"]
        return story, fence, ordner

    def schreiben(self, ordner, name="a.txt", text="A\n"):
        (ordner / name).write_text(text, encoding="utf-8")

    def commit(self, story, fence, nachricht="Änderung"):
        with self.als(AGENT):
            return werkstatt.commit_erstellen(story, fence, PRODUKT, nachricht)


class Weg(PflichtTest):
    def test_arbeitsbaum_ohne_eintrag_verweigert_mit_eintrag_einmal(self):
        self.pflicht("weg")
        story = self.story_bereit(pruefung="unittest")
        with self.als(AGENT):
            fence = self.ok(backlog.ziehen(story))["fence"]
            self.nein(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT), "entscheidung_fehlt")
        self.assertFalse((self.home / "werkstatt" / story / PRODUKT).exists())
        kennung = self.eintrag_buchen(f"{story}:weg Wahl des Wegs")
        with self.als(AGENT):
            daten = self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))
            self.assertTrue(daten["neu"])
            self.assertEqual(self.letzter("backlog.arbeitsbaum_anlegen")["daten"].get("entscheidung"), kennung)
            self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))  # besteht schon: kostet keinen Eintrag

    def test_scheitert_das_anlegen_bleibt_der_eintrag_frei(self):
        """S-643 (D-411, 2): Git verweigert, weil der Zweig schon in einem anderen Arbeitsbaum steht; der zweite Versuch braucht keine neue Buchung."""
        self.pflicht("weg")
        story = self.story_bereit(pruefung="unittest")
        with self.als(AGENT):
            fence = self.ok(backlog.ziehen(story))["fence"]
        kennung = self.eintrag_buchen(f"{story}:weg Wahl des Wegs")
        repo, anderswo = self.home / "produkte" / PRODUKT, self.home / "anderswo"
        self.git(repo, "worktree", "add", "--quiet", "-b", f"story/{story}", str(anderswo))
        with self.als(AGENT):
            self.nein(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT), "arbeitsbaum_fehlgeschlagen")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM entscheidung_nutzung").fetchone()[0], 0)
        self.git(repo, "worktree", "remove", str(anderswo))
        with self.als(AGENT):
            self.assertTrue(self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["neu"])
        self.assertEqual(self.letzter("backlog.arbeitsbaum_anlegen")["daten"]["entscheidung"], kennung)

    def test_ohne_schalter_keine_pflicht(self):
        story, fence, ordner = self.gezogen()
        self.assertTrue(ordner.exists())


class Commit(PflichtTest):
    def test_commit_braucht_eintrag_und_verbraucht_ihn(self):
        self.pflicht("commit")
        story, fence, ordner = self.gezogen()
        self.schreiben(ordner)
        self.nein(self.commit(story, fence), "entscheidung_fehlt")
        kennung = self.eintrag_buchen(f"{story}:commit Wahl der Änderung")
        daten = self.ok(self.commit(story, fence))
        self.assertEqual(self.letzter("backlog.commit_erstellen")["daten"]["entscheidung"], kennung)
        self.schreiben(ordner, "b.txt", "B\n")
        self.nein(self.commit(story, fence, "zweiter"), "entscheidung_fehlt")  # derselbe Eintrag trägt nur einen Schritt
        self.eintrag_buchen(f"{story}:commit zweite Änderung")
        self.ok(self.commit(story, fence, "zweiter"))
        self.assertTrue(daten["commit"])

    def test_platzhalter_zaehlt_nicht(self):
        self.pflicht("commit")
        story, fence, ordner = self.gezogen()
        self.schreiben(ordner)
        for felder in ({"entscheidung": "tbd"}, {"begruendung": "TODO"}, {"entscheidung": "...", "begruendung": "xxx"}, {"optionen": ("n/a", "Weg B")},
                       {"quellen": ("-",)}, {"entscheidung": "keine", "begruendung": "Beleg wie oben genannt"}):
            self.eintrag_buchen(f"{story}:commit", **felder)
            antwort = self.nein(self.commit(story, fence), "entscheidung_fehlt")
            self.assertTrue(antwort["daten"]["platzhalter"], felder)
        self.eintrag_buchen(f"{story}:commit")
        self.ok(self.commit(story, fence))

    def test_eintrag_fremder_stelle_oder_fremder_story_zaehlt_nicht(self):
        self.pflicht("commit")
        story, fence, ordner = self.gezogen()
        self.schreiben(ordner)
        self.eintrag_buchen(f"{story}:bericht")
        self.eintrag_buchen("S-9999:commit")
        self.eintrag_buchen(f"{story}:commitX")
        self.nein(self.commit(story, fence), "entscheidung_fehlt")

    def test_scheitert_der_commit_bleibt_der_eintrag_frei(self):
        self.pflicht("commit")
        story, fence, ordner = self.gezogen()
        kennung = self.eintrag_buchen(f"{story}:commit")
        self.nein(self.commit(story, fence), "nichts_zu_committen")
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM entscheidung_nutzung WHERE entscheidung = ?", (kennung,)).fetchone())


class MesslaufRot(PflichtTest):
    def rot(self, story, kennung="ML-900", agent=AGENT, runde=1):
        """Ein roter Lauf, angelegt wie `messlauf._anlegen`: mit dem Vermerk der Pflicht, wenn sie beim Anfordern gilt."""
        with kern.transaktion() as db:
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert) "
                       "VALUES (?, ?, ?, ?, 'A1', ?, 'unittest', 'rot', ?, ?)", (kennung, PRODUKT, story, runde, "0" * 40, agent, kern.jetzt_iso()))
            entscheidungspflicht.messlauf_merken(db, kern.modell(), kennung)
        return kennung

    def offen(self, story, agent=AGENT):
        with kern.lesen() as db:
            return entscheidungspflicht.roter_messlauf(db, story, agent)

    def test_lauf_vor_dem_einschalten_verlangt_keine_reaktion(self):
        """S-643 (D-411, 1)."""
        story, fence, ordner = self.gezogen()
        self.rot(story)  # Pflicht noch aus
        self.pflicht("messlauf_rot", "commit")
        self.assertEqual(self.offen(story), "")
        self.schreiben(ordner)
        self.eintrag_buchen(f"{story}:commit")
        self.ok(self.commit(story, fence))

    def test_fremder_lauf_und_fruehere_runde_zaehlen_nicht(self):
        """S-643 (D-411, 1)."""
        self.pflicht("messlauf_rot")
        story, _, _ = self.gezogen()
        self.rot(story, "ML-900", agent="a1-po")
        self.rot(story, "ML-901", runde=0)
        self.assertEqual(self.offen(story), "")
        self.assertEqual(self.rot(story, "ML-902"), self.offen(story))

    def test_eigener_roter_der_runde_zaehlt_auch_nach_erneutem_ziehen(self):
        """S-643 (D-411, 1)."""
        self.pflicht("messlauf_rot")
        story, alt, _ = self.gezogen()
        ml = self.rot(story)
        self.setze(story, claim_ablauf="2000-01-01T00:00:00+00:00")
        with self.als(AGENT):
            neu = self.ok(backlog.ziehen(story))["fence"]
        self.assertNotEqual(neu, alt)
        self.assertEqual(self.offen(story), ml)

    def test_zwei_rote_zugleich_brauchen_je_eine_reaktion(self):
        """S-643 (D-411, 1): je Schritt die Reaktion auf den ältesten offenen; ein Eintrag trägt nie beide."""
        self.pflicht("messlauf_rot")
        story, fence, ordner = self.gezogen()
        erster, zweiter = self.rot(story, "ML-900"), self.rot(story, "ML-901")
        self.eintrag_buchen(f"{story}:messlauf_rot:{zweiter}")
        self.schreiben(ordner)
        self.assertEqual(self.nein(self.commit(story, fence), "entscheidung_fehlt")["daten"]["bezug"], f"{story}:messlauf_rot:{erster}")
        self.eintrag_buchen(f"{story}:messlauf_rot:{erster}")
        self.ok(self.commit(story, fence))
        self.assertEqual(self.offen(story), zweiter)
        self.schreiben(ordner, "b.txt", "B\n")
        self.ok(self.commit(story, fence, "zweiter"))
        self.assertEqual(self.offen(story), "")

    def test_reaktion_auf_roten_messlauf_vor_dem_naechsten_commit(self):
        self.pflicht("messlauf_rot", "commit")
        story, fence, ordner = self.gezogen()
        self.schreiben(ordner)
        ml = self.rot(story)
        self.eintrag_buchen(f"{story}:commit")
        self.nein(self.commit(story, fence), "entscheidung_fehlt")  # der rote Messlauf wartet auf seine Reaktion
        self.eintrag_buchen(f"{story}:messlauf_rot:{ml} Ursache gefunden")
        self.ok(self.commit(story, fence))
        self.assertEqual(self.offen(story), "")

    def test_auch_der_naechste_messlauf_wartet(self):
        self.pflicht("messlauf_rot")
        story, fence, ordner = self.gezogen()
        ml = self.rot(story)
        m = kern.modell()  # das kleine Modell hat keine Messprüfungen; die Stelle in messlauf_anfordern ruft genau diese Prüfung
        with self.assertRaises(kern.Verweigert) as fehler, kern.transaktion() as db:
            entscheidungspflicht.rot_verlangen(db, m, AGENT, story)
        self.assertEqual(fehler.exception.grund, "entscheidung_fehlt")
        self.eintrag_buchen(f"{story}:messlauf_rot:{ml}")
        with kern.transaktion() as db:
            self.assertIsNotNone(entscheidungspflicht.rot_verlangen(db, m, AGENT, story))
        self.assertEqual(self.offen(story), "")


class Bericht(PflichtTest):
    def committet(self, ordner, story):
        self.schreiben(ordner)
        self.git(ordner, "add", "-A")
        self.git(ordner, *GIT_ICH, "commit", "--quiet", "-m", f"Story {story}")

    def test_bericht_ohne_eintrag_verweigert(self):
        self.pflicht("bericht")
        story, fence, ordner = self.gezogen()
        self.committet(ordner, story)
        with self.als(AGENT):
            self.nein(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]), "entscheidung_fehlt")
        self.assertEqual(self.eintrag(story)["bericht_fertig"], 0)
        self.eintrag_buchen(f"{story}:bericht", entscheidung="placeholder", begruendung="platzhalter")
        with self.als(AGENT):
            self.nein(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]), "entscheidung_fehlt")
        kennung = self.eintrag_buchen(f"{story}:bericht Stand und Belege")
        with self.als(AGENT):
            self.ok(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]))
        self.assertEqual(self.letzter("backlog.bericht_abgeben")["daten"]["entscheidung"], kennung)


class Paket(PflichtTest):
    def test_aus_eintraegen_entsteht_ein_paket_ohne_eintraege_keines(self):
        self.pflicht("commit")
        story, fence, ordner = self.gezogen()
        planung = self.planung_von(story)["id"]
        self.setze(story, planung=planung)
        team = self.eintrag(story)["team"]
        with kern.lesen() as db:
            self.assertEqual(entscheidungspflicht.retro_paket(db, team, planung), [])
        with kern.transaktion() as db:
            self.assertIsNone(entscheidungspflicht.paket_schreiben(db, team, planung))
        self.assertFalse((kern.laufzeit() / "retro").exists(), "ohne Einträge keine Datei")
        self.schreiben(ordner)
        kennung = self.eintrag_buchen(f"{story}:commit Wahl der Änderung")
        self.ok(self.commit(story, fence))
        with kern.transaktion() as db:
            pfad = entscheidungspflicht.paket_schreiben(db, team, planung)
        daten = json.loads(pfad.read_text(encoding="utf-8"))
        self.assertEqual((daten["team"], daten["planung"]), (team, planung))
        [zeile] = daten["eintraege"]
        self.assertEqual((zeile["story"], zeile["schritt"], zeile["entscheidung_id"], zeile["agent"]), (story, "commit", kennung, AGENT))
        self.assertTrue(zeile["zeit"] and zeile["begruendung"] and zeile["optionen"] and zeile["quellen"])


class Platzhalter(PflichtTest):
    def test_erkennung(self):
        for text in ("", " ", "...", "-", "tbd", "TODO", "n/a", "N.A.", "xxx", "Lorem ipsum dolor", "Platzhalter", "keine", "siehe oben", None, 5):
            self.assertTrue(entscheidungspflicht.ist_platzhalter(text), repr(text))
        for text in ("Weg A, weil der Test rot war", "Ursache in Zeile 3", "x läuft nicht"):
            self.assertFalse(entscheidungspflicht.ist_platzhalter(text), repr(text))

    def test_retro_schreibt_das_paket_und_nennt_es_im_nachweis(self):
        """S-684: Verhalten statt hasattr. Beim Anlegen der Retro schreibt `retro.anlegen` das Paket des Teams zur Planung und nennt die Datei im Nachweis."""
        with kern.transaktion() as db:
            db.execute("INSERT OR REPLACE INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, ?, 0, 0)", (retro.BEGINN, kern.jetzt_iso()))
        paket = mock.Mock()
        paket.name = "paket.json"
        with mock.patch.object(retro, "fertige_teams", return_value=[("PL-1", "A1")]), mock.patch.object(retro, "teilnehmer", return_value=["a1-po", "a1-teamcoach"]), \
                mock.patch.object(entscheidungspflicht, "paket_schreiben", return_value=paket) as schreiben, mock.patch.object(kern, "nachweis") as nachweis:
            [kennung] = retro.anlegen(kern.modell())
        schreiben.assert_called_once_with(mock.ANY, "A1", "PL-1")
        [aufruf] = [a for a in nachweis.call_args_list if a.args[0] == "retro.anlegen"]
        self.assertEqual((aufruf.args[1]["id"], aufruf.args[1]["paket"]), (kennung, "paket.json"))


WERKZEUG = "schritt_entscheidung_buchen"


class Buchungsweg(PflichtTest):
    """S-643 (A-k16): Der Claim-Inhaber bucht mit `schritt_entscheidung_buchen`, dem Werkzeug seines Profils."""

    FELDER = {"entscheidung": "Weg A statt Weg B", "begruendung": "Beleg: Test rot, Ursache in Zeile 3", "optionen": ["Weg A", "Weg B"],
              "quellen": ["lesen S-1"], "bezug": "Zwischenschritt der Story"}

    def buchen(self, story, fence, schritt, agent=AGENT, **felder):
        with self.als(agent):
            return entscheidungspflicht.schritt_entscheidung_buchen(story, fence, schritt, **{**self.FELDER, **felder})

    def test_erzeugte_profile_der_umsetzung_haben_das_werkzeug(self):
        """Schlägt fehl, wenn das Werkzeug in keiner Plattform des erzeugten Profils steht oder die Agentendatei es nicht nennt."""
        orte = [p for p in profile.PLATTFORMEN if WERKZEUG in {f.werkzeug["name"] for f in importlib.import_module(p).WERKZEUGE}]
        self.assertEqual(orte, ["backlog"])
        for name in ("umsetzung_code", "umsetzung_text"):
            with self.subTest(profil=name):
                datei = profile.agentendatei({"id": "x-ut-1", "werkzeuge": name, "modell": "claude-sonnet-5-6"}, {}, kern.modell())
                kopf, text = datei.split("---\n", 2)[1:]
                [zeile] = [z for z in kopf.splitlines() if z.startswith("tools: ")]
                werkzeuge = zeile.removeprefix("tools: ").split(", ")
                self.assertTrue(any(f"mcp__{ort}" in werkzeuge for ort in orte), werkzeuge)
                self.assertIn(f"`{WERKZEUG}`", text)
                self.assertTrue(profile.werkzeug_im_profil(name, f"mcp__backlog__{WERKZEUG}"))
                self.assertNotIn("mcp__nachweis", werkzeuge, "kein weiteres Recht auf die Nachweiskette")

    def test_jedes_profil_hat_die_plattform_des_werkzeugs(self):
        """T-UT kann jeder Agent eines Teams sein, gleich welches Profil: Keines darf ohne den Buchungsweg sein."""
        for name in profile.PROFILE:
            self.assertIn("backlog", profile.plattformen(name), name)

    def test_t_ut_geht_alle_vier_schritte_ohne_verweigerung(self):
        self.pflicht(*entscheidungspflicht.SCHRITTE)
        story = self.story_bereit(pruefung="unittest")
        with self.als(AGENT):
            fence = self.ok(backlog.ziehen(story))["fence"]
        weg = self.ok(self.buchen(story, fence, "weg"))
        self.assertEqual(weg["bezug"], f"{story}:weg")
        with self.als(AGENT):
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["ordner"]
        self.schreiben(ordner)
        self.ok(self.buchen(story, fence, "commit"))
        self.ok(self.commit(story, fence))
        with kern.transaktion() as db:
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert) "
                       "VALUES ('ML-900', ?, ?, 1, 'A1', ?, 'unittest', 'rot', ?, ?)", (PRODUKT, story, "0" * 40, AGENT, kern.jetzt_iso()))
            entscheidungspflicht.messlauf_merken(db, kern.modell(), "ML-900")
        rot = self.ok(self.buchen(story, fence, "messlauf_rot"))
        self.assertEqual(rot["bezug"], f"{story}:messlauf_rot:ML-900", "die Kennung setzt die Plattform")
        self.schreiben(ordner, "b.txt", "B\n")
        self.ok(self.buchen(story, fence, "commit"))
        self.ok(self.commit(story, fence, "nach dem roten Messlauf"))
        bericht = self.ok(self.buchen(story, fence, "bericht"))
        with self.als(AGENT):
            self.ok(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]))
        with kern.lesen() as db:
            genutzt = [(z["schritt"], z["entscheidung"]) for z in db.execute("SELECT schritt, entscheidung FROM entscheidung_nutzung ORDER BY rowid")]
        self.assertEqual([s for s, _ in genutzt], ["weg", "commit", "messlauf_rot", "commit", "bericht"])
        self.assertEqual((genutzt[0][1], genutzt[2][1], genutzt[4][1]), (weg["id"], rot["id"], bericht["id"]))

    def test_bericht_ohne_eintrag_und_leere_oder_gleichlautende_felder(self):
        self.pflicht("bericht")
        story, fence, ordner = self.gezogen()
        self.schreiben(ordner)
        self.ok(self.commit(story, fence))
        with self.als(AGENT):
            self.nein(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]), "entscheidung_fehlt")
        for felder, grund in (({"entscheidung": " "}, "pflichtfeld_leer:entscheidung"), ({"begruendung": ""}, "pflichtfeld_leer:begruendung"),
                              ({"bezug": ""}, "pflichtfeld_leer:bezug"), ({"optionen": []}, "optionen_fehlen"),
                              ({"optionen": ["Weg A", " "]}, "pflichtfeld_leer:optionen"), ({"quellen": []}, "quellen_fehlen"),
                              ({"quellen": [""]}, "pflichtfeld_leer:quellen"), ({"begruendung": " weg a statt  weg b"}, "gleichlautend:entscheidung_begruendung"),
                              ({"bezug": "Weg A statt Weg B"}, "gleichlautend:bezug"), ({"optionen": ["Weg A", "weg a"]}, "gleichlautend:optionen")):
            with self.subTest(grund=grund):
                self.nein(self.buchen(story, fence, "bericht", **felder), grund)
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM entscheidungen").fetchone()[0], 0, "nichts gebucht, nichts zählt")
        with self.als(AGENT):
            self.nein(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]), "entscheidung_fehlt")
        self.ok(self.buchen(story, fence, "bericht", entscheidung="tbd"))  # gebucht, aber ein Platzhalter zählt am Schritt nicht
        with self.als(AGENT):
            self.assertTrue(self.nein(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]), "entscheidung_fehlt")["daten"]["platzhalter"])

    def test_nur_der_claim_inhaber_an_seiner_story(self):
        self.pflicht("commit")
        story, fence, _ = self.gezogen()
        self.nein(self.buchen(story, fence, "commit", agent="a1-po"), "kein_claim")
        self.nein(self.buchen("S-9999", fence, "commit"), "eintrag_unbekannt")
        self.nein(self.buchen(story, fence + 1, "commit"), "fence_veraltet")
        self.nein(self.buchen(story, fence, "abnahme"), "schritt_ungueltig")
        self.nein(self.buchen(story, fence, "messlauf_rot"), "kein_roter_messlauf")
        self.setze(story, claim_ablauf="2000-01-01T00:00:00+00:00")
        self.nein(self.buchen(story, fence, "commit"), "claim_abgelaufen")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM entscheidungen").fetchone()[0], 0)

    def test_eintrag_ist_ebene_agent_ohne_stichtag_und_weckt_nie(self):
        self.pflicht("commit")
        story, fence, _ = self.gezogen()
        kennung = self.ok(self.buchen(story, fence, "commit"))["id"]
        with kern.lesen() as db:
            zeile = db.execute("SELECT ebene, stichtag, agent FROM entscheidungen WHERE id = ?", (kennung,)).fetchone()
        self.assertEqual(tuple(zeile), ("agent", "", AGENT))
        self.assertEqual(nachweis.stichtage_wecken(kern.modell()), [])
        self.assertEqual(self.letzter("nachweis.entscheidung_buchen")["daten"]["id"], kennung)


class AusgeliefertesModell(PflichtTest):
    def test_modell_schaltet_die_pflicht_auf_allen_vier_schritten_ein(self):
        """S-643: Schlägt fehl, wenn die Liste leer ist oder ein Schritt fehlt."""
        pfad = pathlib.Path(__file__).resolve().parents[2] / "model" / "platforms.yaml"
        platforms = yaml.safe_load(pfad.read_text(encoding="utf-8"))
        self.assertEqual(sorted(platforms.get("entscheidungspflicht") or []), ["bericht", "commit", "messlauf_rot", "weg"])
        self.assertEqual(sorted(entscheidungspflicht.aktive_schritte({"platforms": platforms})), sorted(entscheidungspflicht.SCHRITTE))
