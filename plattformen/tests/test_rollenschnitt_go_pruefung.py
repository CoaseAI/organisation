# Herkunft: test_rollenschnitt_0140.py (S-685: nach Version benannte Datei aufgelöst, Klassen und Methoden unverändert übernommen).
# Geprüfte Module: takt (GoPruefungImTakt), aussen (Selbstpruefung, Organisation, MessungErstMessbar, Texte), bus (Texte).
"""0.14.0, Baustein 1: Rollenschnitt Stab/Architekt (Richtung Gruender 14.11.: „Der Stab arbeitet im bzw. mit dem Unternehmen. Der Architekt arbeitet am
Unternehmen.“, Eintrag 064). Die Go-Prüfung unter einem Go vorab macht der Stab: Der Takt weckt ihn aus dem Zustand (Arbeit go_pruefung, Modell fest Opus),
er prüft nie einen eigenen Schritt (go_selbst_angelegt), aus dem Produkt organisation und für die Einheit O gibt es keinen go-Schritt, auch nicht für Gruender
(go_nicht_aus_organisation), und eine Messung schließt niemand ab, bevor sie messbar ist (noch_nicht_messbar). Die umgestellten Erwartungen von 0.13.0 stehen
in `test_go`, `test_objektdatenbank_einwand` und `test_regeln_rechte_takt`."""
import json
from datetime import timedelta
from unittest import mock

from hilfe import kleines_modell, schreibe_json
from test_go import ARCHITEKT, STAB, GoTest
from test_launcher import LauferTest
from test_planung import Block2Hilfe
from test_zustimmung import modell_mit_o

import test_planung  # nur der Aufbau der Messungen; als Name hier liefen ihre Tests doppelt

import aussen
import bus
import cli
import kern
import takt


def go_arbeit(agent=STAB):
    return [a for a in takt.faellige_arbeit(kern.modell())[0] if a["art"] == "go_pruefung" and a["agent"] == agent]


def erinnern(stunden):
    with mock.patch.object(kern, "jetzt", return_value=kern.jetzt() + timedelta(hours=stunden)):
        takt._aussen_erinnern(kern.modell())


def an_gruender(vorgang):
    with kern.lesen() as db:
        return [z["inhalt"] for z in db.execute("SELECT inhalt FROM nachrichten WHERE vorgang = ? AND an = 'gruender' ORDER BY rowid", (vorgang,))]


