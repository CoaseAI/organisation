"""Merge-Queue der Plattform. S-702: veraltete Messläufe ablösen und Übernahme durch zustimmen. S-704: Queue und Reservierung (unten; injizierte Uhr, echte
temporäre git-Repos). S-705: Release-Vorrang und Vorgängerinnen bei der Abnahme (unten).

S-653: Die Klassen `ReleaseVorrang` und `OffeneVorgaengerin` stehen in `test_merge_queue_release.py`. Basisklassen und Hilfen bleiben hier."""
import ast
import copy
import re
import sys
import tempfile
import time
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

import test_einarbeiten  # als Modul, damit dessen Testklassen hier nicht noch einmal laufen
from test_messlauf import DREI, GRUEN, MessTest
from test_prueflauf import PRODUKT

import backlog
import integration
import kern
import mergequeue
import messlauf
import profile
import prueflauf
import takt
import werkstatt
import zustimmung

ARCHITEKT = {"id": "unternehmensarchitekt"}


class Uebernahme(MessTest):
    def gemessen(self, story, pruefung, ergebnis=GRUEN):
        """Ein Messlauf über den echten Weg (anfordern und ausführen), nur die Sandbox ist ersetzt."""
        kennung = self.ok(self.anfordern("a1-autor-1", story, pruefung))["id"]
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=ergebnis):
            self.ok(messlauf.ausfuehren(kennung))
        return kennung

    def zustimmungslaeufe(self):
        return sorted((z["pruefung"], z["zustand"], z["messlauf"]) for z in self.zeilen("zustimmungslaeufe"))

    def test_zustimmung_uebernimmt_gruene_pflichtmesslaeufe_und_misst_nur_fehlende(self):
        story, _, commit = self.mit_baum()
        erste, zweite = self.gemessen(story, DREI[0]), self.gemessen(story, DREI[1])
        grund, daten = zustimmung._tests_vor_zustimmung(commit, kern.modell(), ARCHITEKT)
        self.assertEqual((grund, daten["ausstehend"], len(daten["angefordert"])), ("tests_ausstehend", [DREI[2]], 1))
        self.assertEqual(self.zustimmungslaeufe(), sorted([(DREI[0], "gruen", erste), (DREI[1], "gruen", zweite), (DREI[2], "angefordert", "")]))
        self.assertEqual(sorted((n["daten"]["pruefung"], n["daten"]["messlauf"]) for n in self.kette() if n["art"] == "zustimmung.testlauf_uebernommen"),
                         sorted([(DREI[0], erste), (DREI[1], zweite)]))
        dritte = self.gemessen(story, DREI[2])  # die offene, noch nicht begonnene Anforderung wird selbst grün
        self.assertIsNone(zustimmung._tests_vor_zustimmung(commit, kern.modell(), ARCHITEKT))
        self.assertEqual(self.zustimmungslaeufe(), sorted([(DREI[0], "gruen", erste), (DREI[1], "gruen", zweite), (DREI[2], "gruen", dritte)]))

    def test_negativ_zustimmung_uebernimmt_keinen_lauf_an_anderem_commit(self):
        story, ordner, _ = self.mit_baum()
        for pruefung in DREI:
            self.gemessen(story, pruefung)
        neu = self.committen(ordner, {"mandates/a1.md": "# Mandat A1, zweiter Stand\n"})
        grund, daten = zustimmung._tests_vor_zustimmung(neu, kern.modell(), ARCHITEKT)
        self.assertEqual((grund, daten["ausstehend"]), ("tests_ausstehend", DREI))
        self.assertEqual([z[1:] for z in self.zustimmungslaeufe()], [("angefordert", "")] * 3)

    def test_negativ_zustimmung_uebernimmt_weder_auswahl_noch_roten_offenen_oder_abgeloesten_lauf(self):
        story, _, commit = self.mit_baum()
        lauf = self.gemessen(story, DREI[0])
        faelle = {"auswahl": {"auswahl": '["plattformen/tests/test_x.py"]'}, "rot": {"zustand": "rot"}, "angefordert": {"zustand": "angefordert"},
                  "laeuft": {"zustand": "laeuft"}, "abgeloest": {"zustand": "fehler", "grund": "abgeloest"}, "bestand": {"definition": ""}}
        heil = {k: self.zeile(lauf)[k] for k in ("auswahl", "zustand", "grund", "definition")}
        m = kern.modell()
        for name, werte in faelle.items():
            with self.subTest(fall=name):
                self.setzen(lauf, **{**heil, **werte})
                self.assertEqual(zustimmung._tests_vor_zustimmung(commit, m, ARCHITEKT)[1]["ausstehend"], DREI)
        self.setzen(lauf, **heil)
        with self.subTest(fall="andere Prüfungsdefinition"):
            anders = copy.deepcopy(m)
            next(p for p in anders["platforms"]["pruefungen"] if p["id"] == DREI[0])["zeitlimit_s"] += 1
            self.assertEqual(zustimmung._tests_vor_zustimmung(commit, anders, ARCHITEKT)[1]["ausstehend"], DREI)
        self.assertEqual([z[2] for z in self.zustimmungslaeufe()], [""] * 3)
        self.assertEqual(zustimmung._tests_vor_zustimmung(commit, m, ARCHITEKT)[1]["ausstehend"], DREI[1:])  # Gegenprobe: unverändert wird er übernommen


