"""S-419 (R-5, R-29, C-01, C-08; ON-k9 Teil): `info.*` weckt nicht, was eine Rolle wecken soll, geht als Auftrag mit Code und Anhang (`auftrag_an`)."""
import hashlib
from datetime import timedelta
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest

import bus
import eskalation
import kern
import takt


class AuftragAn(FirmaTest):
    def geweckt(self, agent):
        return [a["zustand"] for a in takt.faellige_arbeit()[0] if a["art"] == "eingang" and a["agent"] == agent]

    def systemnachricht(self, an="a1-po", code="info.share", vorgang="V-1"):
        with kern.transaktion() as db:
            return bus.systemnachricht(db, "takt", an, code, vorgang, "Text")

    def beauftragen(self, rolle="a1-po", anhang="Bitte prüfen.", **mehr):
        with kern.transaktion() as db:
            return bus.auftrag_an(db, "mensch:gruender", rolle, anhang, **mehr)

    def verweigert(self, grund, **mehr):
        with self.assertRaises(kern.Verweigert) as fehler:
            self.beauftragen(**mehr)
        self.assertEqual(fehler.exception.grund, grund)
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nachrichten").fetchone()[0], 0)

    def test_info_weckt_keinen_lauf_und_bleibt_im_eingang(self):
        kennungen = [self.systemnachricht(code=code, vorgang=code) for code in ("info.share", "info.system.notice")]
        self.assertEqual(self.geweckt("a1-po"), [])
        with self.als("a1-po"):
            self.assertEqual([n["id"] for n in self.ok(bus.eingang())["nachrichten"]], kennungen)

    def test_info_an_den_stab_weckt_ihn_nicht(self):
        self.systemnachricht(an="stabs-agent", code="info.system.notice", vorgang="budget:A:betrieb:80:2026-11-26")
        self.assertEqual(self.geweckt("stabs-agent"), [])

    def test_code_senden_meldet_ob_geweckt_wird(self):
        self.vorgaenge()
        with self.als("a1-autor-1"):
            self.assertFalse(self.ok(bus.code_senden("a1-po", "info.share", "V-1"))["weckt"])
            self.assertTrue(self.ok(bus.code_senden("a1-po", "delegate.task.done", "V-2"))["weckt"])
        self.assertEqual(len(self.geweckt("a1-po")), 1)

    def test_auftrag_weckt_regulaer_mit_anhang(self):
        daten = self.beauftragen()
        self.assertEqual(daten["anhang_sha256"], hashlib.sha256("Bitte prüfen.".encode("utf-8")).hexdigest())
        self.assertEqual(self.geweckt("a1-po"), [daten["id"]])
        with self.als("a1-po"):
            nachricht = self.ok(bus.eingang())["nachrichten"][0]
        self.assertEqual((nachricht["von"], nachricht["code"], nachricht["inhalt"]), ("mensch:gruender", "auftrag_an", "Bitte prüfen."))

    def test_zustand_nennt_nur_weckende_nachrichten(self):
        """Eine neue Kenntnisnachricht ändert den Zustand nicht und setzt darum den Versuchszähler nicht zurück."""
        daten = self.beauftragen()
        self.systemnachricht(vorgang="V-2")
        self.assertEqual(self.geweckt("a1-po"), [daten["id"]])

    def test_auftrag_ohne_weckenden_code_wird_verweigert(self):
        for code in ("info.share", "info.request.clarification", "decision.request.option"):
            with self.subTest(code=code):
                self.verweigert("code_weckt_nicht", code=code)

    def test_auftrag_mit_unbekanntem_code_oder_empfaenger_wird_verweigert(self):
        self.verweigert("code_unbekannt", code="erfunden.code")
        self.verweigert("empfaenger_unbekannt", rolle="niemand")
        self.verweigert("empfaenger_wird_nicht_geweckt", rolle="gruender")
        self.verweigert("empfaenger_wird_nicht_geweckt", rolle="unternehmensarchitekt")
        self.verweigert("pflichtfeld_leer:anhang", anhang=" ")
        self.verweigert("anhang_zu_lang", anhang="x" * (bus.AUFTRAG_MAX + 1))

    def test_derselbe_offene_auftrag_nur_einmal(self):
        self.beauftragen()
        with self.assertRaises(kern.Verweigert) as fehler:
            self.beauftragen()
        self.assertEqual(fehler.exception.grund, "duplikat")

    def test_kein_agent_beauftragt_ueber_die_verben(self):
        with self.als("a1-autor-1"):
            self.nein(bus.code_senden("a1-po", "auftrag_an", "V-1"), "nur_ueber_auftrag_an")
            self.nein(bus.auftrag_an_mensch("gruender", "a1-po", "gibt-es-nicht"), "nur_mensch_im_eigenen_terminal")
        self.assertNotIn(bus.auftrag_an_mensch.__name__, [w.__name__ for w in bus.WERKZEUGE])


