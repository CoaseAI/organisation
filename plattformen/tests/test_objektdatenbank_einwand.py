# Herkunft: test_nachpruefung_0130.py (S-685: nach Version benannte Datei aufgelöst, Klassen und Methoden unverändert übernommen).
# Geprüfte Module: integration (Objektdatenbank), aussen (EinwandBindet), backlog (SchaerfenNurAngehaengt), planung (KorrekturBeimAbschluss).
"""Nachprüfung zu 0.13.0 (R5, Befunde N-1 bis N-4): Nachstellungen der Restbefunde der blinden Nachprüfung, je Befund ein Test, der am Stand 63feb37 rot war.
N-1: gefälschte commit-graph und überschriebenes loses Commit-Objekt (Rest von R1-1). N-2: Ein Einwand des Architekten bindet die Prüfsumme. N-3: Schärfen
heißt Anhängen, ohne Verneinung, Bedingung oder Toleranz. N-4: Die Abschlussnachricht nennt Korrektur-Features im Entwurf. Echte temporäre git-Repos wie in
`test_einarbeiten`."""
import hashlib
import os
import struct
import subprocess
import zlib
from unittest import mock

from test_einarbeiten import EinarbeitenTest
from test_go import STAB, GoTest
from test_kriterien import KriteriumTest
from test_planung import TEXT, Block2Hilfe
from test_prueflauf import GIT_ENV, GIT_ICH, PRODUKT

import test_planung  # nur der Aufbau von Korrektur; als Name hier liefen ihre Tests doppelt

import aussen
import backlog
import bus
import cli
import integration
import kern
import planung
import takt