class Abloesung(MessTest):
    def zwei_staende(self, pruefung="unittest"):
        """Ein offener Lauf am ersten Commit, danach ein zweiter Commit auf dem Story-Zweig."""
        story, ordner, alt = self.mit_baum()
        lauf = self.ok(self.anfordern("a1-autor-1", story, pruefung))["id"]
        neu = self.committen(ordner, {"mandates/a1.md": "# Mandat A1, zweiter Stand\n"})
        return story, alt, neu, lauf

    def kettendaten(self, art):
        return [n["daten"] for n in self.kette() if n["art"] == art]

    def test_abloesung_bei_neuem_kopf_beendet_alten_legt_neuen_an_mit_kette(self):
        story, alt, neu, lauf = self.zwei_staende()
        antwort = self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        self.assertEqual((antwort["angefordert"][0]["commit"], antwort["angefordert"][0]["abgeloest"]), (neu, [lauf]))
        self.assertEqual((self.zeile(lauf)["zustand"], self.zeile(lauf)["grund"]), ("fehler", "abgeloest"))
        self.assertEqual(self.zeile(antwort["id"])["zustand"], "angefordert")
        self.assertEqual([(d["id"], d["neu"], d["commit"], d["neuer_commit"]) for d in self.kettendaten("messlauf.abgeloest")],
                         [(lauf, antwort["id"], alt, neu)])
        self.nein(messlauf.ausfuehren(lauf), "status_falsch")  # angefordert abgelöst startet nicht

    def test_abloesung_auch_bei_leerer_pruefung_und_anderer_auswahl(self):
        story, _, neu, lauf = self.zwei_staende()
        self.setzen(lauf, auswahl='["plattformen/tests/test_x.py"]')
        antwort = self.ok(self.anfordern("a1-autor-1", story))
        self.assertEqual(antwort["uebersprungen"], [])
        self.assertEqual([a.get("abgeloest") for a in antwort["angefordert"]], [[lauf], None, None])
        self.assertEqual({a["commit"] for a in antwort["angefordert"]}, {neu})

    def test_abgeloester_prozess_beendet_und_spaetes_ergebnis_ohne_wirkung(self):
        story, _, _, lauf = self.zwei_staende()
        gesehen = {}

        def pruefen(*args, **kwargs):
            gesehen["neu"] = self.ok(self.anfordern("a1-autor-1", story, "unittest"))["id"]
            with kern.lesen() as db:
                gesehen["frei_davor"] = messlauf.freie_slots(db, {"messlauf_slots": 1})
            with tempfile.TemporaryDirectory() as ablage:
                baum, platz = Path(ablage) / "baum", Path(ablage) / "platz"
                baum.mkdir()
                platz.mkdir()
                beginn = time.monotonic()
                ergebnis, grund, ausgabe = prueflauf._laufen("seatbelt", [sys.executable, "-c", "import time; time.sleep(60)"], baum, platz, 60)
                gesehen["dauer"], gesehen["grund"] = time.monotonic() - beginn, grund
            return {**GRUEN, "ergebnis": ergebnis, "grund": grund, "ausgabe": ausgabe}

        messlauf.arbeiter_beginnt(lauf)
        try:
            with mock.patch.object(prueflauf, "commit_pruefen", side_effect=pruefen), \
                    mock.patch.object(prueflauf, "in_sandbox", side_effect=lambda art, befehl, *a, **k: list(befehl)), \
                    mock.patch.object(prueflauf, "_kehren", return_value=""):
                antwort = self.ok(messlauf.ausfuehren(lauf))
        finally:
            messlauf.arbeiter_endet(lauf)
        self.assertEqual(gesehen["grund"], "abgeloest")
        self.assertLess(gesehen["dauer"], 30)
        self.assertEqual(gesehen["frei_davor"], 0)
        self.assertTrue(antwort["verspaetet"])
        self.assertEqual((self.zeile(lauf)["zustand"], self.zeile(lauf)["grund"]), ("fehler", "abgeloest"))
        self.assertEqual([d["id"] for d in self.kettendaten("messlauf.verspaetet")], [lauf])
        self.assertEqual(self.zeile(gesehen["neu"])["zustand"], "angefordert")
        self.assertNotIn(lauf, messlauf.LAUFEND)
        with kern.lesen() as db:
            self.assertEqual(messlauf.freie_slots(db, {"messlauf_slots": 1}), 1)
        self.assertIsNone(getattr(prueflauf.ABBRUCH, "pruefen", None))

    def test_negativ_ohne_neuen_lauf_bleibt_der_alte(self):
        story, _, neu, lauf = self.zwei_staende()
        fertig = self.offener_lauf(story, neu)
        self.setzen(fertig, zustand="gruen")
        vorher = self.zeile(lauf)
        self.nein(self.anfordern("a1-autor-1", story, "unittest"), "schon_gemessen")
        self.assertEqual(self.zeile(lauf), vorher)
        with mock.patch.object(messlauf, "_anlegen", side_effect=kern.Verweigert("stop")):
            self.nein(self.anfordern("a1-autor-1", story, "org-plattform"), "stop")
        self.assertEqual(self.zeile(lauf), vorher)
        self.assertEqual(self.kettendaten("messlauf.abgeloest"), [])

    def test_negativ_gleicher_kopf_weiter_messlauf_offen(self):
        story, _, _ = self.mit_baum()
        lauf = self.ok(self.anfordern("a1-autor-1", story, "unittest"))["id"]
        for zustand in messlauf.OFFEN:
            with self.subTest(zustand=zustand):
                self.setzen(lauf, zustand=zustand)
                self.assertIn(lauf, str(self.nein(self.anfordern("a1-autor-1", story, "unittest"), "messlauf_offen")))
                self.assertEqual(self.zeile(lauf)["zustand"], zustand)

    def test_negativ_veralteter_kopf_loest_neueren_lauf_nicht_ab(self):
        story, ordner, alt = self.mit_baum()
        self.committen(ordner, {"mandates/a1.md": "# Mandat A1, zweiter Stand\n"})
        lauf = self.ok(self.anfordern("a1-autor-1", story, "unittest"))["id"]
        vorher = self.zeile(lauf)
        with mock.patch.object(messlauf, "_koepfe", return_value=[("organisation", alt)]):
            self.nein(self.anfordern("a1-autor-1", story, "unittest"), "messlauf_offen")
        self.assertEqual(self.zeile(lauf), vorher)
        self.assertEqual(len(self.zeilen("messlaeufe")), 1)

    def test_abgeloester_lauf_zaehlt_nicht_als_messung_und_nicht_als_rot(self):
        story, alt, _, lauf = self.zwei_staende()
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        with kern.lesen() as db:
            self.assertIsNone(messlauf._schon(db, "organisation", alt, "unittest"))
            stand = messlauf.messplan_stand(db, [("organisation", alt, "unittest", [])])
        self.assertEqual((len(stand["fehlt"]), stand["rot"]), (1, []))
        self.assertNotEqual(self.zeile(lauf)["zustand"], "rot")

    def test_abgeloester_commit_darf_neu_gemessen_werden(self):
        story, alt, _, lauf = self.zwei_staende()
        neu = self.ok(self.anfordern("a1-autor-1", story, "unittest"))["id"]
        self.setzen(neu, zustand="gruen")
        with mock.patch.object(messlauf, "_koepfe", return_value=[("organisation", alt)]):
            wieder = self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        self.assertEqual(wieder["angefordert"][0]["commit"], alt)
        self.assertNotEqual(wieder["id"], lauf)

    def test_zustimmungslaeufe_unberuehrt(self):
        story, alt, _, _ = self.zwei_staende()
        with kern.transaktion() as db:
            db.execute("INSERT INTO zustimmungslaeufe (id, produkt, commit_hash, pruefung, zustand, angefordert_von, angefordert) "
                       "VALUES ('ZL-1', 'organisation', ?, 'unittest', 'angefordert', 'unternehmensarchitekt', ?)", (alt, kern.jetzt_iso()))
        vorher = self.zeilen("zustimmungslaeufe")
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        self.assertEqual(self.zeilen("zustimmungslaeufe"), vorher)


# --- S-704: Queue und Reservierung ------------------------------------------

