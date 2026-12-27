# Herkunft: test_korrektur_0150_tore.py (S-685: nach Version benannte Datei aufgelöst, Klassen und Methoden unverändert übernommen).
# Einzige Änderung im Code: Die Hilfsklasse `Hilfe` kommt aus test_messakteur_abnahme (vorher test_korrektur_0150_abnahme), der Modulname in den Basisklassen folgt.
# Geprüfte Module: backlog und aussen (MessungNachgeholt, ToreAussen), kern (TORE, tor_modell_pruefen), fachreview (ToreFachreview), aussen (ToreGo),
# launcher (LauncherSchreibtErsatz), takt und profile (TexteN2).
"""Korrektur 0.15.0 nach der blinden Prüfung (Tore und Messungen).

Restlücke „misst außen“ ohne Außenschritt: Kommt ein Kriterium, das Gruender oder der Architekt misst, nach Beginn der Etappe dazu (neue Fassung, Nachplanung),
legt die Abnahme der Story (`backlog._abnehmen`) den Außenschritt der Art messung am Feature nach; die Abnahme des Features legt ihn für eigene Kriterien
(und Stories aus dem Bestand) an und verweigert `aussenschritt_offen`.
betrieb-ad-1: Die letzten Tore (`kern.TORE`, Regel fest in `platforms.arbeit`) prüfen das Modell des aufrufenden Laufs (`kern.tor_modell_pruefen`,
`laufzeit/laeufe/<run>/prozess.json`): in einem Lauf unter dem Modell der Art `tor_in_falscher_art`, fail-closed `tor_ohne_modell`.
N2: Auftrag und Profil des T-PO nennen die Abnahme mit Entscheidung bei soll und kann.
"""
import json
import os
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

import test_fachreview
import test_prueflauf
import test_go
import test_launcher
import test_mcp
import test_messakteur_abnahme

import aussen
import backlog
import fachreview
import kern
import profile
import takt

OPUS, SONNET, HAIKU, FABLE = "claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5", "claude-fable-5-1"


class LaufHilfe:
    """Ein Lauf des Launchers für `COASE_RUN` (run-test aus `FirmaTest`): prozess.json mit Agent, Modell, Art und Grund, wie `launcher.lauf` sie schreibt."""

    def prozess(self, daten):
        ordner = kern.laufzeit() / "laeufe" / os.environ["COASE_RUN"]
        ordner.mkdir(parents=True, exist_ok=True)
        if isinstance(daten, str):
            (ordner / "prozess.json").write_text(daten, encoding="utf-8")
        else:
            kern.json_schreiben(ordner / "prozess.json", daten)
        return ordner / "prozess.json"

    @contextmanager
    def im_lauf(self, agent, modell, art, grund="art_fest", **rest):
        datei = self.prozess({"run": os.environ["COASE_RUN"], "agent": agent, "modell": modell, "art": art, "modell_grund": grund, **rest})
        try:
            with self.als(agent):
                yield
        finally:
            datei.unlink(missing_ok=True)


class Bequem:
    """Wie in test_aussen: Mensch im eigenen Terminal, Zeile eines Eintrags."""

    def mensch(self, funktion, *args, **kwargs):
        with self.als(None):
            return funktion(*args, **kwargs)

    def eintrag(self, kennung):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (kennung,)).fetchone())


# --- Restlücke: misst außen ohne Außenschritt -------------------------------------------------------------------------------------------------------------

