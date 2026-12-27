"""S-653 (Messzeit senken, Teil c): aus `test_messlauf.py` unverändert hierher verschoben, damit keine Testdatei die Dauer der Suite bestimmt:
Anfordern, Zeitgrenze, Messlauf für coaseAI, Lesen und Trennung der Läufe. Basisklasse und Hilfen bleiben in `test_messlauf.py`.

Der Dateiname liegt in test_[k-z]*.py (Suite org-plattform-2), wie `test_messlauf.py`.
"""
import json
from datetime import timedelta
from pathlib import Path
from unittest import mock

from hilfe import FirmaTest, schreibe_json
from test_messlauf import BEFUND, DREI, GRUEN, MessTest, modell_mit_messen

import backlog
import kern
import messlauf
import prueflauf
import zustimmung


class Anfordern(MessTest):
    def test_keine_guard_sperre_und_kein_neuer_satz_im_profil(self):
        """S-1334 (c): Nur die Weigerungen ändern sich. Guard und Profil tragen den Satz nicht, der Guard sperrt kein `sleep`. Das Profil gehört S-1332."""
        texte = {datei: (Path(backlog.__file__).parent / datei).read_text(encoding="utf-8") for datei in ("guard.py", "profile.py")}
        for datei, text in texte.items():
            with self.subTest(datei=datei):
                self.assertNotIn("Beende den Lauf, die Plattform weckt dich", text)
        self.assertNotIn("sleep", texte["guard.py"])

    def test_alle_legt_drei_an_und_nennt_den_commit(self):
        story, _, commit = self.mit_baum()
        daten = self.ok(self.anfordern("a1-autor-1", story))
        self.assertEqual([(a["id"], a["pruefung"], a["commit"]) for a in daten["angefordert"]],
                         [("ML-1", "unittest", commit), ("ML-2", "org-plattform", commit), ("ML-3", "org-bootstrap", commit)])
        self.assertEqual(daten["uebersprungen"], [])
        self.assertIn("weckt er dich an dieser Story nicht", daten["hinweis"])
        self.assertNotIn("Du bekommst eine Nachricht", daten["hinweis"])
        self.assertEqual(self.laeufe(), [("ML-1", "unittest", "angefordert", ""), ("ML-2", "org-plattform", "angefordert", ""), ("ML-3", "org-bootstrap", "angefordert", "")])
        zeile = self.zeile("ML-1")
        self.assertEqual((zeile["story"], zeile["team"], zeile["runde"], zeile["produkt"], zeile["angefordert_von"]), (story, "A1", 1, "organisation", "a1-autor-1"))
        nachweise = [n["daten"] for n in self.kette() if n["art"] == "messlauf.angefordert"]
        self.assertEqual([(n["id"], n["pruefung"], n["commit"], n["angefordert_von"]) for n in nachweise],
                         [("ML-1", "unittest", commit, "a1-autor-1"), ("ML-2", "org-plattform", commit, "a1-autor-1"), ("ML-3", "org-bootstrap", commit, "a1-autor-1")])
        with self.als("a1-autor-1"):
            gelesen = self.ok(backlog.lesen_voll(story))["messlaeufe"]
        self.assertEqual([(z["id"], z["zustand"]) for z in gelesen], [("ML-1", "angefordert"), ("ML-2", "angefordert"), ("ML-3", "angefordert")])
        self.assertNotIn("ausgabe", gelesen[0])

    def test_t_po_bekommt_eine_nachricht(self):
        story, _, _ = self.mit_baum()
        daten = self.ok(self.anfordern("a1-po", story, "unittest"))
        self.assertIn("Du bekommst eine Nachricht", daten["hinweis"])
        self.assertEqual(self.zeile("ML-1")["angefordert_von"], "a1-po")

    def test_rechte_je_rolle(self):
        story, _, _ = self.mit_baum()
        for agent, grund in (("a1-autor-2", "nur_mit_claim"), ("o1-po", "ausserhalb_team"), ("a1-teamcoach", "anfordern_nicht_erlaubt"),
                             ("qs-pruefer-1", "anfordern_nicht_erlaubt"), ("einheit-a-po", "anfordern_nicht_erlaubt"), ("stabs-agent", "anfordern_nicht_erlaubt"),
                             ("unternehmensarchitekt", "anfordern_nicht_erlaubt"), ("einheit-o-po", "anfordern_nicht_erlaubt")):
            with self.subTest(agent=agent):
                self.nein(self.anfordern(agent, story), grund)
        ablauf = kern.zeit_lesen(self.eintrag(story)["claim_ablauf"])
        with mock.patch.object(kern, "jetzt", return_value=ablauf + timedelta(minutes=1)):
            self.nein(self.anfordern("a1-autor-1", story), "nur_mit_claim")
        self.assertEqual(self.zeilen("messlaeufe"), [])

    def test_eintrag_ebene_status_und_stop(self):
        story, _, _ = self.mit_baum()
        self.nein(self.anfordern("a1-autor-1", "S-99"), "eintrag_unbekannt")
        feature = self.eintrag(story)["parent"]
        self.assertEqual(self.nein(self.anfordern("a1-po", feature))["daten"]["ebene"], "feature")
        self.nein(self.anfordern("a1-po", feature), "keine_story")
        kern.stop_pfad().write_text("STOP\n", encoding="utf-8")
        self.nein(self.anfordern("a1-autor-1", story), "stop")
        kern.stop_pfad().unlink()
        for status in ("abgenommen", "verworfen"):
            with kern.transaktion() as db:
                db.execute("UPDATE eintraege SET status = ? WHERE id = ?", (status, story))
            with self.subTest(status=status):
                self.assertEqual(self.nein(self.anfordern("a1-po", story), "status_falsch")["daten"]["status"], status)
        self.assertEqual(self.zeilen("messlaeufe"), [])

    def test_ohne_messpruefungen_und_pruefung_unbekannt(self):
        story, _, _ = self.mit_baum()
        antwort = self.nein(self.anfordern("a1-autor-1", story, "ruff"), "pruefung_unbekannt")
        self.assertEqual(antwort["daten"]["erlaubt"], sorted(DREI))
        m = modell_mit_messen()  # Das Team nennt organisation nicht mehr, der Arbeitsbaum bleibt.
        next(t for t in m["teams"] if t["id"] == "A1")["produkte"] = []
        schreibe_json(kern.modell_pfad(), m)
        self.assertEqual(self.nein(self.anfordern("a1-autor-1", story), "ohne_messpruefungen")["daten"]["produkte"], [])
        m = modell_mit_messen()  # Das Produkt hat keine Liste vor_zustimmung.
        del m["platforms"]["produkt_pruefungen"][0]["vor_zustimmung"]
        schreibe_json(kern.modell_pfad(), m)
        self.nein(self.anfordern("a1-po", story), "ohne_messpruefungen")
        self.assertEqual(self.zeilen("messlaeufe"), [])

    def test_kein_und_ungueltiger_arbeitsbaum(self):
        story, _ = self.story_gezogen("a1-autor-1")
        self.assertEqual(self.nein(self.anfordern("a1-autor-1", story), "kein_arbeitsbaum")["daten"]["produkt"], "organisation")
        story, ordner, _ = self.mit_baum("a1-autor-2", story=self.story_bereit(self.eintrag(story)["parent"]))
        self.git(ordner, "switch", "--quiet", "-c", "anders")
        self.committen(ordner, {"mandates/a1.md": "# anders\n"})
        self.assertEqual(self.nein(self.anfordern("a1-autor-2", story), "arbeitsbaum_ungueltig")["daten"]["grund"], "falscher_zweig")
        self.assertEqual(self.zeilen("messlaeufe"), [])

    def test_offen_schon_gemessen_und_neuer_commit(self):
        story, ordner, commit = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        self.assertEqual(self.nein(self.anfordern("a1-autor-1", story, "unittest"), "messlauf_offen")["daten"]["id"], "ML-1")
        self.assertEqual(len(self.zeilen("messlaeufe")), 1, "keine zweite Zeile")
        self.setzen("ML-1", zustand="rot", grund="exit 1")
        daten = self.nein(self.anfordern("a1-autor-1", story, "unittest"), "schon_gemessen")["daten"]
        self.assertEqual((daten["id"], daten["zustand"], daten["grund"]), ("ML-1", "rot", "exit 1"))
        daten = self.ok(self.anfordern("a1-autor-1", story))  # alle: unittest ist schon gemessen, die beiden anderen nicht
        self.assertEqual([a["pruefung"] for a in daten["angefordert"]], ["org-plattform", "org-bootstrap"])
        self.assertEqual(daten["uebersprungen"], [{"pruefung": "unittest", "produkt": "organisation", "grund": "schon_gemessen", "id": "ML-1"}])
        self.assertEqual(self.nein(self.anfordern("a1-autor-1", story), "nichts_anzufordern")["daten"]["uebersprungen"],
                         [{"pruefung": "unittest", "produkt": "organisation", "grund": "schon_gemessen", "id": "ML-1"},
                          {"pruefung": "org-plattform", "produkt": "organisation", "grund": "messlauf_offen", "id": "ML-2"},
                          {"pruefung": "org-bootstrap", "produkt": "organisation", "grund": "messlauf_offen", "id": "ML-3"}])
        self.setzen("ML-2", zustand="fehler", grund="sandbox_fehlt")  # Infrastruktur: neue Anforderung für denselben Commit erlaubt
        self.assertEqual(self.ok(self.anfordern("a1-autor-1", story, "org-plattform"))["angefordert"][0]["commit"], commit)
        neu = self.committen(ordner, {"mandates/a1.md": "# neuer Stand\n"})
        self.assertEqual(self.ok(self.anfordern("a1-autor-1", story, "unittest"))["angefordert"][0]["commit"], neu)

    def test_alle_mit_einer_offenen(self):
        story, _, _ = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story, "org-plattform"))
        daten = self.ok(self.anfordern("a1-autor-1", story))
        self.assertEqual([a["pruefung"] for a in daten["angefordert"]], ["unittest", "org-bootstrap"])
        self.assertEqual([(u["pruefung"], u["grund"]) for u in daten["uebersprungen"]], [("org-plattform", "messlauf_offen")])
        self.assertEqual(len(self.zeilen("messlaeufe")), 3)

    def test_keine_messgrenzen_aber_entdopplung(self):
        """S-O4.1: 25 Anforderungen mit verschiedenen Commits werden alle angenommen; dieselbe Story, Prüfung und derselbe Commit erzeugt keine zweite Zeile."""
        story, ordner, _ = self.mit_baum()
        vorher = len(self.zeilen("messlaeufe"))
        for i in range(25):
            self.committen(ordner, {"mandates/a1.md": f"# stand {i}\n"})
            daten = self.ok(self.anfordern("a1-autor-1", story, "unittest"))
            self.setzen(daten["id"], zustand="gruen")
        self.assertEqual(len(self.zeilen("messlaeufe")), vorher + 25)
        self.nein(self.anfordern("a1-autor-1", story, "unittest"), "schon_gemessen")
        self.assertEqual(len(self.zeilen("messlaeufe")), vorher + 25, "keine zweite Zeile für denselben Commit")

    def test_gemessen_wird_der_kopf_auch_nach_reset_auf_fremden_commit(self):
        """2.3: Den Inhalt bestimmt der T-UT. Steht sein Arbeitsbaum per `reset --hard` auf dem Commit einer anderen Story, wird dieser Commit gemessen, als Kopf
        von story/<S>. Keine Verweigerung, aber auch kein Beleg dafür, dass die Story ihn gebaut hat."""
        erste, _, fremd = self.mit_baum("a1-autor-1")
        zweite, ordner, _ = self.mit_baum("a1-autor-2", story=self.story_bereit(self.eintrag(erste)["parent"]), inhalt="# zweite\n")
        self.git(ordner, "reset", "--quiet", "--hard", fremd)
        self.assertEqual(self.ok(self.anfordern("a1-autor-2", zweite, "unittest"))["angefordert"][0]["commit"], fremd)
        self.assertEqual(self.zeile("ML-1")["story"], zweite)
        self.setzen("ML-1", zustand="gruen")
        self.nein(self.anfordern("a1-autor-1", erste, "unittest"), "schon_gemessen")  # je Commit und Prüfung ein Ergebnis, gleich von welcher Story