class QueueTest(test_einarbeiten.EinarbeitenTest):
    def setUp(self):
        super().setUp()
        self.uhr = kern.jetzt()
        self.flicken(mock.patch.object(kern, "jetzt", side_effect=lambda: self.uhr))
        self.flicken(mock.patch.object(messlauf, "_messpruefungen", return_value={PRODUKT: ["unittest"]}))

    def flicken(self, ersatz):
        ersatz.start()
        self.addCleanup(ersatz.stop)

    def spaeter(self, sekunden):
        self.uhr = self.uhr + timedelta(seconds=sekunden)

    def zwei_stories(self):
        a = self.story_bereit(freigeben=False, pruefung="unittest")
        b = self.story_bereit(self.eintrag(a)["parent"], pruefung="unittest")
        return a, b

    def beide_berichtet(self):
        a, b = self.zwei_stories()
        baum_a = self.berichten(a, {"a.txt": "A\n"})
        self.spaeter(5)
        baum_b = self.berichten(b, {"b.txt": "B\n"}, agent="a1-autor-2")
        return a, b, baum_a, baum_b

    def gezogen_mit_commit(self, story):
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["ordner"]
        (ordner / "a.txt").write_text("A\n", encoding="utf-8")
        self.git(ordner, "add", "-A")
        self.git(ordner, *test_einarbeiten.GIT_ICH, "commit", "--quiet", "-m", "Story")
        return fence, ordner

    def melden(self, story, fence, fertig=True):
        with self.als("a1-autor-1"):
            return self.ok(backlog.bericht_abgeben(story, fence, "Bericht", ["commit"], fertig=fertig))

    def fortschreiben(self):
        with kern.transaktion() as db:
            return mergequeue.fortschreiben(db, kern.modell())

    def halter(self):
        with kern.lesen() as db:
            return {z["produkt"]: z["story"] for z in db.execute("SELECT * FROM merge_reservierungen")}

    def anzahl(self, tabelle, story, spalte="story"):
        with kern.lesen() as db:
            return db.execute(f"SELECT COUNT(*) FROM {tabelle} WHERE {spalte} = ?", (story,)).fetchone()[0]

    def sql(self, befehl, *werte):
        with kern.transaktion() as db:
            db.execute(befehl, werte)

    def messlauf_legen(self, story, commit, zustand):
        with kern.transaktion() as db:
            eintrag = db.execute("SELECT runde, team FROM eintraege WHERE id = ?", (story,)).fetchone()
            kennung = kern.neue_id(db, "ML")
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert, auswahl) "
                       "VALUES (?, ?, ?, ?, ?, ?, 'unittest', ?, 'a1-po', ?, '')",
                       (kennung, PRODUKT, story, eintrag["runde"], eintrag["team"], commit, zustand, kern.jetzt_iso()))
        return kennung

    def geplant(self, story):
        return [art for art, _, gegenstand in self.arbeit() if gegenstand == story]

    def bis_pruefungen(self, story):
        self.pruefen(story)
        self.bis_aussen(story)

    def abnehmen(self, story):
        with self.als("a1-po"):
            return backlog.abnehmen(story, messungen=self.abnahme_messungen(story))

    def bis_abnahme(self, story):
        self.bis_pruefungen(story)
        return self.ok(self.abnehmen(story))


class OhneEinarbeiten(QueueTest):
    """Teil (a): Zwischenstände und Schlussmessung."""

    def test_zwischenbericht_ohne_einarbeiten_angenommen(self):
        story = self.story_bereit()
        fence, _ = self.gezogen_mit_commit(story)
        self.main_weiter({"weiter.txt": "weiter\n"})
        self.melden(story, fence, fertig=False)
        self.assertEqual((self.anzahl("merge_warteschlange", story), self.halter()), (0, {}))

    def test_negativ_fertiger_bericht_ohne_einarbeiten_nicht_vorgespult(self):
        story = self.story_bereit(pruefung="unittest")
        fence, _ = self.gezogen_mit_commit(story)
        main = self.main_weiter({"weiter.txt": "weiter\n"})
        self.melden(story, fence)  # angenommen und eingereiht
        self.assertEqual(self.halter(), {PRODUKT: story})
        self.bis_pruefungen(story)
        self.nein(self.abnehmen(story), "hauptzweig_weiter")
        self.assertEqual(self.kopf(self.repo), main)

    def test_auftrag_verlangt_einarbeiten_nur_bei_konflikt(self):
        """k1 v2 (der Name stammt aus dem Kriterium): Alle Texte erlauben das Einarbeiten nur nach einer Rückgabe, deren Text es verlangt (Klasse 1), nie bei
        Klasse 2, und beschränken es nicht auf einen Konflikt."""
        story, andere = self.zwei_stories()
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            hinweis = self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["hinweis"]
        self.berichten(andere, {"b.txt": "B\n"}, agent="a1-autor-2")
        self.bis_pruefungen(andere)
        self.main_weiter({"weiter.txt": "weiter\n"})
        ersatz = self.nein(self.abnehmen(andere), "hauptzweig_weiter")["daten"]["ersatz"]

        wurzel = Path(kern.__file__).resolve().parent.parent
        schnittstellen = (wurzel / "plattformen" / "SCHNITTSTELLEN.md").read_text(encoding="utf-8")
        abschnitt = schnittstellen.split("## Merge-Queue (S-704)", 1)[1].split("\n## ", 1)[0]
        regeln = [r for p in profile.PROFILE.values() for r in p.get("regeln", []) if "Den Hauptzweig arbeitest du nicht selbst ein" in r]
        self.assertTrue(regeln, "die Arbeitsregel im Profil")
        texte = {"auftrag_ut": takt._auftrag_ut("S-1"), "auftrag_weiter": takt._auftrag_weiter("S-1", 1), "profil_regel": " ".join(regeln),
                 "profil_backlog": profile.PLATTFORM_WANN["backlog"], "werkzeug": werkstatt.einarbeiten_anfordern.werkzeug["description"],
                 "arbeitsbaum_hinweis": hinweis, "ersatz_hauptzweig_weiter": ersatz,
                 "playbook": (wurzel / "playbooks/story-bearbeitung.md").read_text(encoding="utf-8"),
                 "ablauf": (wurzel / "structure/weg-einer-story.md").read_text(encoding="utf-8"), "schnittstellen": abschnitt}
        nur_konflikt = re.compile(r"wegen (eines )?Konflikt|an einem Konflikt|Konflikt (gescheitert|scheiterte)|nur bei (einem )?Konflikt")
        # S-1705: die Ausnahme des Architekten im Wortlaut, in jedem Text neben der alten Regel.
        ausnahme = ("Ausnahme: Ist ein voller Lauf am eigenen Commit aus einem Grund der Umgebung rot (zum Beispiel sandbox_fehlt) und der Hauptzweig "
                    "inzwischen weiter, arbeitet der Umsetzer ihn ohne Rückgabe ein und misst den neuen Commit voll.")
        for name, text in texte.items():
            with self.subTest(text=name):
                self.assertIn("nur nach einer Rückgabe, deren Text es verlangt", text)
                self.assertRegex(text, r"nie bei geändertem Stand oder `objekte_unecht`")
                self.assertNotRegex(text, nur_konflikt)
                self.assertNotIn("sonst verweigert `bericht_abgeben`", text)
                self.assertNotIn("vor dem fertigen Bericht Pflicht", text)
                self.assertIn(ausnahme, text)
        # Kein Widerspruch zu den Rückgabetexten: nach geändertem Stand verlangt keiner das Einarbeiten.
        self.assertNotIn("einarbeiten_anfordern", integration.grund_stand(["Kopf"]))
        self.assertIn("einarbeiten_anfordern", integration.grund_hauptzweig("S-1", []))

    def berichtet_mit_messlauf(self, zustand):
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        kennung = self.messlauf_legen(story, self.kopf(ordner), zustand)
        self.main_weiter({"weiter.txt": "weiter\n"})
        return story, kennung

    def test_kein_einarbeitungsimpuls_bei_laufenden_messlaeufen(self):
        story, kennung = self.berichtet_mit_messlauf("angefordert")
        for zustand in ("angefordert", "laeuft"):
            with self.subTest(zustand=zustand):
                self.sql("UPDATE messlaeufe SET zustand = ? WHERE id = ?", zustand, kennung)
                self.assertEqual(self.geplant(story), [])
        self.sql("UPDATE messlaeufe SET zustand = 'gruen' WHERE id = ?", kennung)
        self.assertEqual(self.geplant(story), ["einarbeiten"], "Gegenprobe")

    def test_kein_einarbeitungsimpuls_bei_roten_messlaeufen(self):
        story, _ = self.berichtet_mit_messlauf("rot")
        self.assertEqual(self.geplant(story), [])
        self.assertEqual((self.eintrag(story)["status"], self.eintrag(story)["runde"]), ("in_arbeit", 1))

    def test_negativ_messlauf_am_nicht_zusammengefuehrten_commit_keine_schlussmessung(self):
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        alt = self.messlauf_legen(story, self.kopf(ordner), "gruen")
        self.main_weiter({"weiter.txt": "weiter\n"})

        def markiert():
            with kern.lesen() as db:
                return {z["id"]: z.get("nicht_schlussmessung", False) for z in messlauf.an_story(db, story)}
        self.assertEqual(markiert(), {alt: True})
        self.ok(self.schritt(story))
        neu = self.messlauf_legen(story, self.kopf(ordner), "gruen")
        self.assertEqual(markiert(), {alt: True, neu: False})

    def rueckgabetext(self):
        return self.letzter("prueflauf.zurueckgeben")["daten"]["grund"]

    def rat_zum_einarbeiten(self, story):
        return integration.grund_hauptzweig(story, [{"produkt": PRODUKT, "zweig": integration.hauptzweig(PRODUKT)}])

    def test_nur_plattform_arbeitet_ein_und_konflikt_geht_zurueck(self):
        """Vertreter Klasse 1: Beide Seiten ändern dieselbe Datei (`dateien_ueberlappen`, vor merge-tree)."""
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        alt = self.kopf(ordner)
        self.assertEqual(self.halter(), {PRODUKT: story})
        self.main_weiter({"a.txt": "anders\n"})
        self.assertEqual(self.geplant(story), ["einarbeiten"])
        daten = self.ok(self.schritt(story))
        self.assertEqual((daten["status"], self.eintrag(story)["status"], self.kopf(ordner)), ("zurueck", "zurueck", alt))
        self.assertEqual((daten["grund"], daten["produkte"]), ("dateien_ueberlappen", {PRODUKT: "dateien_ueberlappen"}))
        self.assertIn(self.rat_zum_einarbeiten(story), self.rueckgabetext())
        self.assertIn(integration.GRUENDE_EINARBEITEN["dateien_ueberlappen"], self.rueckgabetext())
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: story}, "S-1397: die Story behält ihre Reservierung kurz")
        self.spaeter(3600)
        self.fortschreiben()
        self.assertEqual(self.halter(), {}, "die Story verlässt die Queue")

    def test_klasse_zwei_objekte_unecht_ohne_rat_zum_einarbeiten(self):
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "A\n"})
        alt = self.kopf(ordner)
        self.main_weiter({"weiter.txt": "weiter\n"})
        with mock.patch.object(integration, "objekte_pruefen", return_value="fsck"):
            daten = self.ok(self.schritt(story))
        self.assertEqual((daten["status"], daten["grund"], daten["produkte"]), ("zurueck", "objekte_unecht", {PRODUKT: "objekte_unecht"}))
        self.assertEqual((self.eintrag(story)["status"], self.kopf(ordner)), ("zurueck", alt))
        self.assertNotIn(self.rat_zum_einarbeiten(story), self.rueckgabetext())
        self.assertNotIn("Hauptzweig ist weiter", self.rueckgabetext())
        self.assertIn(integration.GRUENDE_EINARBEITEN[integration.GRUND_OBJEKTE], self.rueckgabetext())
        self.assertIn("Arbeite den Hauptzweig nicht selbst ein und berichte nicht neu", self.rueckgabetext())
        self.fortschreiben()
        self.assertEqual(self.halter(), {}, "die Story verlässt die Queue")