class MessungNachgeholt(Bequem, test_messakteur_abnahme.Hilfe):
    def fassung(self, eintrag, schluessel, version, **felder):
        """Neue Fassung (oder neues Kriterium) nach Beginn der Etappe, an `kriterium_aendern_beantragen` vorbei wie eine Nachplanung."""
        with kern.transaktion() as db:
            vorlage = dict(db.execute("SELECT * FROM kriterien ORDER BY rowid LIMIT 1").fetchone())
            vorlage.update(eintrag=eintrag, schluessel=schluessel, version=version, **felder)
            db.execute(f"INSERT INTO kriterien ({','.join(vorlage)}) VALUES ({','.join('?' * len(vorlage))})", tuple(vorlage.values()))

    def faellig(self, kennung):
        with kern.lesen() as db:
            return db.execute("SELECT faellig FROM aussenschritte WHERE id = ?", (kennung,)).fetchone()["faellig"]

    def test_fassung_2_misst_architekt_nach_etappenbeginn(self):
        story = self.gesperrt([("s1", "Text verständlich", "urteil", {})])
        feature = self.ok(backlog.lesen(story))["parent"]
        self.assertEqual(self.schritte(), [], "bei Beginn der Etappe misst niemand außen")
        self.fassung(story, "s1", 2, messbar="Text verständlich", misst="Architekt")
        self.bis_aussen(story)
        self.assertEqual(self.lage(story)["aussen"], ["s1"])
        self.ok(self.abnehmen(story))
        schritte = self.schritte()
        self.assertEqual([(s["art"], s["bezug"], s["kriterium"], s["status"]) for s in schritte], [("messung", feature, f"{story}:s1", "anfrage")])
        kennung = schritte[0]["id"]
        self.assertEqual(self.faellig(kennung), f"{self.planung_von(story)['id']}/E1", "wie `_messungen_anlegen`, damit die Planung keinen zweiten anlegt")
        self.assertEqual(self.letzter("backlog.abnehmen")["daten"]["messungen"], [kennung])
        angelegt = self.letzter("aussen.anlegen_intern")
        self.assertEqual((angelegt["daten"]["id"], angelegt["daten"]["kriterium"]), (kennung, f"{story}:s1"))
        with self.als("einheit-a-po"):
            self.assertEqual(self.nein(backlog.abnehmen(feature), "aussenschritt_offen")["daten"]["aussenschritt"], kennung)
        with self.als("unternehmensarchitekt"):
            daten = self.ok(aussen.aussenschritt_abschliessen(kennung, notiz="verständlich gelesen", status="erfuellt"))
        ergebnis = [e for e in self.ergebnisse(story) if e["id"] == daten["kriterium_ergebnis"]][0]
        self.assertEqual((ergebnis["schluessel"], ergebnis["version"], ergebnis["status"]), ("s1", 2, "erfuellt"))
        with self.als("einheit-a-po"):
            self.ok(backlog.abnehmen(feature, messungen=self.feature_messungen(feature)))
        self.assertEqual(len(self.schritte()), 1, "kein zweiter Schritt nach dem Abschluss")

    def test_schritt_der_planung_bleibt_der_einzige(self):
        story = self.gesperrt([("s1", "Die Seite ist verständlich", "urteil", {"misst": "Architekt"})])
        vorher = self.schritte()
        self.assertEqual(len(vorher), 1)
        self.bis_aussen(story)
        self.ok(self.abnehmen(story))
        self.assertEqual(self.schritte(), vorher)
        self.assertNotIn("messungen", self.letzter("backlog.abnehmen")["daten"])

    def test_abgelehnter_schritt_zaehlt_gleich_welcher_status(self):
        story = self.gesperrt([("s1", "Ton passt, misst Gruender", "urteil", {})])
        kennung = self.schritte()[0]["id"]
        self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", kennung, "misst Gruender nicht"))
        self.bis_aussen(story)
        self.ok(self.abnehmen(story))
        self.assertEqual([s["id"] for s in self.schritte()], [kennung])

    def test_kriterium_des_features_ohne_schritt_haelt_die_abnahme(self):
        story = self.gesperrt([("s1", "Text verständlich", "urteil", {})])
        feature = self.ok(backlog.lesen(story))["parent"]
        self.fassung(feature, "f9", 1, messbar="Das Feature liest sich als Ganzes", misst="Architekt", pruefart="urteil")
        self.bis_aussen(story)
        self.ok(self.abnehmen(story, messungen={"s1": {"status": "erfuellt", "beleg": "B-1"}}))
        self.assertEqual(self.schritte(), [])
        with self.als("a1-po"):  # wer das Feature nicht abnehmen darf, legt nichts an
            self.nein(backlog.abnehmen(feature), "nur_einheiten_po")
        self.assertEqual(self.schritte(), [])
        with self.als("einheit-a-po"):
            daten = self.nein(backlog.abnehmen(feature), "aussenschritt_offen")["daten"]
        schritte = self.schritte()
        self.assertEqual([(s["art"], s["bezug"], s["kriterium"]) for s in schritte], [("messung", feature, f"{feature}:f9")], "angelegt trotz Weigerung")
        self.assertEqual((daten["aussenschritt"], daten["nachgeholt"]), (schritte[0]["id"], [schritte[0]["id"]]))
        self.assertEqual(self.letzter("backlog.messungen_nachgeholt")["daten"], {"id": feature, "messungen": [schritte[0]["id"]]})
        with self.als("einheit-a-po"):
            self.assertNotIn("nachgeholt", self.nein(backlog.abnehmen(feature), "aussenschritt_offen")["daten"], "beim zweiten Mal hält der vorhandene Schritt")
        with self.als("unternehmensarchitekt"):
            self.ok(aussen.aussenschritt_abschliessen(schritte[0]["id"], notiz="liest sich", status="erfuellt"))
        with self.als("einheit-a-po"):
            self.ok(backlog.abnehmen(feature, messungen=self.feature_messungen(feature)))

    def test_ohne_planung_faellig_leer(self):
        story = self.gesperrt([("s1", "Text verständlich", "urteil", {})])
        self.fassung(story, "s1", 2, messbar="Text verständlich", misst="Architekt")
        self.bis_aussen(story)
        with kern.transaktion() as db:  # die Story liegt außerhalb jeder Planung
            db.execute("DELETE FROM planung_ziele")
        self.ok(self.abnehmen(story))
        schritte = self.schritte()
        self.assertEqual([s["kriterium"] for s in schritte], [f"{story}:s1"])
        self.assertEqual(self.faellig(schritte[0]["id"]), "")

    def test_messungen_am_feature_holen_trotzdem_nach(self):
        """0.16.6, OPL-51 (Befund 2): Seit der E-PO am Feature misst, holt die Abnahme den Außenschritt auch mit `messungen` nach. Was Gruender misst, ersetzt
        keine Messung des E-PO (messung_nicht_offen)."""
        story = self.gesperrt([("s1", "Text verständlich", "urteil", {})])
        feature = self.ok(backlog.lesen(story))["parent"]
        self.fassung(feature, "f9", 1, messbar="Das Feature liest sich, misst Gruender", pruefart="urteil")
        self.bis_aussen(story)
        self.ok(self.abnehmen(story, messungen={"s1": {"status": "erfuellt", "beleg": "B-1"}}))
        with self.als("einheit-a-po"):
            daten = self.nein(backlog.abnehmen(feature, messungen={"f9": {"status": "erfuellt", "beleg": "B-1"}}), "aussenschritt_offen")["daten"]
        schritte = self.schritte()
        self.assertEqual([(s["art"], s["bezug"], s["kriterium"]) for s in schritte], [("messung", feature, f"{feature}:f9")], "angelegt trotz messungen")
        self.assertEqual(daten["nachgeholt"], [schritte[0]["id"]])
        self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", schritte[0]["id"], "misst Gruender nicht"))  # f9 bleibt ohne Ergebnis
        with self.als("einheit-a-po"):
            self.nein(backlog.abnehmen(feature, messungen={"f9": {"status": "erfuellt", "beleg": "B-1"}}), "messung_nicht_offen")

    def test_story_aus_dem_bestand_ohne_schritt(self):
        """Eine Story, die vor der Korrektur ohne Schritt abgenommen wurde: Die Abnahme des Features holt ihn nach."""
        story = self.gesperrt([("s1", "Text verständlich", "urteil", {})])
        feature = self.ok(backlog.lesen(story))["parent"]
        self.bis_aussen(story)
        self.ok(self.abnehmen(story, messungen={"s1": {"status": "erfuellt", "beleg": "B-1"}}))
        self.fassung(story, "s2", 1, messbar="Ton passt, misst Gruender", pruefart="urteil")  # wie aus dem Bestand: nach der Abnahme, ohne Schritt
        with self.als("einheit-a-po"):
            self.nein(backlog.abnehmen(feature), "aussenschritt_offen")
        self.assertEqual([(s["bezug"], s["kriterium"]) for s in self.schritte()], [(feature, f"{story}:s2")])