class AnfordernOhneGit(FirmaTest):
    """S-680: aus `Anfordern`, der Rumpf unverändert."""

    def test_werkzeuge_an_backlog(self):
        namen = {f.werkzeug["name"]: f for f in backlog.WERKZEUGE}
        self.assertFalse(namen["messlauf_anfordern"].werkzeug["liest"])
        self.assertTrue(namen["messlaeufe"].werkzeug["liest"])
        for weg in (messlauf.ausfuehren, messlauf.liste_mensch):
            self.assertFalse(hasattr(weg, "werkzeug"))
        import profile
        self.assertIn("messlauf_anfordern", profile.PLATTFORM_WANN["backlog"])
        self.assertIn("für zustimmen zählt nur ein grüner Lauf ohne Auswahl am identischen Commit", profile.PLATTFORM_WANN["backlog"])


class Zeitgrenze(MessTest):
    """Patch 0.16.4 (Richtung Gruender 2026-11-16: „Story 20, Firma 150 (Empfohlen)“): Messzeit firmenweit in 24 Stunden, gleitend über `angefordert`. Es zählt
    `dauer_ms`, dazu ein Lauf in `laeuft` mit dem Zeitlimit seiner Prüfung; wartende Anforderungen, die neue Anforderung und Zustimmungsläufe zählen nicht."""

    def test_gemessene_dauer_aus_dem_takt_wird_gespeichert(self):
        """`ausfuehren` schreibt die gemessene `dauer_ms`; es gibt keine Zeitgrenze mehr, die nächste Anforderung geht durch."""
        story, _, _ = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        with mock.patch.object(prueflauf, "commit_pruefen", return_value={**GRUEN, "dauer_ms": 14400 * 1000}):
            self.assertEqual(self.gestartet(), [("messlauf:ML-1", "DECIDED", None)])
        self.assertEqual(self.zeile("ML-1")["dauer_ms"], 14400 * 1000)
        self.ok(self.anfordern("a1-autor-1", story, "org-plattform"))
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=GRUEN):  # der Takt startet die wartende Anforderung
            self.assertEqual(self.gestartet(), [("messlauf:ML-2", "DECIDED", None)])

    def test_abgebrochen_zaehlt_mit_dauer(self):
        """Blinde Prüfung zu 0.16.4, Befund 3: Ein abgebrochener Lauf zählt mit `begonnen` bis jetzt, höchstens dem Zeitlimit seiner Prüfung, ohne `begonnen`
        mit dem Zeitlimit. `aufgeben` (nie gelaufen) bleibt bei 0."""
        story, _, _ = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story))
        limit_ms = {pid: d["zeitlimit_s"] * 1000 for pid, d in prueflauf.pruefungen(kern.modell()).items() if pid in DREI}
        jetzt = kern.jetzt().replace(microsecond=0)  # `begonnen` steht auf die Sekunde
        self.setzen("ML-1", zustand="laeuft", begonnen=(jetzt - timedelta(seconds=10)).isoformat(timespec="seconds"))
        self.setzen("ML-2", zustand="laeuft", begonnen=(jetzt - timedelta(hours=30)).isoformat(timespec="seconds"))
        self.setzen("ML-3", zustand="laeuft")
        with mock.patch.object(kern, "jetzt", return_value=jetzt):
            self.assertEqual(messlauf.abgebrochene_schliessen(), ["ML-1", "ML-2", "ML-3"])
        self.assertEqual([(self.zeile(k)["grund"], self.zeile(k)["dauer_ms"]) for k in ("ML-1", "ML-2", "ML-3")],
                         [("lauf_abgebrochen", 10000), ("lauf_abgebrochen", limit_ms["org-plattform"]), ("lauf_abgebrochen", limit_ms["org-bootstrap"])])
        self.assertEqual(self.letzter("messlauf.ende")["daten"]["dauer_ms"], limit_ms["org-bootstrap"])

    def test_absturz_im_lauf_zaehlt_mit_dauer(self):
        story, _, _ = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        with mock.patch.object(prueflauf, "commit_pruefen", side_effect=RuntimeError("kaputt")), mock.patch("sys.stderr"):
            self.nein(messlauf.ausfuehren("ML-1"))
        zeile = self.zeile("ML-1")
        self.assertEqual(zeile["grund"], "lauf_abgebrochen")
        self.assertTrue(0 < zeile["dauer_ms"] <= prueflauf.pruefungen(kern.modell())["unittest"]["zeitlimit_s"] * 1000)