# k1 (a): die drei Klassen beim Einarbeiten nach dem fertigen Bericht, wie das Kriterium sie nennt.
KLASSE_1 = frozenset("""kein_commit kein_hauptzweig fremder_arbeitsbaum vorgang_offen arbeitsbaum_nicht_sauber ignorierte_datei keine_merge_basis
    mehrere_merge_basen git_steuerdatei untermodul sperrliste dateien_ueberlappen konflikt git_fehler festpruefung_rot festpruefung_nicht_moeglich deckel
    git_identitaet_ungueltig einarbeiten_fehlgeschlagen merge_baum_falsch zuruecksetzen_fehlgeschlagen""".split())
KLASSE_2 = frozenset({"objekte_unecht", "stand_geaendert"})
KLASSE_3 = frozenset("""hauptzweig_reserviert pflicht_messlauf kein_hauptzweig status_falsch story_geaendert laeuft stop git_konfiguration_unsicher
    objekte_zeitlimit objekte_ungeprueft etappenlauf_rot""".split())  # etappenlauf_rot: S-473 k1 (T-99, Merge-Stopp)
# Die Quellen, für die die Liste abschließend ist, und die Funktionen, deren Gründe eine Quelle durchreicht.
QUELLEN = ((integration, "einarbeitbar"), (integration, "_feste_pruefungen"), (integration, "einarbeiten"), (integration, "objekte_verlangen"),
           (mergequeue, "verlangen"), (takt, "_nach_dem_bericht"), (takt, "_einarbeiten"), (takt, "_einarbeiten_frei"),
           # S-1784: Teile von `einarbeiten`, seit der Takt außerhalb der Schreibtransaktion rechnet und mergt
           (integration, "einarbeiten_ohne_sperre"), (integration, "ohne_git_buchen"), (integration, "_noch_frei"), (integration, "_gescheitert"),
           (integration, "_buchen_nach_bericht"))
HILFEN = ((integration, "objekte_verweigern"),  # aus objekte_verlangen
          (integration, "firmen_identitaet"),  # `fehler.grund` an _nicht_eingearbeitet
          (prueflauf, "_unsicher"))  # git_konfiguration_unsicher aus den git-Aufrufen