# --- betrieb-ad-1: die letzten Tore im Lauf ihrer Art -----------------------------------------------------------------------------------------------------

class ToreAussen(LaufHilfe, Bequem, test_messakteur_abnahme.Hilfe):
    def bis_team(self, story):
        self.story_berichtet(story=story)
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))

    def test_pruefer_im_eingang_mit_sonnet_verweigert(self):
        story = self.gesperrt([("s1", "Text verständlich", "urteil", {})])
        self.bis_team(story)
        with self.im_lauf("qs-pruefer-1", SONNET, "eingang", grund="art_hoechstens"):
            daten = self.nein(backlog.aussen_pruefung(story), "tor_in_falscher_art")["daten"]
        self.assertEqual((daten["tor"], daten["lauf_art"], daten["modell"], daten["verlangt"]), ("aussen_pruefung", "eingang", SONNET, OPUS))
        self.assertIn("im Lauf der Art aussen_pruefung", daten["ersatz"])
        self.assertEqual(self.eintrag(story)["status"], "geprueft_team")
        with self.im_lauf("qs-pruefer-1", HAIKU, "sitzung_beitrag", grund="art_hoechstens"):
            self.nein(backlog.aussen_pruefung(story), "tor_in_falscher_art")
        with self.im_lauf("qs-pruefer-1", OPUS, "aussen_pruefung"):
            self.ok(backlog.aussen_pruefung(story))

    def test_ersatz_und_hoeherer_rang_gehen(self):
        for modell, art, grund in ((SONNET, "eingang", "ersatz"), (FABLE, "auftrag", "wunsch"), (OPUS, "eingang", "rolle")):
            with self.subTest(modell=modell, grund=grund):
                story = self.gesperrt([("s1", "Text verständlich", "urteil", {})])
                self.bis_team(story)
                with self.im_lauf("qs-pruefer-1", modell, art, grund=grund):
                    self.ok(backlog.aussen_pruefung(story))

    def test_fail_closed(self):
        story = self.gesperrt([("s1", "Text verständlich", "urteil", {})])
        self.bis_team(story)
        lauf = {"run": os.environ["COASE_RUN"], "art": "aussen_pruefung", "modell_grund": "art_fest"}
        for name, daten in (("fremder Agent", {**lauf, "agent": "qs-pruefer-2", "modell": OPUS}), ("ohne Modell", {**lauf, "agent": "qs-pruefer-1"}),
                            ("Rang unbekannt", {**lauf, "agent": "qs-pruefer-1", "modell": "claude-neu-1"}), ("unlesbar", "{kaputt"), ("Liste", "[]")):
            with self.subTest(name):
                self.prozess(daten)
                with self.als("qs-pruefer-1"):
                    self.nein(backlog.aussen_pruefung(story), "tor_ohne_modell")
        self.assertEqual(self.eintrag(story)["status"], "geprueft_team")

    def test_ordner_ohne_prozess_json_ist_fail_closed(self):
        """`launcher.aufraeumen` hat den Lauf als verwaist abgeräumt (prozess.json weg, Ordner bleibt): kein Tor."""
        story = self.gesperrt([("s1", "Text verständlich", "urteil", {})])
        self.bis_team(story)
        self.prozess({}).unlink()
        with self.als("qs-pruefer-1"):
            self.nein(backlog.aussen_pruefung(story), "tor_ohne_modell")
        (kern.laufzeit() / "laeufe" / os.environ["COASE_RUN"]).rmdir()
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))

    def test_beendeter_lauf_gilt_ueber_die_buchung(self):
        """Release-Nachweis 0.15.0: Nach dem Ende ist prozess.json weg; das Tor liest Agent, Modell, Art und Grund aus der Zeile in `laeufe`."""
        run = os.environ["COASE_RUN"]
        for modell, art, grund, erwartet in ((SONNET, "eingang", "art_hoechstens", "tor_in_falscher_art"), (OPUS, "aussen_pruefung", "art_fest", None),
                                             (HAIKU, "aussen_pruefung", "ersatz", None)):
            with self.subTest(modell=modell, grund=grund):
                story = self.gesperrt([("s1", "Text verständlich", "urteil", {})])
                self.bis_team(story)
                with kern.transaktion() as db:
                    db.execute("DELETE FROM laeufe WHERE run = ?", (run,))
                    db.execute("INSERT INTO laeufe (run, agent, instanz, modell, org_version, story, kette, ziel, topf, einheit, team, start, ende, dauer_ms, turns, "
                               "kosten_usd, is_error, permission_denials, art, modell_grund) VALUES (?, 'qs-pruefer-1', 'i', ?, '', '', '', '', 'betrieb', 'Q', '', "
                               "'', '', 0, 0, 0, 0, '[]', ?, ?)", (run, modell, art, grund))
                with self.als("qs-pruefer-1"):
                    antwort = backlog.aussen_pruefung(story)
                if erwartet:
                    self.assertEqual(self.nein(antwort, erwartet)["daten"]["lauf_art"], art)
                else:
                    self.ok(antwort)
        with kern.transaktion() as db:
            db.execute("DELETE FROM laeufe WHERE run = ?", (run,))

    def test_ueber_den_mcp_server_auch_fuer_subagenten(self):
        """Wie im Betrieb: der Server als eigener Prozess mit der Umgebung aus mcp.json; ein Subagent (Teil) zählt mit dem Modell seines Laufs."""
        story = self.gesperrt([("s1", "Text verständlich", "urteil", {})])
        self.bis_team(story)
        umgebung = {**os.environ, "COASE_AGENT": "qs-pruefer-1"}
        datei = self.prozess({"run": os.environ["COASE_RUN"], "agent": "qs-pruefer-1", "modell": SONNET, "art": "eingang", "modell_grund": "art_hoechstens"})
        for teil in ("", "general-purpose:a1b2c3"):
            with self.subTest(teil=teil):
                sitzung = test_mcp.Sitzung("backlog", umgebung)
                self.addCleanup(sitzung.schliessen)
                meta = test_mcp.aufruf_anmelden("backlog", "aussen_pruefung", umgebung, teil=teil)
                antwort = sitzung.anfrage("tools/call", {"name": "aussen_pruefung", "arguments": {"eintrag_id": story}, "_meta": meta})
                self.assertTrue(antwort["result"]["content"][0]["text"].startswith("REFUSED tor_in_falscher_art"), antwort)
                sitzung.schliessen()
        kern.json_schreiben(datei, {**json.loads(datei.read_text(encoding="utf-8")), "modell": OPUS, "art": "aussen_pruefung"})
        sitzung = test_mcp.Sitzung("backlog", umgebung)
        self.addCleanup(sitzung.schliessen)
        antwort = sitzung.anfrage("tools/call", {"name": "aussen_pruefung", "arguments": {"eintrag_id": story}})
        self.assertTrue(antwort["result"]["content"][0]["text"].startswith("DECIDED"), antwort)

    def test_tor_ohne_feste_regel_ist_fail_closed(self):
        m = kern.modell()
        m["platforms"]["arbeit"] = [z for z in m["platforms"]["arbeit"] if z["id"] != "aussen_pruefung"]
        with self.im_lauf("qs-pruefer-1", OPUS, "aussen_pruefung"):
            self.assertEqual(self.nein(kern.antwortet(lambda: kern.tor_modell_pruefen(m, "aussen_pruefung"))(), "tor_ohne_modell")["daten"]["verlangt"], "")
            self.nein(kern.antwortet(lambda: kern.tor_modell_pruefen(kern.modell(), "abnahme"))(), "tor_ohne_modell")

    def test_mensch_sitzung_und_ohne_lauf_nicht_betroffen(self):
        """Menschen und interaktive Sitzungen (ohne COASE_RUN) prüft das Tor nicht; ohne prozess.json führt der Launcher keinen Lauf (die übrigen Tests)."""
        m = kern.modell()
        with self.als(None):
            self.assertIsNone(kern.tor_modell_pruefen(m, "go_pruefung"))
        with self.als_sitzung("stabs-agent"):
            self.assertIsNone(kern.tor_modell_pruefen(m, "go_pruefung"))
        with self.als("stabs-agent"):
            self.assertIsNone(kern.tor_modell_pruefen(m, "go_pruefung"))

    def test_abnahme_der_story_durch_den_t_po_mit_sonnet_bleibt(self):
        story = self.gesperrt([("s1", "Text verständlich", "urteil", {})])
        self.bis_aussen(story)
        with self.im_lauf("a1-po", SONNET, "abnahme", grund="art_hoechstens"):
            self.ok(backlog.abnehmen(story, messungen={"s1": {"status": "erfuellt", "beleg": "B-1"}}))

    def test_feature_abnahme_durch_den_e_po(self):
        story = self.gesperrt([("s1", "Text verständlich", "urteil", {})])
        feature = self.ok(backlog.lesen(story))["parent"]
        self.bis_aussen(story)
        self.ok(self.abnehmen(story, messungen={"s1": {"status": "erfuellt", "beleg": "B-1"}}))
        with self.im_lauf("einheit-a-po", SONNET, "eingang", grund="art_hoechstens"):
            self.assertEqual(self.nein(backlog.abnehmen(feature), "tor_in_falscher_art")["daten"]["tor"], "feature_abnahme")
        self.assertEqual(self.eintrag(feature)["status"], "bereit")
        with self.im_lauf("einheit-a-po", OPUS, "feature_abnahme"):
            self.ok(backlog.abnehmen(feature, messungen=self.feature_messungen(feature)))