class Objektdatenbank(EinarbeitenTest):
    """N-1 (High): Ein Skript mit Schreibrecht auf `produkte/<p>/.git` (e049-19) gibt einem inneren Commit von main (M0, nicht die Spitze) den alten Stand der
    Story als Elter, (a) über eine gefälschte `objects/info/commit-graph` oder (b) über ein überschriebenes loses Objekt gleichen Namens. Dann ist
    merge-base(alt, main) = alt, merge-tree liefert den Baum von main, und der Takt baute einen Merge ohne den Inhalt der Story, der durch alle Tore ging.
    Schicht 1: `core.commitGraph=false` in jedem Aufruf (`sicherung.git_umgebung`) hält (a). Schicht 2: `git fsck` vor dem Einarbeiten und vor dem Vorspulen
    (`integration.objekte_pruefen`) hält (b), fail-closed mit `objekte_unecht`, Meldung an Stab und Gruender."""

    def aufbau(self):
        """Story mit `a.txt` (alt), danach zwei Commits auf main: M0 (`vor.txt`) und M1 (`weiter.txt`, die Spitze)."""
        story = self.story_bereit()
        ordner = self.berichten(story, {"a.txt": "Story-Arbeit\n"})
        alt = self.kopf(ordner)
        m0 = self.main_weiter({"vor.txt": "vor\n"})
        m1 = self.main_weiter({"weiter.txt": "weiter\n"})
        return story, ordner, alt, m0, m1

    def roh(self, *teile, ordner=None):
        """git ohne die Umgebung der Plattform (so rechnet Gruenders eigenes git und jedes Werkzeug ohne den Schalter)."""
        return self.git(ordner or self.repo, *teile)

    def echt(self, *teile):
        """git ohne commit-graph, so sähe GitHub den Stand nach dem Push."""
        return self.git(self.repo, "-c", "core.commitGraph=false", *teile).split()

    def graph_faelschen(self, kind, elter):
        """(a) `commit-graph write --reachable`, dann im Chunk CDAT den ersten Elter von `kind` auf `elter` setzen und die Prüfsumme der Datei neu rechnen."""
        self.roh("commit-graph", "write", "--reachable")
        datei = self.repo / ".git" / "objects" / "info" / "commit-graph"
        daten = bytearray(datei.read_bytes())
        laenge = 20  # SHA-1
        chunks = {bytes(daten[8 + 12 * i:12 + 12 * i]): struct.unpack(">Q", daten[12 + 12 * i:20 + 12 * i])[0] for i in range(daten[6] + 1)}
        anzahl = struct.unpack(">I", daten[chunks[b"OIDF"] + 255 * 4:chunks[b"OIDF"] + 256 * 4])[0]
        namen = [bytes(daten[chunks[b"OIDL"] + laenge * i:chunks[b"OIDL"] + laenge * (i + 1)]).hex() for i in range(anzahl)]
        struct.pack_into(">I", daten, chunks[b"CDAT"] + namen.index(kind) * (laenge + 16) + laenge, namen.index(elter))
        daten[-laenge:] = hashlib.sha1(bytes(daten[:-laenge])).digest()
        os.chmod(datei, 0o644)
        datei.write_bytes(bytes(daten))

    def lose_faelschen(self, kind, elter):
        """(b) Das lose Objekt von `kind` wird ein Commit mit demselben Baum und `elter` als einzigem Elter; git prüft den Hash innerer Commits beim Lesen nicht.
        Liefert (Pfad, alte Bytes) zum Zurücklegen."""
        baum = self.roh("rev-parse", f"{kind}^{{tree}}")
        inhalt = f"tree {baum}\nparent {elter}\nauthor P <p@example.invalid> 1 +0000\ncommitter P <p@example.invalid> 1 +0000\n\nM0\n".encode()
        pfad = self.repo / ".git" / "objects" / kind[:2] / kind[2:]
        vorher = pfad.read_bytes()
        os.chmod(pfad, 0o644)
        pfad.write_bytes(zlib.compress(b"commit %d\0" % len(inhalt) + inhalt))
        return pfad, vorher

    def gemeldet(self):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT an, inhalt FROM nachrichten WHERE vorgang = ? ORDER BY rowid", (f"gitobjekte:{PRODUKT}",)))

    def test_n1a_gefaelschte_commit_graph_der_takt_rechnet_auf_dem_echten_graphen(self):
        """Nachstellung N1 aus R5. Vorher: eingearbeitet, `a.txt` gelöscht, abgenommen, main ohne `a.txt`. Jetzt liest kein git der Plattform die commit-graph."""
        story, ordner, alt, m0, m1 = self.aufbau()
        self.graph_faelschen(m0, alt)
        self.assertEqual(self.roh("merge-base", alt, m1), alt, "ohne den Schalter rechnet git auf dem gefälschten Graphen")
        daten = self.ok(self.schritt(story))
        self.assertEqual(daten["status"], "eingearbeitet")
        self.assertTrue((ordner / "a.txt").exists(), "die Story-Datei bleibt")
        self.assertEqual(self.echt("log", "-1", "--format=%P", f"refs/heads/story/{story}"), [alt, m1])
        self.bis_aussen(story)
        with self.als("a1-po"):
            self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))
        self.assertLessEqual({"a.txt", "vor.txt", "weiter.txt"}, set(self.echt("ls-tree", "--name-only", "main")))

    def test_n1b_ueberschriebenes_loses_objekt_der_takt_arbeitet_nicht_ein(self):
        """Nachstellung N1b aus R5. Vorher: eingearbeitet, `a.txt` gelöscht. Jetzt verweigert `git fsck` (Hash stimmt nicht): Die Story geht ohne Merge an den
        T-UT zurück, mit dem Hinweis, nicht selbst einzuarbeiten; Stab und Gruender hören es einmal, ohne Pfad. Nach dem Zurücklegen fällt die Marke."""
        story, ordner, alt, m0, m1 = self.aufbau()
        pfad, vorher = self.lose_faelschen(m0, alt)
        self.assertEqual(self.roh("merge-base", alt, m1), alt, "der gefälschte Graph wirkt auch ohne commit-graph")

        def an_gruender_und_zeitmarke():  # S-672 k1 (c): genau eine Nachricht mehr an Gruender, keine Marke eines Zeitlimits von fsck
            with kern.lesen() as db:
                return (db.execute("SELECT COUNT(*) FROM nachrichten WHERE an = 'gruender'").fetchone()[0],
                        db.execute("SELECT 1 FROM takt_versuche WHERE schluessel = ?", (f"fsckzeit:{PRODUKT}",)).fetchone())

        gruender, _ = an_gruender_und_zeitmarke()
        daten = self.ok(self.schritt(story))
        self.assertEqual(an_gruender_und_zeitmarke(), (gruender + 1, None))
        self.assertEqual((daten["status"], daten.get("grund"), daten.get("produkte")), ("zurueck", "objekte_unecht", {PRODUKT: "objekte_unecht"}))
        self.assertEqual((self.kopf(ordner), (ordner / "a.txt").exists(), self.zeilen(story)), (alt, True, []))
        grund = self.letzter("prueflauf.zurueckgeben")["daten"]["grund"]
        self.assertIn("Gruender", grund)
        self.assertNotIn(" merge ", grund, "kein Rat, den Hauptzweig selbst einzuarbeiten: das git des T-UT läse dieselben Objekte")
        self.assertNotIn("einarbeiten_anfordern", grund, "0.15.0, Baustein b: auch nicht über das Werkzeug")
        gemeldet = self.gemeldet()
        self.assertEqual(sorted(n["an"] for n in gemeldet), ["gruender", "stabs-agent"])
        nachweis = self.letzter("integration.objekte_unecht")
        self.assertEqual((nachweis["daten"]["produkt"], nachweis["daten"]["ursache"], nachweis["ergebnis"]), (PRODUKT, "fsck", "REFUSED"))
        self.assertNotIn(str(self.home), str(gemeldet) + str(nachweis))
        self.assertIn("fsck", gemeldet[0]["inhalt"])
        takt._marken_raeumen([])
        with kern.lesen() as db:
            self.assertTrue(db.execute("SELECT 1 FROM takt_versuche WHERE schluessel = ?", (f"gitobjekte:{PRODUKT}",)).fetchone(), "bleibt, solange fsck scheitert")
        pfad.write_bytes(vorher)
        takt._marken_raeumen([])
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM takt_versuche WHERE schluessel = ?", (f"gitobjekte:{PRODUKT}",)).fetchone())

    def test_n1_abnahme_spult_nicht_vor_bei_unechten_objekten(self):
        """Wie R1-7 mit einem losen Objekt: Die Story hat zwei Commits (S0, alt), nach der Außenprüfung kommt M auf main, und S0 bekommt M als Elter. Vorher
        sah das Vorspulen main in alt und spulte vor: main ohne `weiter.txt`. Jetzt verweigert die Abnahme `objekte_unecht`, main bleibt, Stab und Gruender hören es."""
        story = self.story_bereit()
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["ordner"]
        for name in ("s0.txt", "a.txt"):
            (ordner / name).write_text("Story-Arbeit\n", encoding="utf-8")
            self.git(ordner, "add", "-A")
            self.git(ordner, *GIT_ICH, "commit", "--quiet", "-m", name)
        s0, alt = self.kopf(ordner, "HEAD~1"), self.kopf(ordner)
        with self.als("a1-autor-1"):
            self.ok(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]))
        self.bis_aussen(story)
        main = self.main_weiter({"weiter.txt": "weiter\n"})
        self.lose_faelschen(s0, main)
        fertig = subprocess.run(["git", "-C", str(self.repo), "merge-base", "--is-ancestor", main, alt], env=GIT_ENV, capture_output=True)
        self.assertEqual(fertig.returncode, 0, "ohne Prüfung schiene main in alt zu stecken")
        with self.als("a1-po"):
            antwort = self.nein(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)), "objekte_unecht")
        self.assertEqual((antwort["daten"]["produkt"], antwort["daten"]["ursache"]), (PRODUKT, "fsck"))
        self.assertNotIn(str(self.home), str(antwort))
        self.assertEqual((self.kopf(self.repo), self.eintrag(story)["status"]), (main, "geprueft_aussen"))
        self.assertEqual(sorted(n["an"] for n in self.gemeldet()), ["gruender", "stabs-agent"])
        with self.als("a1-po"):
            self.nein(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)), "objekte_unecht")
        self.assertEqual(len(self.gemeldet()), 2, "einmal je Produkt, bis fsck wieder sauber ist")

    def test_n1_zeitlimit_heisst_weigerung(self):
        """fail-closed: Endet fsck nicht in FSCK_ZEIT_S, gilt die Objektdatenbank als nicht geprüft (`zeitlimit`); ein Fehler beim Start ebenso (`git`)."""
        self.aufbau()
        echt = integration.prueflauf._git

        def langsam(ordner, *teile, **rest):
            if "fsck" in teile:
                self.assertEqual(rest.get("zeit"), integration.FSCK_ZEIT_S)
                raise subprocess.TimeoutExpired(["git", "fsck"], integration.FSCK_ZEIT_S)
            return echt(ordner, *teile, **rest)
        with mock.patch.object(integration.prueflauf, "_git", side_effect=langsam):
            self.assertEqual(integration.objekte_pruefen(PRODUKT), "zeitlimit")
        with mock.patch.object(integration.prueflauf, "_git", side_effect=OSError("kein git")):
            self.assertEqual(integration.objekte_pruefen(PRODUKT), "git")
        self.assertEqual(integration.objekte_pruefen(PRODUKT), "")

    def test_n1_fsck_im_arbeitsbaum_sieht_die_gemeinsame_objektdatenbank(self):
        """Ein Arbeitsbaum teilt `objects/` mit dem Produkt: fsck im Arbeitsbaum findet das überschriebene Objekt auch (git 2.53). Die Plattform prüft ohnehin
        in `produkte/<p>`."""
        story, ordner, alt, m0, m1 = self.aufbau()
        self.lose_faelschen(m0, alt)
        for wo in (self.repo, ordner):
            fertig = subprocess.run(["git", "-C", str(wo), "-c", "core.commitGraph=false", "fsck", "--no-dangling", "--no-progress"], env=GIT_ENV,
                                    capture_output=True)
            self.assertNotEqual(fertig.returncode, 0, wo.name)