class GoPruefungImTakt(LauferTest, GoTest):
    """Weckpfad B: Der Takt leitet die Arbeit go_pruefung aus dem Zustand ab (`aussen.go_pruefung_offen`, dieselbe Bedingung wie `go_pruefung_vermerken`), je
    Schritt eine, Zustand Kennung und Prüfsumme, Modell `takt.GO_PRUEFUNG_MODELL` (Opus), auch wenn die Rolle ein anderes Modell hat."""

    def setUp(self):
        super().setUp()
        m = kleines_modell()  # Die Rolle des Stabs bekommt hier Sonnet: Die Go-Prüfung läuft trotzdem mit Opus.
        next(b for b in m["blueprints"] if b["id"] == "stabs-agent")["modell"] = "claude-sonnet-5-6"
        schreibe_json(kern.modell_pfad(), m)

    def test_takt_weckt_den_stab_mit_opus(self):
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        bitte = [n for n in self.nachrichten(kennung) if n["an"] == STAB]
        self.assertEqual([n["decke"] for n in bitte], ["ask"], "die Bitte weckt nicht über den Eingang")
        arbeit = go_arbeit()
        self.assertEqual(len(arbeit), 1)
        self.assertEqual((arbeit[0]["gegenstand"], arbeit[0]["zustand"], arbeit[0]["modell"]),
                         (kennung, f"{kennung}|{self.zeile(kennung)['paket_sha256']}", "claude-opus-5-6"))
        for teil in (kennung, f"laufzeit/aussen/{kennung}/paket/", "go_pruefung_vermerken", self.p):
            self.assertIn(teil, arbeit[0]["auftrag"])
        with kern.lesen() as db:
            bitte_id = db.execute("SELECT id FROM nachrichten WHERE vorgang = ? AND an = ?", (kennung, STAB)).fetchone()["id"]
        eingang = [a for a in takt.faellige_arbeit(kern.modell())[0] if a["art"] == "eingang" and a["agent"] == STAB]
        self.assertFalse(any(bitte_id in a["zustand"].split(",") for a in eingang), "kein zweiter Lauf des Stabs für dieselbe Bitte")
        gestartet = self.ok(takt.einmal())["gestartet"]
        self.assertIn(("go_pruefung", STAB, kennung), [(g["art"], g["agent"], g["gegenstand"]) for g in gestartet])
        aufrufe = [a for a in self.claude.aufrufe() if a["umgebung"]["COASE_AGENT"] == STAB and kennung in a["argv"][a["argv"].index("-p") + 1]]
        self.assertEqual(len(aufrufe), 1)
        self.assertEqual(aufrufe[0]["argv"][aufrufe[0]["argv"].index("--model") + 1], "claude-opus-5-6", "fest für die Arbeit, nicht das Modell der Rolle")

    def test_ohne_wirkung_meldet_gruender(self):
        """Vermerkt der Stab nicht, weckt der Takt ihn höchstens MAX_VERSUCHE-mal für denselben Zustand; dann bekommt Gruender die Meldung (steht der Stab selbst)."""
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        for _ in range(takt.MAX_VERSUCHE):
            self.assertIn(("go_pruefung", kennung), [(g["art"], g["gegenstand"]) for g in self.ok(takt.einmal())["gestartet"]])
        vierter = self.ok(takt.einmal())
        self.assertNotIn(("go_pruefung", kennung), [(g["art"], g["gegenstand"]) for g in vierter["gestartet"]])
        self.assertIn({"gegenstand": kennung, "agent": STAB, "grund": "ohne_wirkung"}, vierter["uebersprungen"])
        self.assertTrue(any("go_pruefung an " + kennung in t for t in an_gruender(kennung)))
        self.assertIn(f"go_pruefung:{STAB}:{kennung}", takt.ohne_wirkung(), "./firma status zeigt den Fall")
        self.ok(self.vermerk(kennung))  # danach fällt die Zeile im nächsten Durchgang
        self.ok(takt.einmal())
        self.assertNotIn(f"go_pruefung:{STAB}:{kennung}", takt.ohne_wirkung())

    def test_nach_dem_vermerk_nichts_mehr(self):
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        self.ok(self.vermerk(kennung))
        self.assertEqual(go_arbeit(), [])

    def test_wartender_schritt_vor_dem_go_vorab(self):
        """Ein go-Schritt, der schon vor dem Go vorab wartete, bekommt keine Nachricht; der Takt findet ihn aus dem Zustand."""
        kennung = self.ok(self.go_anlegen())["id"]
        self.assertEqual(go_arbeit(), [])
        self.ok(self.go_vorab())
        self.assertEqual([a["gegenstand"] for a in go_arbeit()], [kennung])
        self.assertNotIn(STAB, [n["an"] for n in self.nachrichten(kennung)])

    def test_keine_arbeit_wo_nur_gruender_entscheidet(self):
        """Dieselbe Bedingung wie das Werkzeug: kein Wecken bei einer Grenze des Go vorab, nach einem Einwand zum selben Paket, an einem eigenen Schritt des Stabs
        und an einem zum Verwerfen vorgemerkten Bezug."""
        self.ok(self.go_vorab())
        grenze = self.ok(self.go_anlegen(zweck="Go nach dem Merge der Seite", paket=self.paket(self.story, "merge", "<h1>Merge</h1>\n")))["id"]
        eigener = self.ok(self.go_anlegen(agent=STAB, zweck="Go vom Stab", paket=self.paket(self.story, "stab")))["id"]
        erster = self.ok(self.go_anlegen(zweck="Go für die Startseite"))["id"]
        self.ok(self.vermerk(erster, ergebnis="einwand", notiz="Beleg fehlt"))
        self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", erster, "Beleg fehlt"))  # S-601 (R-6): vorher verweigert die Plattform den zweiten (duplikat)
        gebunden = self.ok(self.go_anlegen(zweck="Go für die Startseite, neu"))["id"]
        self.assertEqual(self.zeile(gebunden)["paket_sha256"], self.zeile(erster)["paket_sha256"])
        self.assertEqual(go_arbeit(), [], {"grenze": grenze, "eigener": eigener, "gebunden": gebunden})
        # Nachprüfung 0.14.0 (R3-5): eigener Inhalt, sonst wäre „kontakt“ ein Zwilling von „stab“ (gleiche Datei, gleiche Prüfsumme) und der Stab prüfte ihn nicht
        offen = self.ok(self.go_anlegen(zweck="Go für die Kontaktseite", paket=self.paket(self.story, "kontakt", "<h1>Kontakt</h1>\n")))["id"]
        self.assertEqual([a["gegenstand"] for a in go_arbeit()], [offen])
        with kern.transaktion() as db:
            db.execute("INSERT INTO verwerfungen_vorgemerkt (id, eintrag, grund, mensch, run, agent, status, ts) VALUES ('VV-1', ?, 'g', 'gruender', '', '', 'offen', ?)",
                       (self.story, kern.jetzt_iso()))
        arbeit, uebersprungen = takt.faellige_arbeit(kern.modell())
        self.assertEqual([a for a in arbeit if a["art"] == "go_pruefung"], [])
        self.assertIn({"gegenstand": offen, "grund": "verwerfen_vorgemerkt", "vormerkung": "VV-1"}, uebersprungen)

    def test_erinnerung_an_gruender(self):
        self.ok(self.go_vorab())
        wartet = self.ok(self.go_anlegen())["id"]
        eigener = self.ok(self.go_anlegen(agent=STAB, zweck="Go vom Stab", paket=self.paket(self.story, "stab")))["id"]
        erinnern(25)
        self.assertIn("auf die Inhaltsprüfung des Stabs; der Takt weckt ihn dafür", an_gruender(wartet)[-1])
        self.assertNotIn("./firma lauf architekt", an_gruender(wartet)[-1])
        self.assertIn(f"dein Go für genau dieses Paket, `./firma aussen beginnen {eigener}", an_gruender(eigener)[-1])