class ToreFachreview(LaufHilfe, test_prueflauf.PrueflaufTest):
    def setUp(self):  # wie test_fachreview.Fachreview, ohne dessen Tests zu erben
        super().setUp()
        test_fachreview.modell()
        self.produkt()

    def test_fachreview_nur_im_lauf_seiner_art(self):
        story, _ = test_fachreview.Fachreview.berichtet(self)
        with self.im_lauf("a1-autor-2", SONNET, "eingang", grund="art_hoechstens"):
            self.assertEqual(self.nein(fachreview.fachreview_abgeben(story, "security", "ok"), "tor_in_falscher_art")["daten"]["tor"], "fachreview")
        with self.lesen() as db:
            self.assertEqual(fachreview.zeilen(db, story), [])
        with self.im_lauf("a1-autor-2", OPUS, "fachreview"):
            self.ok(fachreview.fachreview_abgeben(story, "security", "ok"))

    @contextmanager
    def lesen(self):
        with kern.lesen() as db:
            yield db


class ToreGo(LaufHilfe, test_go.GoTest):
    def test_go_pruefung_nur_im_lauf_ihrer_art(self):
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        with self.im_lauf(test_go.STAB, SONNET, "sitzung_beitrag", grund="art_hoechstens"):
            self.assertEqual(self.nein(aussen.go_pruefung_vermerken(kennung, "ok", "Belege geprüft"), "tor_in_falscher_art")["daten"]["tor"], "go_pruefung")
        self.assertEqual(self.zeile(kennung)["status"], "anfrage")
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM go_pruefungen").fetchone())
        with self.im_lauf(test_go.STAB, OPUS, "go_pruefung"):
            self.assertEqual(self.ok(aussen.go_pruefung_vermerken(kennung, "ok", "Belege geprüft"))["status"], "in_arbeit")