# Gründe, die der Code als Ausdruck durchreicht, und woher sie kommen (unten aufgelöst). Jeder andere Ausdruck lässt den Test fehlschlagen.
DURCHGEREICHT = {
    "einarbeiten": ["raise MergeFaellig(True, pruefungen, identitaet, alt, baeume, pflichten)",  # kein Grund: fängt einarbeiten_ohne_sperre (S-1784)
                    "rueckgabe: fehler.grund",  # firmen_identitaet
                    "rueckgabe: gescheitert[0]['grund']",  # die Einträge mit "grund" in _gescheitert
                    "rueckgabe: nein[0]['grund']"],  # einarbeitbar und _feste_pruefungen
    "einarbeiten_ohne_sperre": ["rueckgabe: gescheitert[0]['grund']"],  # _gescheitert
    "_feste_pruefungen": ["eintrag: fehler.grund"],  # nur die Gründe aus `fehler.grund not in (...)`
    "objekte_verlangen": ["raise befund['fehler']"],  # Weigerung aus objekte_vorab, ein git-Aufruf
}


class Klassenliste(unittest.TestCase):
    @staticmethod
    def knoten(modul, name):
        baum = ast.parse(Path(modul.__file__).read_text(encoding="utf-8"))
        return next(k for k in baum.body if isinstance(k, ast.FunctionDef) and k.name == name)

    @staticmethod
    def gruende(funktion, modul):
        """Die Gründe im Quelltext einer Funktion, je Art: `nein("x")`, `kern.Verweigert("x")`, viertes Argument von `_nicht_eingearbeitet`, `codes=` und
        `rueckgabe_code=` einer Rückgabe, `{"grund": "x"}` (Übersprung getrennt; Antworten mit `status` zählen nicht) und der Filter `fehler.grund not in`.
        `offen` nennt jeden Ausdruck, den diese Funktion nicht auflösen kann, und jedes `raise` außer `kern.Verweigert`."""
        funde = {art: set() for art in ("nein", "verweigert", "rueckgabe", "codes", "eintrag", "uebersprungen", "filter")}
        offen = []

        def nimm(art, ausdruck):
            if isinstance(ausdruck, ast.Constant) and isinstance(ausdruck.value, str):
                funde[art].update({ausdruck.value} - {""})
            elif isinstance(ausdruck, ast.IfExp):
                nimm(art, ausdruck.body)
                nimm(art, ausdruck.orelse)
            elif isinstance(ausdruck, ast.Name) and ausdruck.id.startswith("GRUND_"):
                funde[art].add(getattr(modul, ausdruck.id))
            else:
                offen.append(f"{art}: {ast.unparse(ausdruck)}")

        uebersprungen = {id(a) for k in ast.walk(funktion) if isinstance(k, ast.Call) and ast.unparse(k.func) == "uebersprungen.append" for a in k.args}
        for k in ast.walk(funktion):
            if isinstance(k, ast.Call):
                ziel = ast.unparse(k.func)
                if ziel == "nein":
                    nimm("nein", k.args[0])
                elif ziel == "kern.Verweigert":
                    nimm("verweigert", k.args[0])
                elif ziel == "_nicht_eingearbeitet":
                    nimm("rueckgabe", k.args[3])
                for wort in k.keywords:
                    if wort.arg == "codes":
                        for element in getattr(wort.value, "elts", [wort.value]):
                            nimm("codes", element)
                    elif wort.arg == "rueckgabe_code":
                        nimm("codes", wort.value)
            elif isinstance(k, ast.Dict):
                felder = {s.value: w for s, w in zip(k.keys, k.values) if isinstance(s, ast.Constant)}
                if "grund" in felder and "status" not in felder:
                    nimm("uebersprungen" if id(k) in uebersprungen else "eintrag", felder["grund"])
            elif isinstance(k, ast.Compare) and ast.unparse(k.left) == "fehler.grund" and isinstance(k.ops[0], ast.NotIn):
                for element in k.comparators[0].elts:
                    nimm("filter", element)
            elif isinstance(k, ast.Raise) and k.exc is not None and not (isinstance(k.exc, ast.Call) and ast.unparse(k.exc.func) == "kern.Verweigert"):
                offen.append(f"raise {ast.unparse(k.exc)}")
        return funde, sorted(offen)

    def ermitteln(self, baeume):
        """{Klasse: Gründe} allein aus dem Quelltext (`baeume` {(Modul, Name): Knoten}) und GRUENDE_EINARBEITEN. Prüft dabei, woher die Gründe kommen."""
        je = {}
        for (modul, name), funktion in baeume.items():
            je[name], offen = self.gruende(funktion, modul)
            self.assertEqual(offen, DURCHGEREICHT.get(name, []), f"{name}: neuer oder weggefallener durchgereichter Grund")
        quellen = [name for _, name in QUELLEN]
        for name in quellen:
            if name != "einarbeitbar":
                self.assertEqual(je[name]["nein"], set(), name)
            if name not in ("einarbeiten", "_feste_pruefungen", "einarbeitbar", "_gescheitert"):
                self.assertEqual(je[name]["eintrag"] | je[name]["rueckgabe"], set(), name)
        nein = je["einarbeitbar"]["nein"] | je["einarbeitbar"]["eintrag"]
        feste = je["_feste_pruefungen"]["filter"] | je["_feste_pruefungen"]["eintrag"]
        schritt = je["einarbeiten"]["rueckgabe"] | je["einarbeiten"]["eintrag"] | je["_gescheitert"]["eintrag"]
        identitaet = je["firmen_identitaet"]["verweigert"]
        rueckgabe = nein | feste | schritt | identitaet
        self.assertEqual(rueckgabe - set(integration.GRUENDE_EINARBEITEN), set(), "Nein-Grund ohne Text in GRUENDE_EINARBEITEN")
        self.assertEqual(set(integration.GRUENDE_EINARBEITEN) - rueckgabe, set(), "Text in GRUENDE_EINARBEITEN ohne Grund im Code")
        eigene = set().union(*(je[name]["codes"] for name in quellen))  # Rückgaben mit eigenem Text, ohne _nicht_eingearbeitet
        unsicher = je["_unsicher"]["verweigert"]
        self.assertEqual(unsicher, {integration.GRUND_UNSICHER})
        ohne_rueckgabe = set().union(unsicher, je["objekte_verweigern"]["verweigert"], *(je[n]["verweigert"] | je[n]["uebersprungen"] for n in quellen))
        # objekte_unecht ist die einzige Weigerung, die `einarbeiten` fängt und zur Rückgabe ohne Rat macht (`_nicht_eingearbeitet`).
        return {1: rueckgabe - {integration.GRUND_OBJEKTE}, 2: eigene | (rueckgabe & {integration.GRUND_OBJEKTE}),
                3: ohne_rueckgabe - {integration.GRUND_OBJEKTE}}

    def test_klassenliste_entspricht_den_gruenden_im_code(self):
        baeume = {(modul, name): self.knoten(modul, name) for modul, name in QUELLEN + HILFEN}
        im_code = self.ermitteln(baeume)
        liste = {1: set(KLASSE_1), 2: set(KLASSE_2), 3: set(KLASSE_3)}
        self.assertEqual(im_code, liste)
        self.assertEqual((KLASSE_1 & KLASSE_2, KLASSE_2 & KLASSE_3, KLASSE_1 & KLASSE_3), (set(), set(), {"kein_hauptzweig"}))
        # Der Rat zum Einarbeiten fehlt in _nicht_eingearbeitet genau bei objekte_unecht (Klasse 2).
        rat = next(k for k in ast.walk(self.knoten(integration, "_nicht_eingearbeitet")) if isinstance(k, ast.IfExp))
        self.assertEqual(ast.unparse(rat), "'' if grund == GRUND_OBJEKTE else grund_hauptzweig(eintrag['id'], alt) + ' '")
        # Gegenprobe: Ein Grund, der im Code hinzukommt oder wegfällt, ändert das Ermittelte.
        mehr_baeume = {schluessel: copy.deepcopy(k) for schluessel, k in baeume.items()}
        mehr_baeume[(takt, "_einarbeiten")].body += ast.parse("raise kern.Verweigert('neuer_grund')").body
        self.assertIn("neuer_grund", self.ermitteln(mehr_baeume)[3])
        weg = {schluessel: copy.deepcopy(k) for schluessel, k in baeume.items()}
        weg[(takt, "_einarbeiten")].body = [ast.Pass()]  # `stop` entsteht nur dort
        self.assertEqual(liste[3] - self.ermitteln(weg)[3], {"stop"})
        ohne_text = {schluessel: copy.deepcopy(k) for schluessel, k in baeume.items()}
        ohne_text[(integration, "einarbeitbar")].body += ast.parse("nein('ohne_text')").body
        with self.assertRaisesRegex(AssertionError, "ohne Text in GRUENDE_EINARBEITEN"):
            self.ermitteln(ohne_text)