class CoaseAI(MessTest):
    """Patch 0.16.3, OPL-53 (Richtung Gruender 2026-11-16: „Ich folge dem Vorschlag“): Im Lauf eines T-UT gibt es kein pytest. Ein Team mit Produkt coaseAI
    misst die Pflichtprüfungen mit pytest über einen Messlauf. Zeile und Prüfungen kommen aus model/platforms.yaml des Repos, damit der Test den Eintrag
    selbst prüft. `zustimmen` liest die Liste nur für organisation: kein Zustimmungslauf für coaseAI."""

    def coaseai(self):
        """A1 nennt coaseAI (Zeile und Prüfungen aus dem Repo-Modell), a1-autor-1 hat einen Commit im Arbeitsbaum. Liefert (Story, Commit, Zeile)."""
        repo, zeile, eintraege = self.coaseai_repo()
        self.assertEqual(zeile["vor_zustimmung"], ["coaseai-pytest", "coaseai-pytest-3.14"])
        for pid in zeile["vor_zustimmung"]:  # Pflicht je Story bleiben sie: nie nur vor der Zustimmung
            self.assertIn(pid, zeile["pruefungen"])
            self.assertFalse(prueflauf.nur_vor_zustimmung(eintraege[pid]), pid)
        self.committen(repo, {"README.md": "coaseAI\n"}, "Start")
        story, fence = self.story_gezogen("a1-autor-1")
        with self.als("a1-autor-1"):
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, "coaseAI"))["ordner"]
        commit = self.committen(ordner, {"src/modul.py": "x = 1\n", "tests/unit/test_modul.py": "def test_x():\n    assert True\n"})
        return story, commit, zeile

    def test_coaseai_fordert_beide_pytest_pruefungen_an(self):
        story, commit, _ = self.coaseai()
        daten = self.ok(self.anfordern("a1-autor-1", story))  # vorher: ohne_messpruefungen
        self.assertEqual([(a["pruefung"], a["produkt"], a["commit"]) for a in daten["angefordert"]],
                         [("coaseai-pytest", "coaseAI", commit), ("coaseai-pytest-3.14", "coaseAI", commit)])
        self.assertEqual(self.nein(self.anfordern("a1-autor-1", story, "coaseai-ruff"), "pruefung_unbekannt")["daten"]["erlaubt"],
                         ["coaseai-pytest", "coaseai-pytest-3.14"])

    def test_zustimmung_liest_nur_organisation(self):
        """Blinde Prüfung zu 0.16.3, Befund 7a: Mit der Zeile coaseAI im Modell nennen `./firma zustimmungen` und `zustimmen` nur die Liste von organisation,
        und ein angeforderter Zustimmungslauf gilt nur für organisation. Verallgemeinert jemand `zustimmung.ORG_PRODUKT`, bricht dieser Test (OFFEN.md m0163-2)."""
        self.coaseai()
        m = kern.modell()
        self.assertEqual(prueflauf.vor_zustimmung(m)["coaseAI"], ["coaseai-pytest", "coaseai-pytest-3.14"])
        self.assertEqual(self.ok(zustimmung.uebersicht_mensch())["vor_zustimmung"], DREI)
        grund, daten = zustimmung._tests_vor_zustimmung("c" * 40, m, {"id": "unternehmensarchitekt"})
        self.assertEqual((grund, daten["ausstehend"]), ("tests_ausstehend", DREI))
        self.assertEqual(sorted({(z["produkt"], z["pruefung"]) for z in self.zeilen("zustimmungslaeufe")}),
                         sorted(("organisation", pid) for pid in DREI))

    def test_t_po_bekommt_ergebnis_ohne_summe(self):
        """Befund 7b und 7c: Der T-PO von A1 fordert eine pytest-Prüfung an und bekommt eine Nachricht. Seit Teil 2 liest `prueflauf.pytest_befund` die Summe
        von pytest (OFFEN.md m0163-1 erledigt); dieser Test deckt den Lauf ohne Summenzeile (etwa `-qq` über `addopts`, OFFEN.md m0163-12), `befund` leer:
        Nachricht und Hinweis sagen „ohne Summe“."""
        story, commit, _ = self.coaseai()
        daten = self.ok(self.anfordern("a1-po", story, "coaseai-pytest-3.14"))
        self.assertIn("Du bekommst eine Nachricht", daten["hinweis"])
        ergebnis = {"ergebnis": "gruen", "grund": "", "ausgabe": ".\n", "dauer_ms": 4, "befund": {}}  # -qq: ohne Summenzeile
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=ergebnis) as pruefen:
            self.assertEqual(self.gestartet(), [("messlauf:ML-1", "DECIDED", None)])
        self.assertEqual(pruefen.call_args.args[:3], ("coaseai-pytest-3.14", "coaseAI", commit))
        zeile = self.zeile("ML-1")
        self.assertEqual((zeile["zustand"], zeile["befund"], zeile["angefordert_von"]), ("gruen", "", "a1-po"))
        text = next(n["inhalt"] for n in self.zeilen("nachrichten") if n["an"] == "a1-po" and n["vorgang"] == story and n["von"] == "takt")
        self.assertIn("ohne Summe", text)
        with kern.lesen() as db:
            self.assertIn("ohne Summe", messlauf.hinweis(db, story))

    def test_regel_des_code_ut_nennt_die_weigerungen_ohne_messlauf(self):
        """Blinde Prüfung zu 0.16.3, Befund 1: Die Regel geht an jeden Code-UT, auch ohne Messlauf (M2 mit webauftritt, Q3 ohne Produkte, Reparatur-Agent
        ohne Team). Sie ist bedingt und nennt genau die Weigerungen, die diese Agenten bekommen."""
        import profile
        regel = next(r for r in profile.PROFILE["umsetzung_code"]["regeln"] if "pytest läuft nicht" in r)
        self.assertIn("Nennt dein Team ein Produkt mit Messprüfungen", regel)
        story, _, _ = self.mit_baum()
        self.nein(self.anfordern("einheit-a-po", story), "anfordern_nicht_erlaubt")  # in keinem Team Umsetzer
        m = modell_mit_messen()  # wie M2 und Q3: das Team nennt kein Produkt mit `vor_zustimmung`
        next(t for t in m["teams"] if t["id"] == "A1")["produkte"] = []
        schreibe_json(kern.modell_pfad(), m)
        self.nein(self.anfordern("a1-autor-1", story), "ohne_messpruefungen")
        for grund in ("anfordern_nicht_erlaubt", "ohne_messpruefungen"):
            self.assertIn(f"`{grund}`", regel)