class LauncherSchreibtGrund(LaufHilfe, test_messakteur_abnahme.Hilfe):
    def test_tore_sind_die_festen_zeilen(self):
        fest = sorted(z["id"] for z in kern.modell()["platforms"]["arbeit"] if z.get("regel") == "fest")
        self.assertEqual(sorted(kern.TORE), fest)
        self.assertTrue(all(profile.modell_rang(z["modell"]) == profile.modell_rang(OPUS) for z in kern.modell()["platforms"]["arbeit"] if z["id"] in kern.TORE))



class LauncherSchreibtErsatz(test_launcher.LauferTest):
    """prozess.json trägt `modell_grund`, sonst erkennt das Tor den Ersatz nicht."""

    def setUp(self):
        super().setUp()
        self.budget(einheit="pruefzelle")

    def test_prozess_json_traegt_modell_grund(self):
        import launcher
        geschrieben, echt = [], kern.json_schreiben

        def mitschreiben(pfad, daten):
            if Path(pfad).name == "prozess.json":
                geschrieben.append(dict(daten))
            return echt(pfad, daten)
        for ersatz, grund in ((HAIKU, "ersatz"), ("", "art_hoechstens")):
            with self.subTest(grund=grund), mock.patch.dict(os.environ, {"COASE_MODELL_ERSATZ": ersatz}), mock.patch.object(launcher.kern, "json_schreiben", mitschreiben):
                self.ok(launcher.lauf("qs-pruefer-1", "Eingang", art="eingang"))
            self.assertEqual((geschrieben[-1]["modell_grund"], geschrieben[-1]["art"]), (grund, "eingang"))