class Reservierung(QueueTest):
    """Teil (b): Queue und Reservierung."""

    def test_negativ_zweite_story_waehrend_reservierung_verweigert_ohne_runde(self):
        a, b, _, _ = self.beide_berichtet()
        self.assertEqual(self.halter(), {PRODUKT: a})
        self.bis_pruefungen(b)
        vorher, main, rueckgaben = self.eintrag(b), self.kopf(self.repo), self.anzahl("rueckgaben", b, "eintrag")
        self.nein(self.abnehmen(b), "hauptzweig_reserviert")
        nachher = self.eintrag(b)
        self.assertEqual([nachher[k] for k in ("status", "runde", "auto_rueckgaben")], [vorher[k] for k in ("status", "runde", "auto_rueckgaben")])
        self.assertEqual((self.anzahl("rueckgaben", b, "eintrag"), self.kopf(self.repo)), (rueckgaben, main), "keine Rückgabe gezählt")

    def test_reservierung_beginnt_auch_bei_messlauf_vor_dem_bericht(self):
        story = self.story_bereit()
        fence, ordner = self.gezogen_mit_commit(story)
        kennung = self.messlauf_legen(story, self.kopf(ordner), "gruen")
        self.melden(story, fence)
        self.assertEqual(self.halter(), {PRODUKT: story})
        for zustand in ("angefordert", "laeuft"):  # auch nach dem Bericht angefordert oder laufend
            with self.subTest(zustand=zustand):
                self.sql("UPDATE messlaeufe SET zustand = ? WHERE id = ?", zustand, kennung)
                self.fortschreiben()
                self.assertEqual(self.halter(), {PRODUKT: story})

    def test_kein_einarbeiten_der_wartenden_waehrend_reservierung(self):
        a, b, _, baum_b = self.beide_berichtet()
        alt = self.kopf(baum_b)
        self.main_weiter({"weiter.txt": "weiter\n"})
        self.assertEqual((self.geplant(a), self.geplant(b)), (["einarbeiten"], []))
        with self.assertRaises(kern.Verweigert) as fehler:
            with kern.transaktion() as db:
                integration.einarbeiten(db, self.eintrag(b), [])
        self.assertEqual((fehler.exception.grund, self.kopf(baum_b), self.eintrag(b)["runde"]), ("hauptzweig_reserviert", alt, 1))

    def test_reihenfolge_fifo(self):
        a, b = self.zwei_stories()
        self.berichten(b, {"b.txt": "B\n"}, agent="a1-autor-2")  # die später angelegte berichtet zuerst
        self.spaeter(5)
        self.berichten(a, {"a.txt": "A\n"})
        self.assertEqual(self.halter(), {PRODUKT: b})
        self.assertEqual(self.geplant(a), [])
        self.assertNotEqual(self.geplant(b), [])

    def test_reservierung_aller_produkte_atomar_ohne_verklemmung(self):
        a, b, _, _ = self.beide_berichtet()
        self.sql("DELETE FROM merge_reservierungen")
        for story, produkt in ((a, "zweites"), (b, "zweites"), (b, "drittes")):
            self.sql("INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) VALUES (?, 1, ?, 'c', 'R', 't')", story, produkt)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: a, "zweites": a}, "b bekommt auch das freie Produkt `drittes` nicht")
        self.sql("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", a)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b, "zweites": b, "drittes": b})

    def test_reservierung_endet_bei_abnahme_rueckgabe_und_roter_schlussmessung(self):
        a, b, baum_a, _ = self.beide_berichtet()
        rot = self.messlauf_legen(a, self.kopf(baum_a), "rot")
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b}, "rote Schlussmessung")
        self.sql("DELETE FROM messlaeufe WHERE id = ?", rot)
        self.sql("UPDATE eintraege SET status = 'zurueck', bericht_fertig = 0 WHERE id = ?", b)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: a}, "Rückgabe")
        self.bis_abnahme(a)
        self.fortschreiben()
        self.assertEqual(self.halter(), {}, "Abnahme")

    def test_fristablauf_gibt_frei_und_reiht_hinten_ein(self):
        a, b, _, _ = self.beide_berichtet()  # a hält seit 5 Sekunden
        self.spaeter(14400 - 6)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: a})
        self.spaeter(1)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b})
        self.spaeter(14400)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: a}, "a steht jetzt hinter b und ist danach wieder dran")

    def test_ende_weckt_erste_wartende(self):
        a, b, _, _ = self.beide_berichtet()
        self.main_weiter({"weiter.txt": "weiter\n"})
        self.assertEqual(self.geplant(b), [])
        self.sql("UPDATE eintraege SET status = 'zurueck', bericht_fertig = 0 WHERE id = ?", a)
        self.assertEqual(self.geplant(b), ["einarbeiten"])
        self.ok(self.schritt(b))
        self.assertEqual((self.halter(), self.geplant(b)), ({PRODUKT: b}, ["prueflauf"]))

    def test_zusammengefuehrte_messung_der_ersten_story_bleibt_gueltig(self):
        a, b, baum_a, _ = self.beide_berichtet()
        self.bis_pruefungen(a)
        self.assertEqual(self.geplant(b), [])
        gemessen = self.kopf(baum_a)  # die Abnahme räumt den Arbeitsbaum
        self.ok(self.abnehmen(a))  # ohne Patch kein hauptzweig_weiter
        self.assertEqual(self.kopf(self.repo), gemessen)

    def test_gruender_patch_bricht_reservierung_nicht_und_wird_nicht_blockiert(self):
        a, b, _, _ = self.beide_berichtet()
        patch = self.main_weiter({"patch.txt": "Patch\n"})
        self.fortschreiben()
        self.assertEqual((self.halter(), self.kopf(self.repo)), ({PRODUKT: a}, patch))
        self.ok(self.schritt(a))
        self.assertEqual((self.halter(), len(self.zeilen(a)), self.zeilen(b)), ({PRODUKT: a}, 1, []))

    def test_negativ_nicht_zusammengefuehrter_commit_nicht_abgenommen(self):
        story = self.story_bereit(pruefung="unittest")
        self.berichten(story, {"a.txt": "A\n"})
        self.bis_pruefungen(story)
        main = self.main_weiter({"weiter.txt": "weiter\n"})
        self.nein(self.abnehmen(story), "hauptzweig_weiter")
        self.assertEqual((self.kopf(self.repo), self.eintrag(story)["status"]), (main, "geprueft_aussen"))

    def test_eine_schlussmessung_je_story_bei_zwei_stories(self):
        a, b, _, _ = self.beide_berichtet()
        self.assertEqual(self.geplant(b), [])
        self.bis_abnahme(a)
        self.fortschreiben()
        self.ok(self.schritt(b))
        self.bis_abnahme(b)
        self.assertEqual((self.anzahl("prueflaeufe", a), self.anzahl("prueflaeufe", b)), (1, 1))