class Lesen(MessTest):
    def test_liste_und_einzeln(self):
        story, _, _ = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        self.setzen("ML-1", zustand="rot", grund="exit 1", ausgabe="FAILED (failures=1)\n", befund=json.dumps(BEFUND), dauer_ms=9)
        with self.als("a1-teamcoach"):  # lesen darf jeder mit der Plattform backlog
            liste = self.ok(messlauf.messlaeufe())["messlaeufe"]
            einzeln = self.ok(messlauf.messlaeufe(messlauf_id="ML-1"))["messlauf"]
            self.nein(messlauf.messlaeufe(messlauf_id="ML-9"), "messlauf_unbekannt")
            self.nein(messlauf.messlaeufe(messlauf_id="S-1"), "messlauf_unbekannt")
            self.assertEqual(self.ok(messlauf.messlaeufe(story="S-99"))["messlaeufe"], [])
        self.assertEqual([(z["id"], z["zustand"], z["befund"]) for z in liste], [("ML-1", "rot", {k: BEFUND[k] for k in messlauf.ZAHLEN})])
        self.assertNotIn("ausgabe", liste[0])
        self.assertEqual((einzeln["ausgabe"], einzeln["befund"]["namen"]), ("FAILED (failures=1)\n", BEFUND["namen"]))
        with self.als(None):
            self.assertEqual(self.ok(messlauf.liste_mensch(story))["messlaeufe"][0]["id"], "ML-1")
            self.nein(messlauf.liste_mensch("x; y"), "story_ungueltig")
            self.nein(messlauf.liste_mensch("", "ML-7"), "messlauf_unbekannt")