# --- N2: Texte ------------------------------------------------------------------------------------------------------------------------------------------

class TexteN2(test_messakteur_abnahme.Hilfe):
    def test_auftrag_und_profil_nennen_die_entscheidung(self):
        story = self.gesperrt([("s1", "Soll: Text verständlich", "urteil", {})])
        self.bis_aussen(story)
        auftrag = takt._auftrag_po(story)
        for teil in ("nimm nicht ab", "Bei Stufe soll oder kann darfst du abnehmen", "`entscheidung` D-n", "bei muss nie", "entscheidung nur bei nicht_erfuellt"):
            self.assertIn(teil, auftrag)
        regeln = json.dumps(profile.PROFILE, ensure_ascii=False)
        self.assertIn("Bei Stufe soll oder kann darfst du stattdessen abnehmen", regeln)

    def test_rs20_auftrag_und_profil_nennen_ebene_einheit_und_e_po(self):
        """RS-20 k1: Auftrag (`takt._auftrag_po`) und Regel `fuehrung` nennen hinter der Ausnahme N2 die Ebene einheit und den E-PO als Weg.
        Geprüft wird nur der Teil ab dem Ausnahmesatz, denn E-PO steht in beiden Texten schon an anderer Stelle."""
        story = self.gesperrt([("s1", "Soll: Text verständlich", "urteil", {})])
        self.bis_aussen(story)
        auftrag = takt._auftrag_po(story)
        ausnahme = auftrag[auftrag.index("Ausnahme (Korrektur 0.15.0, N2)"):]
        satz = "Bei Stufe soll oder kann darfst du stattdessen abnehmen"
        regel = next(r for r in profile.PROFILE["fuehrung"]["regeln"] if satz in r)
        regel = regel[regel.index(satz):]
        for name, text in (("auftrag", ausnahme), ("profil", regel)):
            with self.subTest(text=name):
                self.assertIn("Ebene einheit", text)
                self.assertIn("E-PO", text)
                self.assertIn("entscheidung_ebene_zu_tief", text)
                self.assertIn("code_senden, vorgang = Story", text)