class InfoMitAuftrag(FirmaTest):
    """RS-19a (F-173, OPL-105, OPL-87 Lücke 1; Entscheidung Gruender F8): Eine `info.*`-Nachricht mit Decke auto von E-PO, E-AM, Stab oder Architekt an den T-PO
    eines Teams, zu dem der Vorgang gehört (Story, Feature oder Planung des Teams, nicht am Ende), verweigert `code_senden` mit `info_ohne_weckruf`; `ersatz`
    nennt `auftrag_an`. Sonst bleibt alles wie bisher (S-419): zugestellt, `weckt: false`, kein Weckruf."""

    geweckt = AuftragAn.geweckt  # derselbe Helfer, ohne die Tests von AuftragAn ein zweites Mal zu erben

    def anzahl(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM nachrichten").fetchone()[0]

    def status(self, eintrag, wert):
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = ? WHERE id = ?", (wert, eintrag))

    def story_in_arbeit(self, feature=None):
        """Story bereit (`story_bereit`), dann `in_arbeit` per UPDATE wie test_takt. Der Takt liest an einer Story in Arbeit `claim_ablauf`; ohne Wert
        bräche `takt.faellige_arbeit` (Helfer `geweckt`) mit zeit_ungueltig ab, darum steht dort eine Stunde ab jetzt."""
        story = self.story_bereit(feature)
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'in_arbeit', claim_ablauf = ? WHERE id = ?",
                       ((kern.jetzt() + timedelta(hours=1)).isoformat(timespec="seconds"), story))
        return story

    def gesendet(self):
        """Nachweise `bus.code_senden` einer gesendeten Nachricht. Eine Weigerung protokolliert der Rahmen `kern.werkzeug` mit ergebnis REFUSED, wie bei jedem Verb."""
        return [e for e in self.kette() if e["art"] == "bus.code_senden" and e["ergebnis"] != "REFUSED"]

    def abgewiesen(self, von, vorgang, an="a1-po", code="info.share"):
        """k1: Weigerung mit an, vorgang und ersatz; keine neue Zeile in `nachrichten`, kein Nachweis einer gesendeten Nachricht."""
        vorher, nachweise = self.anzahl(), len(self.gesendet())
        with self.als(von):
            antwort = self.nein(bus.code_senden(an, code, vorgang), "info_ohne_weckruf")
        self.assertEqual(antwort["grund"], "info_ohne_weckruf")
        self.assertEqual({k: antwort["daten"].get(k) for k in ("an", "vorgang", "ersatz")}, {"an": an, "vorgang": vorgang, "ersatz": "auftrag_an"})
        self.assertEqual(self.anzahl(), vorher)
        self.assertEqual(len(self.gesendet()), nachweise)
        self.assertEqual((self.letzter("bus.code_senden")["ergebnis"], self.letzter("bus.code_senden")["daten"]["grund"]), ("REFUSED", "info_ohne_weckruf"))
        return antwort

    def zugestellt(self, von, an, vorgang, code="info.share"):
        """k2/k4: zugestellt wie bisher, Antwort mit genau id, decke, weckt, schleife; `weckt` false; kein neuer Weckruf über den Eingang."""
        vorher = {agent: self.geweckt(agent) for agent in ("a1-po", an)}
        with self.als(von):
            daten = self.ok(bus.code_senden(an, code, vorgang))
        self.assertEqual(set(daten), {"id", "decke", "weckt", "schleife"})
        self.assertFalse(daten["weckt"])
        with kern.lesen() as db:
            zeile = db.execute("SELECT von, an, code, vorgang, status FROM nachrichten WHERE id = ?", (daten["id"],)).fetchone()
        self.assertEqual(tuple(zeile), (von, an, code, vorgang, "offen"))
        for agent, zustand in vorher.items():
            self.assertEqual(self.geweckt(agent), zustand, agent)
        return daten

    # --- k1 ----------------------------------------------------------------------

    def test_rs19a_e_po_info_share_an_t_po_zur_story_verweigert(self):
        """k1: E-PO der Einheit A sendet `info.share` an den T-PO von A1 zu einer Story von A1 in Arbeit."""
        story = self.story_in_arbeit()
        self.abgewiesen("einheit-a-po", story)
        self.assertEqual(self.geweckt("a1-po"), [])

    def test_rs19a_feature_und_planung_des_teams_verweigert(self):
        """k1: Planung, in der A1 plant (Muster test_rs19b_rueckfrage_planung), und Feature von A1 im Status bereit mit einer Story in Arbeit."""
        feature = self.feature_bereit(etappen=2)
        planung_id = self.phase_teams(feature)
        self.abgewiesen("einheit-a-po", planung_id)
        self.story_in_arbeit(feature)
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT status FROM eintraege WHERE id = ?", (feature,)).fetchone()["status"], "bereit")
        self.abgewiesen("einheit-a-po", feature)
        self.abgewiesen("einheit-a-po", planung_id)

    def test_rs19a_stab_und_e_am_ebenso(self):
        """k1: Stab, E-AM (`einheit-a-teamcoach`) und Architekt werden mit derselben Story ebenso abgewiesen."""
        story = self.story_in_arbeit()
        for von in ("stabs-agent", "einheit-a-teamcoach", "unternehmensarchitekt"):
            with self.subTest(von=von):
                self.abgewiesen(von, story)

    def test_rs19a_jeder_info_code_mit_decke_auto(self):
        """k1 Bedingung 1: nicht nur `info.share`, jeder `info.*`-Code mit Decke auto, den ein Agent senden darf (hier info.system.notice)."""
        story = self.story_in_arbeit()
        self.abgewiesen("einheit-a-po", story, code="info.system.notice")

    def test_rs19a_t_po_mehrerer_teams(self):
        """k1 Bedingung 3: Das Team kommt aus dem Vorgang, nicht aus `kern.team_von`. q1-po führt Q1 und Q5; eine Story von Q5 trifft ihn ebenso."""
        story = self.story_in_arbeit()
        self.assertEqual(kern.team_von("q1-po"), "Q1")
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET team = 'Q5' WHERE id = ?", (story,))
        self.abgewiesen("einheit-q-po", story, an="q1-po")

    def test_rs19a_reihenfolge_der_weigerungen(self):
        """k4: `vorgang_*` und `decke_*` kommen vor `info_ohne_weckruf`, `duplikat` danach."""
        story = self.story_in_arbeit()
        with self.als("einheit-a-po"):
            self.nein(bus.code_senden("a1-po", "info.share", "S-999"), "vorgang_unbekannt")
            self.nein(bus.code_senden("a1-po", "info.share", "Freitext"), "vorgang_keine_kennung")
            self.nein(bus.code_senden("a1-po", "auftrag_an", story), "nur_ueber_auftrag_an")
            self.nein(bus.code_senden("a1-po", "decision.request.option", story), "decke_mensch_entscheidet")
        with kern.transaktion() as db:  # eine offene Nachricht mit demselben Fingerabdruck, wie test_takt sie anlegt
            bus.systemnachricht(db, "einheit-a-po", "a1-po", "info.share", story, "Bitte weitere Story")
        self.abgewiesen("einheit-a-po", story)

    # --- k2 ----------------------------------------------------------------------

    def test_rs19a_ohne_auftragscharakter_wie_bisher(self):
        """k2: Ohne Auftragscharakter zugestellt, `weckt: false`, kein Weckruf für a1-po."""
        self.vorgaenge()
        story = self.story_in_arbeit()
        faelle = [
            ("a", "einheit-a-po", "a1-po", "V-1", "info.share"),
            ("c", "einheit-a-po", "a1-teamcoach", story, "info.share"),
            ("d", "a1-autor-1", "a1-po", story, "info.share"),
            ("e", "einheit-a-po", "a1-po", story, "info.request.clarification"),
        ]
        for fall, von, an, vorgang, code in faelle:
            with self.subTest(fall=fall):
                daten = self.zugestellt(von, an, vorgang, code)
                self.assertEqual(daten["decke"], "ask" if fall == "e" else "auto")
        self.status(story, "abgenommen")
        with self.subTest(fall="b"):
            self.zugestellt("einheit-a-po", "a1-po", story)