class AngehaltenesZiel(QueueTest):
    """S-803 (Z-43): Ein angehaltenes Ziel bekommt keinen T-UT und keine Merge-Reservierung; das laufende Ziel wird nicht gebremst."""

    def getrennte_ziele(self, a):
        """Story `a` gehört zum Ziel Z-ANG (angehalten), jede andere zu Z-LAUF."""
        import buchung
        import fristuhr

        self.flicken(mock.patch.object(buchung, "ziel_von", side_effect=lambda db, story: "Z-ANG" if story == a else "Z-LAUF"))
        with kern.transaktion() as db:
            fristuhr.pause_beginnen(db, "angehalten", "Z-ANG", "test")

    def test_1_angehaltene_story_bekommt_keinen_tut_laufende_schon(self):
        a, b = self.zwei_stories()
        self.sql("UPDATE eintraege SET status = 'bereit' WHERE id IN (?, ?)", a, b)
        # Genau ein freier T-UT: Die Testfirma hat zwei (a1-autor-1, a1-autor-2); der zweite ist archiviert, also nicht frei.
        kern.json_schreiben(kern.overlay_ordner() / "a1-autor-2.json", {"id": "a1-autor-2", "status": "archiviert"})
        modell = kern.modell()
        frei = [k for k in modell["teams"]["A1"]["umsetzung"] if modell["agents"][k].get("status") != "archiviert"]
        self.assertEqual(modell["agents"]["a1-autor-2"]["status"], "archiviert")
        self.assertEqual(frei, ["a1-autor-1"], "genau ein freier T-UT")
        self.getrennte_ziele(a)
        self.assertEqual((self.geplant(a), self.geplant(b)), ([], ["umsetzung"]))
        self.assertEqual([agent for art, agent, gegenstand in self.arbeit() if art == "umsetzung" and gegenstand == b], ["a1-autor-1"])

    def test_2_mergequeue_plan_gibt_reservierung_des_angehaltenen_ziels_frei(self):
        a, b, _, _ = self.beide_berichtet()
        self.assertEqual(self.halter(), {PRODUKT: a})
        self.getrennte_ziele(a)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b}, "a ist angehalten, b reserviert")

ZWEI = "zwei"