class Selbstpruefung(GoTest):
    """X6: „nie einen Schritt, den er selbst angelegt hat“. Checked by: `aussen._go_vorab_recht` und `aussen.go_gilt` (go_selbst_angelegt, go_vorab_gilt_nicht)."""

    def test_stab_prueft_keinen_eigenen_schritt(self):
        self.ok(self.go_vorab())
        daten = self.ok(self.go_anlegen(agent=STAB, zweck="Go vom Stab"))
        kennung = daten["id"]
        self.assertEqual((daten["go_vorab"], daten["hinweis"]), ({"planung": self.p, "grund": "go_selbst_angelegt"}, aussen.NACH_DEM_ANLEGEN_GO))
        self.assertEqual(self.nachrichten(kennung), [], "keine Bitte an den Stab")
        for ergebnis in ("ok", "einwand"):
            self.nein(self.vermerk(kennung, ergebnis=ergebnis), "go_selbst_angelegt")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM go_pruefungen").fetchone()[0], 0)
        self.assertIn("go_selbst_angelegt", cli._aussen_text(self.ok(self.mensch(aussen.zeigen_mensch, kennung))))
        self.assertEqual(self.go(kennung)["go"]["von"], "gruender", "dann gibt nur Gruender das Go")
        self.assertEqual(self.gilt(kennung), (True, ""))

    def test_go_gilt_nicht_am_eigenen_schritt(self):
        """Auch wenn ein Vermerk des Stabs an einem eigenen Schritt in der Tabelle stünde (von Hand gesetzt), trägt er kein Go vorab."""
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        self.ok(self.vermerk(kennung))
        self.assertEqual(self.gilt(kennung), (True, ""))
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET von = ? WHERE id = ?", (STAB, kennung))
        self.assertEqual(self.gilt(kennung), (False, "go_vorab_gilt_nicht"))
        self.ablage()
        self.nein(self.mensch(aussen.ablegen_mensch, "gruender", kennung), "go_vorab_gilt_nicht")

    def test_einwand_des_architekten_bindet_weiter(self):
        """Vermerkte Einwände binden weiter, egal von wem: ein Einwand mit `von` Architekt (aus 0.13.0, von Hand gesetzt) hält auch den Stab."""
        self.ok(self.go_vorab())
        erster = self.ok(self.go_anlegen())["id"]
        with kern.transaktion() as db:
            db.execute("INSERT INTO go_pruefungen (id, planung, ergebnis, notiz, von, ts) VALUES ('GP-9', ?, 'einwand', 'Befund', ?, ?)", (self.p, ARCHITEKT, kern.jetzt_iso()))
            db.execute("UPDATE aussenschritte SET go_pruefung = 'GP-9' WHERE id = ?", (erster,))
        self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", erster, "Befund"))  # S-601 (R-6): vorher verweigert die Plattform den zweiten (duplikat)
        daten = self.ok(self.go_anlegen(zweck="Go für die Startseite, neu angelegt"))
        self.assertEqual(self.zeile(daten["id"])["paket_sha256"], self.zeile(erster)["paket_sha256"])
        self.assertEqual(daten["go_vorab"], {"planung": self.p, "grund": "einwand_bindet", "aussenschritt": erster, "pruefung": "GP-9"})
        self.assertEqual(self.nein(self.vermerk(daten["id"]), "einwand_bindet")["daten"]["pruefung"], "GP-9")
        self.assertEqual(go_arbeit(), [])
        self.assertIn(f"Befund aus der Go-Prüfung ({erster}, GP-9)", cli._aussen_text(self.ok(self.mensch(aussen.zeigen_mensch, daten["id"]))))

    def test_nur_der_stab_vermerkt(self):
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        for agent in (ARCHITEKT, "a1-po", "einheit-a-po", "a1-autor-1", "qs-pruefer-1"):
            with self.subTest(agent=agent):
                self.nein(self.vermerk(kennung, agent=agent), "nur_stab")
        with self.als_sitzung(STAB):  # auch in der Session (`./firma stab`), nicht nur im Lauf
            self.ok(aussen.go_pruefung_vermerken(kennung, "ok", "Seiten geprüft"))