class EinwandBindet(GoTest):
    """N-2 (High, Grenzfall): Nach dem Einwand des Architekten an AS-1 legte der T-PO AS-2 mit demselben Paket an, und der Architekt konnte dort ok vermerken:
    „Bei einem Befund fragt er dich“ galt nur je Schritt. Jetzt bindet ein Einwand die Prüfsumme: Ein Paket mit dieser Summe bekommt nur noch Gruenders Go
    (`einwand_bindet`), in jeder Planung. 0.14.0 (Rollenschnitt): Prüfer ist der Stab (`vermerk` vermerkt als Stab); ein Einwand des Architekten bindet weiter
    (test_rollenschnitt_go_pruefung)."""

    def test_n2_neuer_schritt_mit_demselben_paket_bekommt_kein_go_des_architekten(self):
        self.ok(self.go_vorab())
        erster = self.ok(self.go_anlegen())["id"]
        self.ok(self.vermerk(erster, ergebnis="einwand", notiz="Seite nennt den Gründer"))
        # S-601 (R-6): Solange der erste Schritt offen ist, gibt es keinen zweiten mit derselben Summe. Der Weg zum zweiten geht über Gruenders Ablehnung.
        self.assertEqual(self.nein(self.go_anlegen(zweck="Go für die Startseite, neu angelegt"), "duplikat")["daten"]["aussenschritt"], erster)
        self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", erster, "Befund trifft zu"))
        daten = self.ok(self.go_anlegen(zweck="Go für die Startseite, neu angelegt"))
        zweiter = daten["id"]
        self.assertEqual(self.zeile(zweiter)["paket_sha256"], self.zeile(erster)["paket_sha256"])
        antwort = self.nein(self.vermerk(zweiter), "einwand_bindet")
        self.assertEqual((antwort["daten"]["aussenschritt"], antwort["daten"]["pruefung"]), (erster, "GP-1"))
        zeile = self.zeile(zweiter)
        self.assertEqual((zeile["status"], zeile["go_sha256"], zeile["go_pruefung"]), ("anfrage", "", ""))
        self.assertEqual(self.gilt(zweiter), (False, "go_fehlt"))
        self.assertEqual((daten["go_vorab"], daten["hinweis"]), ({"planung": self.p, "grund": "einwand_bindet", "aussenschritt": erster, "pruefung": "GP-1"},
                                                                 aussen.NACH_DEM_ANLEGEN_GO), "beim Anlegen: keine Bitte an den Stab")
        self.assertNotIn(STAB, [n["an"] for n in self.nachrichten(zweiter)])  # 0.14.0: die Bitte ginge an den Stab, vorher an ARCHITEKT
        self.ok(self.vermerk(zweiter, ergebnis="einwand", notiz="weiter derselbe Befund"))  # ein weiterer Befund geht, er gibt nichts frei
        text = cli._aussen_text(self.ok(self.mensch(aussen.zeigen_mensch, zweiter)))
        self.assertIn(f"Befund aus der Go-Prüfung ({erster}, GP-1): das Go gibst nur du", text)  # 0.14.0: neutral, gleich wer den Befund vermerkt hat
        self.assertNotIn("wartet auf die Inhaltsprüfung des Stabs", text)
        self.assertEqual(self.go(zweiter)["go"]["von"], "gruender", "Gruender gibt das Go selbst")
        self.assertEqual(self.gilt(zweiter), (True, ""))

    def hinweis_bleibt_offen(self, erster, zweiter):
        """S-1742: Endet der beanstandete Schritt, schließt die Plattform seine Meldung. Der Hinweis auf das weiter gültige Go bleibt offen, auch wenn der Schritt
        mit diesem Go endet. Gerechnet an einer Zeile von Hand, danach steht wieder der Stand davor."""
        vorher = {k: self.zeile(k) for k in (erster, zweiter)}
        with kern.transaktion() as db:
            for kennung, status in ((zweiter, "abgelehnt"), (erster, "abgeschlossen")):
                db.execute("UPDATE aussenschritte SET status = ?, entschieden = '2099-01-01T00:00:00+00:00' WHERE id = ?", (status, kennung))
        self.assertTrue(bus.erledigte_meldungen_schliessen())
        with kern.lesen() as db:
            offen = [z["inhalt"] for z in db.execute("SELECT inhalt FROM nachrichten WHERE an = 'gruender' AND status = 'offen'")]
        self.assertEqual(self.gilt(erster), (True, ""))
        self.assertEqual(len([t for t in offen if f"./firma aussen widerrufen {erster}" in t and zweiter in t]), 1, offen)
        with kern.transaktion() as db:
            for kennung, zeile in vorher.items():
                db.execute("UPDATE aussenschritte SET status = ?, entschieden = ? WHERE id = ?", (zeile["status"], zeile["entschieden"], kennung))

    def test_n2_spaeterer_einwand_nennt_ein_frueheres_go_zum_selben_paket(self):
        """Geändert mit S-601 (R-6: „Ein Duplikat über paket_sha256, auch gegen abgeschlossene gültige Gos, wird verweigert; ein neues Go nach Widerruf bleibt
        erlaubt“): AS-2 mit derselben Summe verweigert die Plattform, solange das Go an AS-1 gilt. Es gibt ihn nur im Bestand von vor R-6; den baut der Test von
        Hand, alles danach ist wie vorher. Erst ok an AS-1, dann ein Einwand an AS-2 mit derselben Summe. Das Go an AS-1 bleibt gültig (es war gegeben, bevor der
        Befund kam); die Nachricht an Gruender zum Einwand nennt es und den Widerruf. Danach bekommt das Paket kein neues ok mehr; ein anderes Paket schon."""
        self.ok(self.go_vorab())
        erster = self.ok(self.go_anlegen())["id"]
        self.ok(self.vermerk(erster))
        self.assertEqual(self.nein(self.go_anlegen(zweck="Go für die Startseite, zweite Sicht"), "duplikat")["daten"]["aussenschritt"], erster)
        zweiter = self.ok(self.go_anlegen(zweck="Go für die Startseite, zweite Sicht", paket=self.paket(self.story, "zweite", "<h1>Zweite Sicht</h1>\n")))["id"]
        with kern.transaktion() as db:  # Bestand von vor R-6: dieselbe Summe an zwei Schritten
            db.execute("UPDATE aussenschritte SET paket_sha256 = ? WHERE id = ?", (self.zeile(erster)["paket_sha256"], zweiter))
        self.ok(self.vermerk(zweiter, ergebnis="einwand", notiz="Beleg fehlt"))
        self.assertEqual(self.gilt(erster), (True, ""))
        with kern.lesen() as db:
            an_gruender = db.execute("SELECT inhalt FROM nachrichten WHERE vorgang = ? AND an = 'gruender' ORDER BY rowid DESC LIMIT 1", (zweiter,)).fetchone()["inhalt"]
        self.assertIn(f"Zum selben Paket gilt schon ein Go aus dem Go vorab an {erster}", an_gruender)
        self.assertIn(f"./firma aussen widerrufen {erster}", an_gruender)
        self.hinweis_bleibt_offen(erster, zweiter)
        for anderer, beenden in ((erster, aussen.widerrufen_mensch), (zweiter, aussen.ablehnen_mensch)):  # erst danach ist ein dritter erlaubt
            self.assertEqual(self.nein(self.go_anlegen(zweck="Go für die Startseite, dritte Sicht"), "duplikat")["daten"]["aussenschritt"], anderer)
            self.ok(self.mensch(beenden, "gruender", anderer, "Befund trifft zu"))
        dritter = self.ok(self.go_anlegen(zweck="Go für die Startseite, dritte Sicht"))["id"]
        self.nein(self.vermerk(dritter), "einwand_bindet")
        anderes = self.ok(self.go_anlegen(zweck="Go für die Kontaktseite", agent="einheit-a-po", paket=self.paket(self.story, "kontakt")))["id"]
        self.ok(self.vermerk(anderes))
        self.assertEqual(self.gilt(anderes), (True, ""))