class WarteschlangeJeProdukt(QueueTest):
    """T-92: Abnahme und Zusammenführen laufen je Produkt durch eine Warteschlange in fester Reihenfolge; Produkte blockieren sich nicht. Zwei echte
    temporäre Produkt-Repos."""

    def setUp(self):
        super().setUp()
        self.flicken(mock.patch.object(messlauf, "_messpruefungen", return_value={PRODUKT: ["unittest"], ZWEI: ["unittest"]}))
        self.zwei = self.home / "produkte" / ZWEI
        self.zwei.mkdir(parents=True)
        (self.zwei / "README.md").write_text("Zwei\n", encoding="utf-8")
        self.git(self.zwei, "init", "--quiet", "-b", "main")
        self.committen_in(self.zwei, "Start")

    def committen_in(self, ordner, nachricht):
        self.git(ordner, "add", "-A")
        self.git(ordner, *test_einarbeiten.GIT_ICH, "-c", "core.hooksPath=/dev/null", "commit", "--quiet", "-m", nachricht)

    def drei(self):
        a = self.story_bereit(freigeben=False, pruefung="unittest")
        feature = self.eintrag(a)["parent"]
        b = self.story_bereit(feature, freigeben=False, pruefung="unittest")
        return a, b, self.story_bereit(feature, pruefung="unittest")

    def berichten_in(self, story, *produkte, agent="a1-autor-1"):
        """Fertiger Bericht mit je einem Commit in den genannten Produkten. Liefert {produkt: Arbeitsbaum}."""
        with self.als(agent):
            fence = self.ok(backlog.ziehen(story))["fence"]
            ordner = {p: self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, p))["ordner"] for p in produkte}
        for baum in ordner.values():
            (baum / f"{story}.txt").write_text(f"{story}\n", encoding="utf-8")
            self.committen_in(baum, f"Story {story}")
        with self.als(agent):
            self.ok(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]))
        return ordner

    def zwei_in_probe_eine_in_zwei(self):
        """a hält `probe`, b wartet dort, c berichtet zuletzt und nur in `zwei`."""
        a, b, c = self.drei()
        self.berichten_in(a, PRODUKT)
        self.spaeter(5)
        self.berichten_in(b, PRODUKT, agent="a1-autor-2")
        self.spaeter(5)
        return a, b, c, self.berichten_in(c, ZWEI)[ZWEI]

    def test_t92_gleiches_produkt_nacheinander_in_der_reihenfolge_der_berichte(self):
        """Drei Berichte in derselben Sekunde, nicht in der Reihenfolge der Kennungen: abgenommen und zusammengeführt wird genau in der Reihenfolge der
        Berichte. Die Plattform arbeitet je Wartender ein und misst neu, ohne Rückgabe und ohne neue Runde."""
        a, b, c = self.drei()
        reihe = [c, a, b]
        for story, agent in zip(reihe, ("a1-autor-1", "a1-autor-2", "a1-autor-1")):
            self.berichten_in(story, PRODUKT, agent=agent)
        for story in reihe:
            self.bis_pruefungen(story)
        for platz, story in enumerate(reihe):
            self.fortschreiben()
            self.assertEqual(self.halter(), {PRODUKT: story}, f"Platz {platz}")
            main = self.kopf(self.repo)
            for spaetere in reihe[platz + 1:]:
                self.assertEqual(self.nein(self.abnehmen(spaetere), "hauptzweig_reserviert")["daten"]["reserviert"], {PRODUKT: story})
            self.assertEqual(self.kopf(self.repo), main, "keine spätere Story kommt vor ihr in den Hauptzweig")
            if platz:  # der Hauptzweig ist seit ihrer Messung weiter: auch die Halterin kommt erst nach dem Einarbeiten hinein
                stand = self.eintrag(story)["status"]
                self.assertEqual(self.nein(self.abnehmen(story), "hauptzweig_weiter")["daten"]["produkt"], PRODUKT)
                self.assertEqual((self.eintrag(story)["status"], self.eintrag(story)["runde"], self.anzahl("rueckgaben", story, "eintrag")), (stand, 1, 0),
                                 "hauptzweig_weiter zählt nicht als Runde")
                self.assertEqual((self.halter(), self.kopf(self.repo)), ({PRODUKT: story}, main))
                self.assertEqual(self.schritt(story)["daten"]["status"], "eingearbeitet")
                self.assertEqual(self.geplant(story), ["prueflauf"], "neu gemessen am Merge-Commit")
                self.pruefen(story)
            self.assertEqual([v["produkt"] for v in self.ok(self.abnehmen(story))["hauptzweig"]], [PRODUKT])
            self.assertNotEqual(self.kopf(self.repo), main)
            self.assertEqual((self.eintrag(story)["runde"], self.anzahl("rueckgaben", story, "eintrag")), (1, 0),
                             "weder Warten noch Einarbeiten zählt als Runde")
        self.fortschreiben()
        self.assertEqual(self.halter(), {})

    def test_t92_produkte_blockieren_sich_nicht_bis_zur_abnahme(self):
        a, b, c, baum = self.zwei_in_probe_eine_in_zwei()
        self.assertEqual(self.halter(), {PRODUKT: a, ZWEI: c}, "die zuletzt berichtete Story hält das freie Produkt sofort")
        self.assertEqual((self.geplant(b), self.geplant(c)), ([], ["prueflauf"]))
        gemessen, main = self.kopf(baum), self.kopf(self.repo)
        self.bis_abnahme(c)  # vor a und b
        self.assertEqual((self.kopf(self.zwei), self.kopf(self.repo)), (gemessen, main))
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: a}, "die Reihe in `probe` ist unberührt")
        self.assertEqual(self.geplant(b), [])

    def test_t92_einarbeiten_je_produkt_unabhaengig(self):
        a, b, c, baum = self.zwei_in_probe_eine_in_zwei()
        (self.zwei / "weiter.txt").write_text("weiter\n", encoding="utf-8")
        self.committen_in(self.zwei, "main weiter")
        self.main_weiter({"weiter.txt": "weiter\n"})
        self.assertEqual((self.geplant(a), self.geplant(b), self.geplant(c)), (["einarbeiten"], [], ["einarbeiten"]))
        self.assertEqual(self.schritt(c)["daten"]["status"], "eingearbeitet")
        self.assertTrue((baum / "weiter.txt").is_file())
        self.assertEqual(self.halter(), {PRODUKT: a, ZWEI: c})
        self.assertEqual((self.geplant(a), self.geplant(b), self.geplant(c)), (["einarbeiten"], [], ["prueflauf"]))

    def test_t92_rot_und_fristablauf_bleiben_in_ihrem_produkt(self):
        a, b, c, _ = self.zwei_in_probe_eine_in_zwei()
        with kern.lesen() as db:
            commit = db.execute("SELECT commit_hash FROM berichtsstaende WHERE story = ?", (a,)).fetchone()[0]
        rot = self.messlauf_legen(a, commit, "rot")
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b, ZWEI: c}, "rote Schlussmessung von a")
        self.sql("DELETE FROM messlaeufe WHERE id = ?", rot)
        self.spaeter(FRIST - 5)
        self.sql("UPDATE merge_reservierungen SET bis = ? WHERE produkt = ?", self.uhr.isoformat(timespec="seconds"), PRODUKT)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: a, ZWEI: c}, "Fristablauf von b")

    def test_t92_negativ_story_in_beiden_produkten_wartet_auf_beide(self):
        """Gegenprobe: Blockiert wird nur, wer ein Produkt gemeinsam hat; dann gilt die Reihenfolge, auch im freien Produkt."""
        a, beide, c = self.drei()
        self.berichten_in(a, PRODUKT)
        self.spaeter(5)
        self.berichten_in(beide, PRODUKT, ZWEI, agent="a1-autor-2")
        self.spaeter(5)
        self.berichten_in(c, ZWEI)
        self.assertEqual(self.halter(), {PRODUKT: a}, "alle Produkte oder keines; c überholt nicht")
        self.bis_abnahme(a)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: beide, ZWEI: beide})
        self.bis_pruefungen(c)
        main = self.kopf(self.zwei)
        self.nein(self.abnehmen(c), "hauptzweig_reserviert")
        self.assertEqual((self.kopf(self.zwei), self.eintrag(c)["runde"]), (main, 1))

    def test_t92_negativ_ohne_frist_keine_reservierung(self):
        """Fehlt die Frist im Modell, reserviert die Plattform in keinem Produkt; der Platz in der Warteschlange bleibt.
        Die Wirkung auf die Abnahme prüft dieser Test nicht."""
        a, b, c, _ = self.zwei_in_probe_eine_in_zwei()
        self.sql("DELETE FROM merge_reservierungen")
        for wert in (None, 0, -1, True, "14400"):
            with self.subTest(frist=wert):
                with kern.transaktion() as db:
                    mergequeue.fortschreiben(db, {**kern.modell(), "platforms": {"merge_queue": {"reservierung_frist_s": wert}}})
                self.assertEqual(self.halter(), {})
                self.assertEqual([self.anzahl("merge_warteschlange", s) for s in (a, b, c)], [1, 1, 1])


# --- S-705: Release-Vorrang ---------------------------------------------------

FRIST = 14400  # Daten: model/platforms.yaml, merge_queue.reservierung_frist_s


class ReleaseTest(QueueTest):
    def kennzeichnen(self, eintrag, release=True):
        with self.als("a1-po"):
            return self.ok(backlog.release_kennzeichnen(eintrag, release))

    def messen(self, story, commit, zustand="gruen"):
        """Ein Pflicht-Messlauf am `commit`, danach schreibt die Plattform die Queue fort wie bei der Anforderung."""
        kennung = self.messlauf_legen(story, commit, zustand)
        self.fortschreiben()
        return kennung

    def release_vor_bericht(self, story):
        """Release-Story, gezogen und committet, mit grünem Pflicht-Messlauf am Kopf: Die Reservierung hat vor dem Bericht begonnen."""
        self.kennzeichnen(story)
        fence, ordner = self.gezogen_mit_commit(story)
        lauf = self.messen(story, self.kopf(ordner))
        return fence, ordner, lauf

    def beginn(self, story):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT * FROM merge_release WHERE story = ?", (story,)))

    def weitere_produkte(self, *paare):
        """Zusätzliche berichtete Produkte nur in den Daten (wie `test_reservierung_aller_produkte_atomar_ohne_verklemmung`)."""
        for story, produkt in paare:
            self.sql("INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) VALUES (?, 1, ?, 'c', 'R', 't')", story, produkt)

    def drei_stories(self):
        a = self.story_bereit(freigeben=False, pruefung="unittest")
        feature = self.eintrag(a)["parent"]
        b = self.story_bereit(feature, freigeben=False, pruefung="unittest")
        return a, b, self.story_bereit(feature, pruefung="unittest")