class S165AuftragVonOben(FirmaTest):
    """O165r (blinde Prüfung von O165; k1, k2, k4, k5): Kein Agent bekommt ein neues Senderecht. `auftrag_an` verweigert `code_senden` jedem Agenten, auch
    dem E-PO (`nur_ueber_auftrag_an`). Den T-PO weckt der Auftrag von oben über einen Auftrags-Code (`task.*` mit Decke auto oder ask, `bus.auftrags_codes`),
    den jeder Agent schon senden darf; geändert ist nur die Weckentscheidung der Plattform aus Code und Modell (Tandem der Einheit, Team mit `unit` und
    `po_agent`). Am Stand O165 rot: Dort ging `auftrag_an` vom E-PO durch, und `task.deliverable.request` (Decke ask) weckte niemanden.
    Geändert gegenüber O165 (Grund in Ergebnisdatei der Umsetzung): Die Tests sendeten `auftrag_an` über `code_senden`, genau die Befugnis, die der Befund rügt; sie
    senden jetzt den Auftrags-Code, die Weigerung von `auftrag_an` ist eigener Negativtest."""

    geweckt = AuftragAn.geweckt
    story_in_arbeit = InfoMitAuftrag.story_in_arbeit
    CODE = "task.deliverable.request"  # Auftrags-Code mit Decke ask: Weckt nur von oben

    def anzahl(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM nachrichten").fetchone()[0]

    def test_s165r_k1_auftrags_codes_aus_dem_katalog(self):
        """Die Auftrags-Codes sind genau die `task.*` des Katalogs, die ein Agent senden darf (Decke auto oder ask); `auftrag_an` und Codes mit Decke `decke`
        gehören nie dazu. Gegen den echten Katalog (model/codes.yaml); das Testmodell (`hilfe.kleines_modell`) führt nur einen Teil davon."""
        import yaml  # die Prüfumgebung hat PyYAML (wie test_modell_je_art.py); nur dieser Test braucht es
        katalog = yaml.safe_load((PLATTFORMEN_ORDNER.parent / "model" / "codes.yaml").read_text(encoding="utf-8"))["codes"]
        m = {"codes": {eintrag["id"]: eintrag for eintrag in katalog}}
        erwartet = ["task.deliverable.request", "task.misdirected", "task.receipt.confirm", "task.reminder.followup",
                    "task.reminder.recurring", "task.signature.route", "task.travel.prepare"]
        self.assertEqual(bus.auftrags_codes(m), erwartet)
        for code in (bus.AUFTRAG, "task.deliverable.submit", "task.draft.prepare", "delegate.task.done", "info.share", "erfunden.task"):
            with self.subTest(code=code):
                self.assertFalse(bus.auftrags_code(code, m))
        # Im Testmodell genau die Auftrags-Codes des Katalogs, die es führt.
        test_modell = kern.modell()
        self.assertEqual(bus.auftrags_codes(test_modell), [c for c in erwartet if c in test_modell["codes"]])

    def test_s165r_k1_negativ_auftrag_an_auch_vom_e_po_verweigert(self):
        """Negativ: `auftrag_an` über `code_senden` verweigert jedem Agenten `nur_ueber_auftrag_an`, auch dem E-PO an den T-PO seiner Einheit; keine Zeile."""
        self.vorgaenge()
        for von in ("einheit-a-po", "einheit-a-teamcoach", "stabs-agent", "unternehmensarchitekt", "a1-teamcoach", "a1-autor-1"):
            with self.subTest(von=von), self.als(von):
                self.nein(bus.code_senden("a1-po", bus.AUFTRAG, "V-1"), "nur_ueber_auftrag_an")
        with self.als("einheit-q-po"):
            self.nein(bus.code_senden("q1-po", bus.AUFTRAG, "V-1"), "nur_ueber_auftrag_an")
        self.assertEqual(self.anzahl(), 0)
        self.assertEqual(self.geweckt("a1-po"), [])

    def test_s165_k1_e_po_weckt_t_po_der_eigenen_einheit(self):
        self.vorgaenge()
        with self.als("einheit-a-po"):
            daten = self.ok(bus.code_senden("a1-po", self.CODE, "V-1"))
        self.assertEqual((daten["decke"], daten["weckt"]), ("ask", True))
        self.assertEqual(self.geweckt("a1-po"), [daten["id"]])
        eintraege = [e for e in self.kette() if e["art"] == "bus.code_senden" and isinstance(e.get("daten"), dict) and e["daten"].get("id") == daten["id"]]
        self.assertIn(("DECIDED", self.CODE, "A"), [(e["ergebnis"], e["daten"].get("code"), e["daten"].get("einheit")) for e in eintraege])
        with self.als("a1-po"):
            eingang = self.ok(bus.eingang())["nachrichten"]
        self.assertEqual([(n["id"], n["von"], n["code"]) for n in eingang], [(daten["id"], "einheit-a-po", self.CODE)])

    def test_s165_k1_hierarchie_aus_dem_modell_fremde_einheit_nicht(self):
        """Negativ: Der T-PO einer fremden Einheit bekommt die Nachricht (das Senderecht bleibt, wie es war), geweckt wird er nicht; der E-PO von Q weckt die
        T-POs seiner Teams Q1 und Q2."""
        self.vorgaenge()
        with self.als("einheit-q-po"):
            for an in ("q1-po", "q2-po"):
                with self.subTest(an=an):
                    self.assertTrue(self.ok(bus.code_senden(an, self.CODE, "V-1"))["weckt"])
            self.assertFalse(self.ok(bus.code_senden("a1-po", self.CODE, "V-1"))["weckt"])
        with self.als("einheit-a-po"):
            self.assertFalse(self.ok(bus.code_senden("q1-po", self.CODE, "V-2"))["weckt"])
        self.assertEqual(self.geweckt("a1-po"), [])
        self.assertEqual(len(self.geweckt("q1-po")), 1)
        self.assertEqual(self.anzahl(), 4)
        self.assertEqual(bus.auftrag_von_oben("einheit-q-po", "q1-po", kern.modell()), "Q")
        self.assertIsNone(bus.auftrag_von_oben("einheit-q-po", "a1-po", kern.modell()))
        self.assertIsNone(bus.weckt_von_oben("einheit-q-po", "q1-po", "info.share", kern.modell()))

    def test_s165_k1_nur_der_e_po_und_nur_an_den_t_po(self):
        """Negativ: Von E-AM, T-AM und T-UT an den T-PO, vom E-PO an T-AM, T-UT oder Stab geht der Auftrags-Code zu, weckt aber nicht."""
        self.vorgaenge()
        faelle = [("einheit-a-teamcoach", "a1-po"), ("a1-teamcoach", "a1-po"), ("a1-autor-1", "a1-po"), ("einheit-a-po", "a1-teamcoach"),
                  ("einheit-a-po", "a1-autor-1"), ("einheit-a-po", "stabs-agent")]
        for von, an in faelle:
            with self.subTest(von=von, an=an), self.als(von):
                self.assertFalse(self.ok(bus.code_senden(an, self.CODE, "V-1"))["weckt"])
        for agent in ("a1-po", "a1-teamcoach", "a1-autor-1", "stabs-agent"):
            self.assertEqual(self.geweckt(agent), [], agent)
        with self.als("einheit-a-po"):
            daten = self.ok(bus.code_senden("a1-po", self.CODE, "V-1"))
        self.assertEqual(self.geweckt("a1-po"), [daten["id"]])

    def test_s165_k5_info_weckt_weiter_nicht_der_auftrag_schon(self):
        self.vorgaenge()
        with self.als("einheit-a-po"):
            info = self.ok(bus.code_senden("a1-po", "info.share", "V-1"))
            auftrag = self.ok(bus.code_senden("a1-po", self.CODE, "V-2"))
        self.assertEqual((info["weckt"], auftrag["weckt"]), (False, True))
        self.assertEqual(self.geweckt("a1-po"), [auftrag["id"]])
        with kern.lesen() as db:
            self.assertEqual(bus.weckende(db, [info["id"], auftrag["id"]]), [auftrag["id"]])

    def test_s165_k1_info_ohne_weckruf_nennt_dem_e_po_den_weg(self):
        """Die Weigerung aus RS-19a bleibt (Grund und ersatz), nennt dem E-PO aber den Weg, der weckt: den Auftrags-Code, nie `auftrag_an`; der E-AM bekommt
        keinen."""
        story = self.story_in_arbeit()
        with self.als("einheit-a-po"):
            antwort = self.nein(bus.code_senden("a1-po", "info.share", story), "info_ohne_weckruf")
            self.assertEqual((antwort["daten"]["ersatz"], antwort["daten"]["weg"]), (bus.AUFTRAG, bus.WEG_AUFTRAG))
            self.assertIn("task.deliverable.request", antwort["daten"]["weg"])
            self.assertNotIn(bus.AUFTRAG, antwort["daten"]["weg"])
            self.nein(bus.code_senden("a1-po", bus.AUFTRAG, story), "nur_ueber_auftrag_an")
            daten = self.ok(bus.code_senden("a1-po", self.CODE, story))
        self.assertEqual(self.geweckt("a1-po"), [daten["id"]])
        with self.als("einheit-a-teamcoach"):
            antwort = self.nein(bus.code_senden("a1-po", "info.share", story), "info_ohne_weckruf")
        self.assertNotIn("weg", antwort["daten"])

    def test_s165_k4_uebergabe_ueber_codes_architekt_nie_ziel(self):
        """k4: Die Übergabe ist eine Nachricht mit einem Code des Katalogs; den Architekten erreicht kein Auftrag, und `_nie_architekt` verweigert ihn als Ziel."""
        self.vorgaenge()
        with self.als("einheit-a-po"):
            self.nein(bus.code_senden("unternehmensarchitekt", bus.AUFTRAG, "V-1"), "nur_ueber_auftrag_an")
            daten = self.ok(bus.code_senden("a1-po", self.CODE, "V-1"))
        with kern.lesen() as db:
            code = db.execute("SELECT code FROM nachrichten WHERE id = ?", (daten["id"],)).fetchone()["code"]
        self.assertIn(code, kern.modell()["codes"])
        with self.assertRaises(kern.Verweigert) as fehler:
            with kern.transaktion() as db:
                bus.auftrag_an(db, "mensch:gruender", "unternehmensarchitekt", "Bitte prüfen.")
        self.assertEqual(fehler.exception.grund, "empfaenger_wird_nicht_geweckt")
        with self.assertRaises(kern.Verweigert) as fehler:
            eskalation._nie_architekt("unternehmensarchitekt", 1, "V-1")
        self.assertEqual(fehler.exception.grund, "eskalationsziel_architekt")
        self.assertEqual(self.geweckt("unternehmensarchitekt"), [])


class S165bImTeam(FirmaTest):
    """O165b (OPL-165, k1b; Beleg Main N-8469, N-8470): Vom T-PO an einen T-UT seines Teams weckt ein Auftrags-Code (`task.*` mit Decke auto oder ask) den
    Empfänger über den Eingang, eine reine Info (`info.*`) nicht; die Plattform entscheidet nach Code-Art und Hierarchie aus dem Modell, nie nach dem Freitext.
    Kein neues Senderecht: Der T-PO sendet diese Codes schon. Am Stand O165r rot: Dort weckte task.deliverable.request (Decke ask) den T-UT nicht, die Antwort
    auf `info.*` nannte keinen Auftrags-Code, und `bus.auftrag_im_team`, `bus.weckt_im_team` und `bus.WEG_AUFTRAG_TEAM` gab es nicht."""

    geweckt = AuftragAn.geweckt
    CODE = "task.deliverable.request"  # Auftrags-Code mit Decke ask: weckt nur über die Hierarchie

    def test_s165b_k1b_auftrags_code_des_t_po_weckt_den_t_ut_seines_teams(self):
        self.vorgaenge()
        with self.als("a1-po"):
            auftrag = self.ok(bus.code_senden("a1-autor-1", self.CODE, "V-1"))
            erinnerung = self.ok(bus.code_senden("a1-autor-1", "task.reminder.followup", "V-2"))
        self.assertEqual((auftrag["decke"], auftrag["weckt"]), ("ask", True))
        self.assertTrue(erinnerung["weckt"], "Decke auto weckte schon immer")
        self.assertNotIn("weg", auftrag)
        self.assertEqual(self.geweckt("a1-autor-1"), [",".join(sorted((auftrag["id"], erinnerung["id"])))])
        m = kern.modell()
        self.assertEqual(bus.auftrag_im_team("a1-po", "a1-autor-1", m), "A1")
        self.assertEqual(bus.weckt_im_team("a1-po", "a1-autor-1", self.CODE, m), "A1")
        with kern.lesen() as db:
            self.assertEqual(bus.von_oben_wecken(db, "a1-autor-1", ("auto",), m), ([auftrag["id"]], []))
        eintraege = [e for e in self.kette() if e["art"] == "bus.code_senden" and isinstance(e.get("daten"), dict) and e["daten"].get("id") == auftrag["id"]]
        self.assertIn(("DECIDED", "A1"), [(e["ergebnis"], e["daten"].get("team")) for e in eintraege])
        self.assertNotIn("einheit", eintraege[-1]["daten"])

    def test_s165b_k1b_info_des_t_po_weckt_nicht_und_nennt_den_auftrags_code(self):
        self.vorgaenge()
        with self.als("a1-po"):
            info = self.ok(bus.code_senden("a1-autor-1", "info.share", "V-1"))
            hinweis = self.ok(bus.code_senden("a1-autor-1", "info.system.notice", "V-2"))
        for daten in (info, hinweis):
            with self.subTest(id=daten["id"]):
                self.assertFalse(daten["weckt"])
                self.assertEqual(daten["weg"], bus.WEG_AUFTRAG_TEAM)
        self.assertIn(self.CODE, bus.WEG_AUFTRAG_TEAM)
        self.assertIn(self.CODE, kern.modell()["codes"], "der genannte Code steht im Katalog, nichts erfunden")
        self.assertEqual(self.geweckt("a1-autor-1"), [])
        self.assertIsNone(bus.weckt_im_team("a1-po", "a1-autor-1", "info.share", kern.modell()))
        with self.als("a1-autor-1"):
            self.assertEqual({n["id"] for n in self.ok(bus.eingang())["nachrichten"]}, {info["id"], hinweis["id"]}, "zugestellt wird beides")

    def test_s165b_k1b_negativ_nur_der_t_po_und_nur_an_t_ut_des_eigenen_teams(self):
        """Negativ: Von T-AM, einem anderen T-UT, dem E-PO und dem T-PO eines fremden Teams an den T-UT, und vom T-PO an seinen T-AM, geht der Auftrags-Code
        zu, weckt aber nicht und nennt keinen `weg`; dann weckt ihn der T-PO seines Teams."""
        self.vorgaenge()
        faelle = [("a1-teamcoach", "a1-autor-1"), ("a1-autor-2", "a1-autor-1"), ("einheit-a-po", "a1-autor-1"), ("q1-po", "a1-autor-1"),
                  ("a1-po", "a1-teamcoach")]
        for von, an in faelle:
            with self.subTest(von=von, an=an), self.als(von):
                daten = self.ok(bus.code_senden(an, self.CODE, "V-1"))
                self.assertFalse(daten["weckt"])
                self.assertNotIn("weg", daten)
                self.assertIsNone(bus.auftrag_im_team(von, an, kern.modell()))
        for agent in ("a1-autor-1", "a1-teamcoach"):
            self.assertEqual(self.geweckt(agent), [], agent)
        with self.als("a1-po"):
            daten = self.ok(bus.code_senden("a1-autor-1", self.CODE, "V-1"))
        self.assertEqual(self.geweckt("a1-autor-1"), [daten["id"]])


class S165cNegativImModell(FirmaTest):
    """O165c (k5, Befund O165r low): Die Negativfälle aus dem Test von O165 (dort gegen `auftrag_an` über `code_senden`, das jedem außer dem E-PO an den T-PO
    seiner Einheit verweigert wurde) sind auf den neuen Weg übertragen: Stab, Architekt, E-AM, T-AM, T-UT, der E-PO einer fremden Einheit und der T-PO eines
    fremden Teams senden den Auftrags-Code an den T-PO, ebenso Stab, Architekt, E-PO, T-AM, ein anderer T-UT und ein fremder T-PO an den T-UT. Er geht zu, weckt
    aber nicht, die Antwort sagt `weckt: false`, und der Nachweis nennt weder Einheit noch Team. Fehlte die Sperre (die Hierarchie aus dem Modell), wäre
    jeder Fall rot; das zeigt die Gegenprobe mit einer Hierarchie, die jedem die Einheit gibt. Am Stand O165b rot: `bus.wird_geweckt` gab es nicht, und die
    Antwort meldete für eine gebremste oder zurückgehaltene Nachricht trotzdem `weckt: true`."""

    geweckt = AuftragAn.geweckt
    CODE = "task.deliverable.request"
    AN_T_PO = ("stabs-agent", "unternehmensarchitekt", "einheit-a-teamcoach", "a1-teamcoach", "a1-autor-1", "einheit-q-po", "q1-po")
    AN_T_UT = ("stabs-agent", "unternehmensarchitekt", "einheit-a-po", "a1-teamcoach", "a1-autor-2", "q1-po")

    def nachweis(self, kennung):
        return [e for e in self.kette() if e["art"] == "bus.code_senden" and (e.get("daten") or {}).get("id") == kennung][-1]["daten"]

    def pruefen(self, von, an):
        with self.als(von):
            daten = self.ok(bus.code_senden(an, self.CODE, "V-1"))
        self.assertFalse(daten["weckt"])
        self.assertNotIn("einheit", self.nachweis(daten["id"]))
        self.assertNotIn("team", self.nachweis(daten["id"]))
        with kern.lesen() as db:
            self.assertFalse(bus.wird_geweckt(db, daten["id"], kern.modell()))
        with self.als(an):
            self.assertIn(daten["id"], [n["id"] for n in self.ok(bus.eingang())["nachrichten"]], "zugestellt wird sie")
        return daten["id"]

    def test_s165c_k5_negativ_nur_der_e_po_der_eigenen_einheit_weckt_den_t_po(self):
        self.vorgaenge()
        for von in self.AN_T_PO:
            with self.subTest(von=von):
                self.pruefen(von, "a1-po")
        self.assertEqual(self.geweckt("a1-po"), [])
        with self.als("einheit-a-po"):
            daten = self.ok(bus.code_senden("a1-po", self.CODE, "V-2"))
        self.assertTrue(daten["weckt"])
        self.assertEqual(self.geweckt("a1-po"), [daten["id"]])
        self.assertEqual(self.nachweis(daten["id"])["einheit"], "A")

    def test_s165c_k5_negativ_nur_der_t_po_des_eigenen_teams_weckt_den_t_ut(self):
        self.vorgaenge()
        for von in self.AN_T_UT:
            with self.subTest(von=von):
                self.pruefen(von, "a1-autor-1")
        self.assertEqual(self.geweckt("a1-autor-1"), [])
        with self.als("a1-po"):
            daten = self.ok(bus.code_senden("a1-autor-1", self.CODE, "V-2"))
        self.assertTrue(daten["weckt"])
        self.assertEqual(self.geweckt("a1-autor-1"), [daten["id"]])
        self.assertEqual(self.nachweis(daten["id"])["team"], "A1")

    def test_s165c_k5_gegenprobe_ohne_sperre_waeren_die_faelle_rot(self):
        """Gegenprobe: Gäbe die Hierarchie jedem Absender eine Einheit bzw. ein Team (die Sperre fehlte), weckte derselbe Code von Stab und T-UT; die
        Negativfälle oben schlügen dann fehl."""
        self.vorgaenge()
        with mock.patch.object(bus, "auftrag_von_oben", lambda von, an, m: "A"), mock.patch.object(bus, "auftrag_im_team", lambda von, an, m: "A1"):
            for von, an in (("stabs-agent", "a1-po"), ("a1-autor-2", "a1-autor-1")):
                with self.subTest(von=von), self.als(von):
                    daten = self.ok(bus.code_senden(an, self.CODE, "V-1"))
                    self.assertTrue(daten["weckt"])
                    with kern.lesen() as db:
                        self.assertTrue(bus.wird_geweckt(db, daten["id"], kern.modell()))


class S165dVorschlaegeZumVorgang(FirmaTest):
    """O165d (k2, Befund 1 der blinden Prüfung von O165c): `code_vorschlaege` schlägt keinen Code vor, den `code_senden` für diesen Absender, Empfänger und
    Vorgang danach verweigert, insbesondere keinen `info.*`-Code mit Decke auto, der an `info_ohne_weckruf` scheitert (E-PO an den T-PO zu einer Story seines
    Teams). Am Stand O165c rot: Dort stand info.share vorn im `vorschlag`, und `code_senden` verweigerte es danach mit `info_ohne_weckruf`."""

    story_in_arbeit = InfoMitAuftrag.story_in_arbeit

    def setUp(self):
        super().setUp()
        self.vorgaenge()
        kern.konfiguration_setzen(bus_schleife_max=1000)  # jeder Vorschlag wird gesendet; die Schleifengrenze soll den Test nicht begrenzen

    def vorschlag(self, von, an, vorgang, code="info"):
        with self.als(von):
            return self.nein(bus.code_senden(an, code, vorgang), "code_unbekannt")["daten"]["vorschlag"]

    def alle_gehen(self, von, an, vorgang, vorschlag):
        for code in vorschlag:
            with self.subTest(von=von, code=code), self.als(von):
                self.ok(bus.code_senden(an, code, vorgang))

    def test_s165d_k2_e_po_an_t_po_zur_story_ohne_info_ohne_weckruf(self):
        story = self.story_in_arbeit()
        m = kern.modell()
        vorschlag = self.vorschlag("einheit-a-po", "a1-po", story)
        self.assertTrue(vorschlag, "es bleibt ein Vorschlag (etwa info.request.clarification mit Decke ask)")
        self.assertNotIn("info.share", vorschlag)
        for code in vorschlag:
            self.assertNotEqual((m["codes"][code] or {}).get("decke"), "auto", code)
        with kern.lesen() as db:
            self.assertEqual(bus.code_vorschlaege("info", m, "einheit-a-po", "a1-po", db, vorgang=story), vorschlag)
        self.alle_gehen("einheit-a-po", "a1-po", story, vorschlag)
        for von in ("stabs-agent", "einheit-a-teamcoach", "unternehmensarchitekt"):
            with self.subTest(von=von):
                self.assertNotIn("info.share", self.vorschlag(von, "a1-po", story))

    def test_s165d_k2_negativ_der_nicht_vorgeschlagene_code_wird_verweigert(self):
        """Negativ: Was fehlt, verweigert `code_senden` wirklich mit `info_ohne_weckruf`; ohne Vorgang ist der Vorschlag wie in O165c (mit info.share)."""
        story = self.story_in_arbeit()
        m = kern.modell()
        weg = [c for c in bus.code_vorschlaege("info", m, "einheit-a-po", "a1-po") if c not in self.vorschlag("einheit-a-po", "a1-po", story)]
        self.assertIn("info.share", weg)
        for code in weg:
            with self.subTest(code=code), self.als("einheit-a-po"):
                self.nein(bus.code_senden("a1-po", code, story), "info_ohne_weckruf")

    def test_s165d_k2_gegenprobe_ohne_auftragscharakter_bleibt_info_share(self):
        """Gegenprobe: Wo `info_ohne_weckruf` nicht greift (anderer Vorgang, T-UT als Absender, T-AM als Empfänger), bleibt info.share vorn, und jeder
        Vorschlag geht."""
        story = self.story_in_arbeit()
        for von, an, vorgang in (("einheit-a-po", "a1-po", "V-1"), ("a1-autor-1", "a1-po", story), ("einheit-a-po", "a1-teamcoach", story)):
            with self.subTest(von=von, an=an, vorgang=vorgang):
                vorschlag = self.vorschlag(von, an, vorgang)
                self.assertEqual(vorschlag[0], "info.share")
                with kern.lesen() as db:
                    self.assertEqual(bus.code_vorschlaege("info", kern.modell(), von, an, db, vorgang=vorgang), vorschlag)
                self.alle_gehen(von, an, vorgang, vorschlag)