class SchaerfenNurAngehaengt(KriteriumTest):
    """N-3 (Medium, Rest von R4-6): Text vor dem alten Kriterium war erlaubt, und Verneinung, Bedingung und Toleranz fehlten auf der Liste. Jetzt ist schaerfen
    nur ein Zusatz hinter dem alten Wortlaut, der mit Leerraum oder Satzzeichen und Leerraum beginnt, ohne Ziffer gleich danach, und keines der Wörter in
    `backlog.AUFWEICHEN` enthält. Im Zweifel ersetzen (Gruender)."""

    ALT = {"messbar": "Test grün", "pruefart": "urteil", "pruefung": "", "misst": "", "ort": ""}

    def art(self, messbar, alt=None):
        alt = alt or self.ALT
        return backlog._antrag_art(alt, {**alt, "messbar": messbar})

    def test_n3_faelle_aus_r5_sind_ersetzen(self):
        story = self.story_bereit()  # s1: „Test grün“
        for messbar in ("Nicht erforderlich: Test grün", "Test grün, sofern die CI läuft", "Test grün; zwei rote Tests nach Absprache",
                        "Test grün, höchstens zwei rot", "Test grün, falls vorhanden", "Test grün, abgesehen von test_slow", "Test grün, sonst reicht ein Review"):
            with self.subTest(messbar=messbar):
                daten = self.ok(self.antrag(story, messbar=messbar))
                try:
                    self.assertEqual((daten["art"], daten["gruende"]), ("ersetzen", ["zusatz_weicht_auf"]))
                finally:
                    self.zurueckziehen(daten["id"])

    def test_n3_verneinung_bedingung_toleranz_und_fortsetzung(self):
        for zusatz in (", nicht nachts", ", kein Muss", ", keine Pflicht", ", wenn die CI läuft", ", soweit möglich", ", maximal zwei rot", ", optional",
                       ", möglichst", ", empfohlen", ", ggf. später", ", gegebenenfalls nachts", " – falls vorhanden", ", wo vorhanden", ", nur unit",
                       ", mindestens 90 Prozent", ", bis auf test_slow", ", darf nachts rot sein", ", etwa", ", ca. immer", ", toleriert zwei rot",
                       ", not required", " if online", ", unless offline", ", except Windows", ", at most two red", ", otherwise skipped", ", no blocker",
                       " where available", "lich", " 2 von 3", ",2", "!",
                       ", ausgenommen Windows", ", exklusive Lasttests", ", ein Lauf genügt", ", Rot zulässig", ", Rot erlaubt", ", Lasttests ausgeklammert",
                       ", Warnungen ignoriert", ", zwei rot akzeptabel", ", Windows excluded", " (gilt für Unit-Tests)", ". Rot ist auch okay",
                       ", Lasttests übersprungen", ", flaky allowed", ", one run is enough", ", skip slow"):
            with self.subTest(zusatz=zusatz):
                self.assertEqual(self.art("Test grün" + zusatz), ("ersetzen", ["zusatz_weicht_auf"]))
        zahl = {**self.ALT, "messbar": "Ladezeit unter 200"}
        for messbar in ("Ladezeit unter 2000 ms", "Ladezeit unter 200,5 ms", "Ladezeit unter 200 000 ms", "Ladezeit unter 200.5", "Ladezeit unter 200\xa0000",
                        "Vorher: Ladezeit unter 200", "Ladezeit unter 200​0"):
            with self.subTest(messbar=messbar):
                self.assertEqual(self.art(messbar, zahl), ("ersetzen", ["zusatz_weicht_auf"]))
        for zusatz in (", auch unter Last", " und Ladezeit unter 2 s", "; Ladezeit unter 2 s", ", Moderation geprüft", ", geordert",
                       ". Dazu Abdeckung über 80 Prozent", ", alle", ", gemessen vom T-PO"):
            with self.subTest(gegenprobe=zusatz):
                self.assertEqual(self.art("Test grün" + zusatz), ("schaerfen", []))