class Organisation(GoTest):
    """Kein go-Schritt aus dem Produkt organisation oder für die Einheit O, auch nicht für Gruender (abgeleitet aus Gruenders „4. nein“). Schon das Anlegen verweigert.
    Checked by: `aussen._go_bezug_organisation`, `aussen._go_paket_organisation` in `aussenschritt_anlegen`, `_go_vorab_recht` und `_beginnen`."""

    def setUp(self):
        super().setUp()
        m = modell_mit_o()  # mit Einheit O, Team O1 (produkte: organisation) und organisation als Produkt aus dem Gerüst
        next(t for t in m["teams"] if t["id"] == "A1")["produkte"] = ["web", "organisation"]  # A1 nennt es: Die Quellprüfung allein ließe es zu
        schreibe_json(kern.modell_pfad(), m)
        self.ziel = self.eintrag(self.eintrag(self.story)["parent"])["parent"]
        jetzt = kern.jetzt_iso()
        with kern.transaktion() as db:  # ein Feature der Einheit O am selben Ziel, eine Story von O1 darunter
            for kennung, ebene, parent, einheit, team in (("F-90", "feature", self.ziel, "O", None), ("S-90", "story", "F-90", "O", "O1")):
                db.execute("INSERT INTO eintraege (id, ebene, parent, fuer_wen, was, wozu, konsequenz, qualitaet, einheit, team, status, ersteller, erstellt, geaendert) "
                           "VALUES (?, ?, ?, 'Gruender', 'Organisation', 'Fassung', 'keine', 'hoch', ?, ?, 'bereit', 'einheit-o-po', ?, ?)",
                           (kennung, ebene, parent, einheit, team, jetzt, jetzt))
            db.execute("INSERT INTO feature_teams (feature, team) VALUES ('F-90', 'O1')")

    def ordner(self, *teile):
        pfad = self.home.joinpath(*teile)
        pfad.mkdir(parents=True, exist_ok=True)
        (pfad / "seite.html").write_text("<h1>Seite</h1>\n", encoding="utf-8")
        return "/".join(teile)

    def test_paket_aus_organisation(self):
        # Groß- und Kleinschreibung: `Organisation` weist schon `_go_quelle_pruefen` ab (die Liste nennt es klein), siehe test_regeln_rechte_takt.PaketAmBezug
        for paket in (self.ordner("werkstatt", self.story, "organisation", "seiten"), self.ordner("produkte", "organisation", "seiten")):
            with self.subTest(paket=paket):
                daten = self.nein(self.go_anlegen(paket=paket, zweck=f"Go {paket}"), "go_nicht_aus_organisation")["daten"]
                self.assertEqual(daten["quelle"], "paket")
        self.nichts_abgelegt()
        self.ok(self.go_anlegen(paket=self.ordner("werkstatt", self.story, "web", "seiten")))  # Gegenprobe: ein anderes Produkt desselben Teams

    def test_bezug_der_einheit_o(self):
        """Ziel (mit einem Feature von O darunter), Feature, Story und Team O1, für jeden, der go-Schritte anlegt."""
        for agent, bezug in (("o1-po", "S-90"), ("einheit-o-po", "F-90"), (STAB, "S-90"), (STAB, self.ziel), ("einheit-a-po", self.ziel)):
            with self.subTest(agent=agent, bezug=bezug):
                daten = self.nein(self.go_anlegen(agent=agent, bezug=bezug, zweck=f"Go {agent} {bezug}"), "go_nicht_aus_organisation")["daten"]
                self.assertEqual((daten["quelle"], daten["bezug"]), ("bezug", bezug))
        with kern.transaktion() as db:  # nur das Team: Story von O1, die Spalte einheit sagt A
            db.execute("UPDATE eintraege SET einheit = 'A' WHERE id IN ('S-90', 'F-90')")
        self.nein(self.go_anlegen(agent="o1-po", bezug="S-90", zweck="Go über das Team"), "go_nicht_aus_organisation")
        with kern.transaktion() as db:  # nur die Teams des Features
            db.execute("UPDATE eintraege SET team = 'A1' WHERE id = 'S-90'")
        self.nein(self.go_anlegen(agent=STAB, bezug="F-90", zweck="Go über die Teams des Features"), "go_nicht_aus_organisation")
        self.ok(self.go_anlegen())  # Gegenprobe: Story von A1 am selben Ziel
        self.assertEqual(self.zeile("AS-1")["bezug"], self.story)

    def test_auch_gruender_nicht(self):
        """Auch Gruenders eigenes Go verweigert, und der Stab vermerkt nicht. Aufbau per UPDATE: Anlegen geht ja nicht mehr."""
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET paket = ? WHERE id = ?", (f"werkstatt/{self.story}/organisation/seiten", kennung))
        self.assertEqual(self.nein(self.mensch(aussen.beginnen_mensch, "gruender", kennung), "go_nicht_aus_organisation")["daten"]["quelle"], "paket")
        self.nein(self.vermerk(kennung), "go_nicht_aus_organisation")
        self.assertEqual(go_arbeit(), [])
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET paket = ?, bezug = 'S-90' WHERE id = ?", (f"werkstatt/{self.story}/web/seite", kennung))
        self.assertEqual(self.nein(self.mensch(aussen.beginnen_mensch, "gruender", kennung), "go_nicht_aus_organisation")["daten"]["quelle"], "bezug")
        self.assertEqual((self.zeile(kennung)["status"], self.zeile(kennung)["go_sha256"]), ("anfrage", ""))
        self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", kennung, "kein Go aus organisation"))  # ablehnen geht