class Trennung(MessTest):
    def test_gruener_voller_messlauf_wird_uebernommen_zustimmungslauf_zaehlt_nicht_als_messlauf(self):
        """S-702 (e): Grüne volle Messläufe auf genau dem Commit einer Version übernimmt `zustimmen`, mit Herkunft je Prüfung; ein grüner Zustimmungslauf zählt
        weiter nicht als Messlauf."""
        story, ordner, _ = self.mit_baum()
        version = self.version({"mandates/a1.md": "# Version\n"}, tests=None)
        self.git(ordner, "reset", "--quiet", "--hard", version)
        self.ok(self.anfordern("a1-autor-1", story))
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=GRUEN):
            for _ in DREI:
                self.gestartet()
        self.assertEqual({(z["commit_hash"], z["zustand"]) for z in self.zeilen("messlaeufe")}, {(version, "gruen")})
        self.ok(self.zustimmen(version))
        self.assertEqual(sorted((z["pruefung"], z["zustand"], z["messlauf"]) for z in self.zeilen("zustimmungslaeufe")),
                         sorted((z["pruefung"], "gruen", z["id"]) for z in self.zeilen("messlaeufe")))
        anderer = self.version({"mandates/a1.md": "# andere Version\n"}, frisch=False)  # mit grünen Zustimmungsläufen
        self.git(ordner, "reset", "--quiet", "--hard", anderer)
        self.assertEqual(self.ok(self.anfordern("a1-autor-1", story, "unittest"))["angefordert"][0]["commit"], anderer, "schon_gemessen greift nicht")
        with self.als("unternehmensarchitekt"):
            self.assertNotIn("messlaeufe", self.ok(zustimmung.zustimmungen()))