class KorrekturBeimAbschluss(Block2Hilfe):
    """N-4 (Low): Nimmt der E-PO das letzte Feature ab, bevor er ein Korrektur-Feature bereit setzt, schließt die Planung, und niemand nannte es. Jetzt nennt
    die Abschlussnachricht an Gruender und den Stab jedes Korrektur-Feature im Entwurf mit seinem Außenschritt: nachplanen oder verwerfen."""

    def go_befund(self, story):
        ordner = self.home / "werkstatt" / story / "web" / "go"
        ordner.mkdir(parents=True, exist_ok=True)
        (ordner / "seite.html").write_text("<h1>Seite</h1>\n", encoding="utf-8")
        with self.als("einheit-a-po"):
            kennung = self.ok(aussen.aussenschritt_anlegen("go", story, "Go für die Startseite", "Ja oder Nein", f"werkstatt/{story}/web/go", wirkung="veroeffentlichung"))["id"]
        with self.als(None):
            self.ok(aussen.abschliessen_mensch("gruender", kennung, notiz="Befund: Text fehlt"))
        return kennung

    def test_n4_abschluss_nennt_das_korrektur_feature(self):
        a = test_planung.Korrektur.aufbau(self)
        self.story_durch(a["s1"])
        with self.als("einheit-a-po"):
            self.ok(backlog.abnehmen(a["f1"], messungen=self.feature_messungen(a["f1"])))
        schritt = self.go_befund(a["s2"])
        with self.als("einheit-a-po"):
            kf = self.ok(backlog.eintrag_anlegen("feature", parent=a["ziel"], teams=["A1"], korrektur_zu=schritt, **TEXT))["id"]
        self.story_durch(a["s2"])
        with self.als("einheit-a-po"):
            self.ok(backlog.abnehmen(a["f2"], messungen=self.feature_messungen(a["f2"])))
        with kern.lesen() as db:
            self.assertEqual((planung._planung(db, a["p"])["status"], self.eintrag(kf)["status"]), ("abgeschlossen", "entwurf"))
        nachrichten = [n for n in self.nachrichten(a["ziel"]) if "ist abgeschlossen" in n["inhalt"]]
        self.assertEqual(sorted(n["an"] for n in nachrichten), ["gruender", "stabs-agent"])
        for n in nachrichten:
            self.assertIn(f"{kf} (zu {schritt})", n["inhalt"])
            self.assertIn(f"./firma verwerfen {kf}", n["inhalt"])
        self.assertEqual(self.letzter("planung.abgeschlossen")["daten"]["korrektur_entwurf"], [kf])