class MessungErstMessbar(Block2Hilfe):
    """Abschließen erst, wenn messbar, für jede Messung mit Bezug (auch die eines Agenten), für Gruender und den Architekten. Beginnen und ablehnen gehen.
    Checked by: `aussen._messbar_pruefen` in `aussen._abschliessen` (Vorprüfung und unter der Sperre)."""

    def anlegen(self, bezug, zweck="Ladezeit der Startseite messen"):
        with self.als(STAB):
            return self.ok(aussen.aussenschritt_anlegen("messung", bezug, zweck, "Wert in Sekunden", wirkung="keine"))["id"]

    def mensch(self, funktion, *args, **kwargs):
        with self.als(None):
            return funktion(*args, **kwargs)

    def test_abschliessen_erst_nach_den_stories(self):
        a = test_planung.Messungen.aufbau(self)
        self.planung_freigeben(a["p"])  # legt AS-1 an (Plattform, am Feature f1, S-1 offen)
        agent = self.anlegen(a["f1"])
        spaeter = self.anlegen(a["f1"], zweck="Seitenaufrufe zählen")
        for kennung in ("AS-1", agent):
            with self.subTest(kennung=kennung):
                daten = self.nein(self.mensch(aussen.abschliessen_mensch, "gruender", kennung, notiz="1,4 s"), "noch_nicht_messbar")["daten"]
                self.assertEqual(daten["offen"], [a["s1"]])
                self.assertIn("ablehnen", daten["ersatz"])
        with self.als(ARCHITEKT):
            self.nein(aussen.aussenschritt_abschliessen(agent, notiz="1,4 s"), "noch_nicht_messbar")
            self.ok(aussen.aussenschritt_beginnen(spaeter))  # beginnen geht
        self.ok(self.mensch(aussen.beginnen_mensch, "gruender", "AS-1"))
        zeile = self.ok(self.mensch(aussen.zeigen_mensch, agent))
        self.assertEqual(zeile["messbar"], {"jetzt": False, "offen": [a["s1"]]})  # auch die Messung eines Agenten zeigt es
        self.assertIn("Messbar: noch nicht", cli._aussen_text(zeile))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM aussenschritte WHERE status = 'abgeschlossen'").fetchone()[0], 0)
        weg = self.anlegen(a["f1"], zweck="Doppelte Messung")
        self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", weg, "doppelt"))  # ablehnen geht immer
        self.story_durch(a["s1"])  # der echte Weg: kein Deadlock, die Story wartet nicht auf die Messung am Feature
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", "AS-1", notiz="1,4 s", status="erfuellt"))  # 0.15.0, Baustein c: AS-1 hat ein Kriterium
        with self.als(ARCHITEKT):
            self.ok(aussen.aussenschritt_abschliessen(agent, notiz="1,4 s"))
            self.ok(aussen.aussenschritt_abschliessen(spaeter, notiz="1200"))
        import backlog
        with self.als("einheit-a-po"):
            self.ok(backlog.abnehmen(a["f1"], messungen=self.feature_messungen(a["f1"])))

    def test_an_der_story_gleich_messbar(self):
        """Der Bezug selbst zählt nicht: Eine Messung an einer Story wartet nicht auf deren Ende (sonst wartete die Story auf sich selbst)."""
        a = test_planung.Messungen.aufbau(self)
        self.planung_freigeben(a["p"])
        kennung = self.anlegen(a["s1"])
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", kennung, notiz="1,1 s"))
        self.assertEqual(self.ok(self.mensch(aussen.zeigen_mensch, kennung))["messbar"], {"jetzt": True, "offen": []})

    def test_andere_arten_unberuehrt(self):
        a = test_planung.Messungen.aufbau(self)
        self.planung_freigeben(a["p"])
        with self.als(STAB):
            probe = self.ok(aussen.aussenschritt_anlegen("probe", a["f1"], "Docker-Probe", "Log", wirkung="keine"))["id"]
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", probe, notiz="grün"))
        self.assertNotIn("messbar", self.ok(self.mensch(aussen.zeigen_mensch, probe)))


class Texte(GoTest):
    def test_bitte_im_eingang_ist_nur_ein_hinweis(self):
        """Die Bitte im Eingang trägt keinen Prüfauftrag: Sonst prüfte ein Lauf aus dem Eingang mit dem Modell der Rolle (die Spec: „Eingang mit Sonnet“ darf
        die Go-Prüfung nicht abwerten). Den Auftrag mit Paketordner trägt nur die Arbeit go_pruefung."""
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        with self.als(STAB):
            bitte = [n for n in self.ok(bus.eingang())["nachrichten"] if n["vorgang"] == kennung]
        self.assertEqual(len(bitte), 1)
        text = json.dumps(bitte[0], ensure_ascii=False)
        self.assertIn("Der Takt weckt dich eigens dafür", text)
        self.assertNotIn("laufzeit/aussen/", text)
        self.assertNotIn("mit ergebnis ok", text)
        self.assertIn(f"laufzeit/aussen/{kennung}/paket/", aussen.auftrag_go_pruefung(kennung, self.story, self.p))
