"""S-456 (Z-38 A-k8, Feature F-168; Träger R-37, R-5 Teil, C-13, C-17, k8-Vorwarnung, k8-100, k8-anhalten, MP-c-R37): Zielmittelregel 2.

Vorwarnung (80 %) und Eskalation (100 %) in den Eingang des Architekten, je Topf (Tagesdeckel einschließlich steuerung, Wochenbudget je Einheit, Zielmittel je
Ziel) mit Prognose; das Verb `ziel anhalten`/`ziel fortsetzen` und das automatische Anhalten nach G-35. Je Teilaussage ein Pflichttest, dazu die Negativtests.
Pflichttests k8-Vorwarnung, k8-100, k8-anhalten. Dateiname test_[k-z]* → Suite org-plattform-2."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import falsches_claude
from hilfe import FirmaTest
from test_launcher import LauferTest
from test_handlung_weg import architekt
from test_zielmittelregel import Basis as ZmBasis

import controlling
import kern
import launcher
import takt


def _kosten(usd):
    return dict(falsches_claude.ERFOLG, total_cost_usd=usd, modelUsage={"claude-haiku-5-5": {"costUSD": usd}})


class Prognose(FirmaTest):
    """A5 (k8-Vorwarnung): der Erschöpfungszeitpunkt linear aus dem Verbrauch der letzten 24 h, ISO-8601 UTC; ohne Verbrauch „keine Prognose“.
    FirmaTest (Reparatur): Die Schätzung liest laufzeit/konfiguration.json der Firma; ohne COASE_HOME verweigert kern richtig `kein_coase_home`."""

    def test_ohne_verbrauch_keine_prognose(self):
        jetzt = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
        self.assertEqual(controlling.budget_prognose(5, 0, jetzt), "keine Prognose")

    def test_schaetzung_fehlt_ist_null(self):
        """A4: ohne Feld `laufkosten_je_art` (ausgeliefert leer) und ohne passende Art ist die Schätzung 0."""
        self.assertEqual(controlling.laufkosten_schaetzung("auftrag"), 0.0)
        kern.konfiguration_setzen(laufkosten_je_art={"umsetzung": 0.5})  # Feld gesetzt, aber ohne die Art
        self.assertEqual(controlling.laufkosten_schaetzung("auftrag"), 0.0)
        self.assertEqual(controlling.laufkosten_schaetzung("umsetzung"), 0.5)


class Vorwarnung(LauferTest):
    """k8-Vorwarnung, k8-100 (A2–A6): Vorwarnung und Eskalation an den Architekten, mit Prognose, Wert-Hash, Reihenfolge und Einmal-Regel."""

    def setUp(self):
        super().setUp()
        self.uhr = datetime(2026, 5, 1, 12, 0, tzinfo=timezone.utc)
        patcher = mock.patch.object(kern, "jetzt", lambda: self.uhr)
        patcher.start()
        self.addCleanup(patcher.stop)

    def nachrichten(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute(
                "SELECT von, an, code, vorgang, inhalt FROM nachrichten WHERE an = 'unternehmensarchitekt' AND vorgang LIKE 'budget:%' ORDER BY rowid")]

    def test_prognose_sollwert(self):
        """A5: Rest 10 USD, Verbrauch 24 USD in 24 h, Uhr 2026-01-01T00:00:00Z → 2026-01-01T10:00:00Z."""
        jetzt = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
        self.assertEqual(controlling.budget_prognose(10, 24, jetzt), "2026-01-01T10:00:00Z")

    def test_t82_vorwarnung_80_mit_prognose(self):
        """T-82: Ab 80 % eine Vorwarnung mit Prognose in den Eingang des Architekten (info.system.notice), nicht an den Stab."""
        self.budget(1.0)  # Einheit A, Topf betrieb, 1,00 EUR
        self.claude.verhalten(json=_kosten(0.9))
        self.ok(launcher.lauf("a1-autor-1", "a"))  # vorher 0 EUR: keine Vorwarnung
        self.assertEqual(self.nachrichten(), [])
        self.claude.verhalten(json=_kosten(0.001))
        self.ok(launcher.lauf("a1-autor-1", "b"))  # vorher 0,90 USD ≈ 82,8 % von 1,00 EUR
        msgs = self.nachrichten()
        self.assertEqual(len(msgs), 1, msgs)
        self.assertEqual((msgs[0]["von"], msgs[0]["an"], msgs[0]["code"]), ("launcher", "unternehmensarchitekt", "info.system.notice"))
        self.assertTrue(msgs[0]["vorgang"].startswith("budget:A:betrieb:80:"), msgs[0]["vorgang"])
        self.assertIn("Prognose Erschöpfung", msgs[0]["inhalt"])
        self.assertNotIn("keine Prognose", msgs[0]["inhalt"])
        with kern.lesen() as db:  # nicht an den Stab (T-47, ab S-456 der Architekt)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nachrichten WHERE an = 'stabs-agent' AND vorgang LIKE 'budget:%'").fetchone()[0], 0)

    def test_vorwarnung_vor_erstem_gesperrten_lauf_steuerung(self):
        """A3, A6: Auch der Tagesdeckel steuerung wird gewarnt; die Meldung kommt vor dem ersten wegen 100 % gesperrten Lauf."""
        self.lauf_buchen("s-vor", agent="stabs-agent", topf="steuerung", kosten=5.1)  # über dem Deckel 5 USD/Tag
        self.nein(launcher.lauf("stabs-agent", "x"), "budget")
        msgs = self.nachrichten()
        self.assertEqual([m["code"] for m in msgs], ["info.system.notice", "escalation.raise"], msgs)
        self.assertTrue(all(m["vorgang"].startswith("budget:steuerung:steuerung:") for m in msgs), msgs)

    def test_doppelschwelle_reihenfolge(self):
        """A6: Springt eine Buchung (hier die geschätzten Laufkosten) von unter 80 % auf über 100 %, gilt Vorwarnung, dann Eskalation."""
        self.budget(1.0)
        kern.konfiguration_setzen(laufkosten_je_art={"auftrag": 2.0})  # Schätzung injiziert
        self.ok(launcher.lauf("a1-autor-1", "a", art="auftrag"))
        msgs = self.nachrichten()
        self.assertEqual([m["code"] for m in msgs], ["info.system.notice", "escalation.raise"], msgs)
        self.assertTrue(msgs[0]["vorgang"].endswith(":80:" + self.uhr.date().isoformat()))
        self.assertTrue(msgs[1]["vorgang"].endswith(":100:" + self.uhr.date().isoformat()))

    def test_k8_100_eskalation_vor_abbruch_l5044(self):
        """k8-100 (A2, Ablauf L-5044): Das Erreichen von 100 % eskaliert an den Architekten (escalation.raise), vor dem ersten abgewiesenen Lauf."""
        self.budget(1.0)
        self.lauf_buchen("ueber", kosten=1.2)  # 1,20 USD über dem Topf von 1,00 EUR
        self.nein(launcher.lauf("a1-autor-1", "x"), "budget")
        msgs = self.nachrichten()
        self.assertTrue(any(m["code"] == "escalation.raise" and ":100:" in m["vorgang"] for m in msgs), msgs)

    def test_periode_ohne_80_keine_nachricht(self):
        """Negativtest: Periode ohne 80 % → 0 Nachrichten."""
        self.budget(1.0)
        self.claude.verhalten(json=_kosten(0.1))
        self.ok(launcher.lauf("a1-autor-1", "a"))
        self.ok(launcher.lauf("a1-autor-1", "b"))  # vorher 0,10 USD ≈ 9 %
        self.assertEqual(self.nachrichten(), [])

    def test_s1034_weigerung_budget_traegt_topf_ebene_und_reserviert_in_der_kette(self):
        """S-1034 (Z-41 K16): Die REFUSED-Zeile launcher.lauf mit grund budget nennt Topf, Ebene und reserviert; steuerung heißt ebene tag, ein Topf einer Einheit topf."""
        self.lauf_buchen("s-kette", agent="stabs-agent", topf="steuerung", kosten=5.1)  # über dem Deckel 5 USD/Tag
        self.nein(launcher.lauf("stabs-agent", "x"), "budget")
        zeile = self.letzter("launcher.lauf")
        self.assertEqual(zeile["ergebnis"], "REFUSED", zeile)
        self.assertEqual((zeile["daten"]["grund"], zeile["daten"]["topf"], zeile["daten"]["ebene"], zeile["daten"]["reserviert"]), ("budget", "steuerung", "tag", False))
        self.budget(1.0)
        self.lauf_buchen("ueber-kette", kosten=1.2)
        self.nein(launcher.lauf("a1-autor-1", "x"), "budget")
        zeile = self.letzter("launcher.lauf")
        self.assertEqual((zeile["daten"]["topf"], zeile["daten"]["ebene"], zeile["daten"]["reserviert"]), ("betrieb", "topf", False), zeile)

    def test_doppelte_buchung_ueber_80_keine_zweite_nachricht(self):
        """Negativtest: zweite Buchung über 80 % am selben UTC-Tag bei unverändertem Wert → keine zweite Nachricht (Einmal-Regel, VZ-5)."""
        self.budget(1.0)
        self.claude.verhalten(json=_kosten(0.9))
        self.ok(launcher.lauf("a1-autor-1", "a"))
        self.claude.verhalten(json=_kosten(0.001))
        self.ok(launcher.lauf("a1-autor-1", "b"))
        self.ok(launcher.lauf("a1-autor-1", "c"))
        self.assertEqual(len(self.nachrichten()), 1)

    def test_wertaenderung_genau_eine_weitere(self):
        """Nach einer Wertänderung (neuer Topfbetrag) kommt höchstens eine weitere Meldung; die Marke trägt den Wert-Hash."""
        self.budget(1.0)
        self.claude.verhalten(json=_kosten(0.9))
        self.ok(launcher.lauf("a1-autor-1", "a"))
        self.claude.verhalten(json=_kosten(0.001))
        self.ok(launcher.lauf("a1-autor-1", "b"))
        self.assertEqual(len(self.nachrichten()), 1)
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "betrieb", 0.95))  # Wert geändert, weiter über 80 %, unter 100 %
        self.ok(launcher.lauf("a1-autor-1", "c"))  # neuer Wert-Hash -> genau eine weitere Meldung
        self.assertEqual(len(self.nachrichten()), 2)


class Schalter(FirmaTest):
    """A7, Entscheidung des Gründers 03.12. (jetzt bauen, ausgeliefert aus): der Schalter des Architektenrechts; „aus bleibt aus“ und kein Agentenweg."""

    def test_s456_schalter_ausgeliefert_aus(self):
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM ziel_anhalten_schalter").fetchone()[0], 0)
            self.assertFalse(controlling.ziel_anhalten_schalter_an(db))

    def test_s456_aus_bleibt_aus_architekt_verweigert(self):
        """Mit dem ausgelieferten Stand ist die Befugnis des Architekten nicht erreichbar (ziel_anhalten_aus)."""
        ziel = self.ziel_bereit()
        with kern.im_kontext(architekt("chat")):
            self.nein(controlling.ziel_anhalten_architekt(ziel, "Grund", True), "ziel_anhalten_aus")
        with kern.lesen() as db:
            self.assertFalse(controlling.ziel_angehalten(db, ziel))

    def test_s456_kein_agentenweg_setzt_den_schalter(self):
        for art in ("chat", "dauerauftrag", "vollmacht"):
            with kern.im_kontext(architekt(art)):
                self.nein(controlling.ziel_anhalten_einschalten_mensch("gruender", "g"), "nur_gruender_terminal")
        with self.als_sitzung("stabs-agent"), mock.patch.dict(__import__("os").environ, {"COASE_SITZUNG": "s-1"}):
            self.nein(controlling.ziel_anhalten_einschalten_mensch("gruender", "g"), "nur_gruender_terminal")
        for agent in ("stabs-agent", "unternehmensarchitekt", "a1-po"):
            with self.als(agent):
                self.nein(controlling.ziel_anhalten_einschalten_mensch("gruender", "g"), "nur_gruender_terminal")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM ziel_anhalten_schalter").fetchone()[0], 0)

    def test_s456_gruender_schaltet_ein_und_aus(self):
        with self.als(None):
            self.ok(controlling.ziel_anhalten_einschalten_mensch("gruender", "Testkatalog bestanden"))
        with kern.lesen() as db:
            self.assertTrue(controlling.ziel_anhalten_schalter_an(db))
        with self.als(None):
            self.ok(controlling.ziel_anhalten_ausschalten_mensch("gruender", "Befund"))
        with kern.lesen() as db:
            self.assertFalse(controlling.ziel_anhalten_schalter_an(db))

    def test_s456_ohne_grund_verweigert(self):
        with self.als(None):
            for grund in ("", "  "):
                self.nein(controlling.ziel_anhalten_einschalten_mensch("gruender", grund), "pflichtfeld_leer:grund")


class ZielAnhalten(ZmBasis):
    """k8-anhalten (A7, A8, C-17): der Wartegrund `angehalten` je Ziel, der Gründer und der Architekt, das automatische Anhalten nach G-35 und der Widerruf."""

    def test_gruender_haelt_an_und_fortsetzt(self):
        """A7: Der Gründer hält ein Ziel an und setzt es fort, nur im eigenen Terminal, ohne Schalter."""
        with self.als(None):
            self.ok(controlling.ziel_anhalten_mensch("gruender", self.ziel, "Grund"))
        with kern.lesen() as db:
            self.assertTrue(controlling.ziel_angehalten(db, self.ziel))
        with self.als(None):
            self.ok(controlling.ziel_fortsetzen_mensch("gruender", self.ziel, "Grund"))
        with kern.lesen() as db:
            self.assertFalse(controlling.ziel_angehalten(db, self.ziel))

    def test_gruender_anhalten_nur_terminal(self):
        with self.als("stabs-agent"):
            self.nein(controlling.ziel_anhalten_mensch("gruender", self.ziel, "g"), "nur_mensch_im_eigenen_terminal")

    def test_angehaltenes_ziel_ohne_ziehung_und_meldung(self):
        """A7, C-17: Ein angehaltenes Ziel wird vom Takt nicht gezogen (Hindernis `angehalten` statt `zielbudget`) und erzeugt keine Budgetmeldung."""
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "betrieb", 10000))
        self.erschoepft(300)  # Zielmittel betrieb erschöpft: ohne Anhalten wäre das Hindernis `zielbudget`
        arbeit = {"art": "umsetzung", "agent": "a1-autor-1", "gegenstand": "S-901", "story": "S-901", "zustand": ""}
        self.assertEqual(takt._hindernis(arbeit, kern.modell()), "zielbudget")
        with self.als(None):
            self.ok(controlling.ziel_anhalten_mensch("gruender", self.ziel, "Test"))
        self.assertEqual(takt._hindernis(arbeit, kern.modell()), "angehalten")

    def test_g35_restbedarf_ueber_rest_haelt_an(self):
        """A8: Reicht der Rest nicht (Restbedarf > D − Verbrauch, `anhalten_noetig`), hält die Plattform das Ziel automatisch an."""
        self.schalter_fixture("G-35")
        self.erschoepft(390)  # Verbrauch 195,00 EUR, D − V = 5,00 < Restbedarf 6,00
        self.assertEqual(self.anwenden()["ergebnis"], "anhalten_noetig")
        with kern.lesen() as db:
            self.assertTrue(controlling.ziel_angehalten(db, self.ziel))

    def test_g35_restbedarf_gedeckt_kein_anhalten(self):
        """Negativtest: Restbedarf ≤ D − Verbrauch → Erhöhung, kein automatisches Anhalten."""
        self.schalter_fixture("G-35")
        self.erschoepft(300)  # D − V = 50,00 ≥ 6,00
        self.assertEqual(self.anwenden()["ergebnis"], "erhoeht")
        with kern.lesen() as db:
            self.assertFalse(controlling.ziel_angehalten(db, self.ziel))

    def test_g35_regel_aus_kein_anhalten(self):
        """Negativtest: ausgeschaltete Regel G-35 → kein automatisches Anhalten (die Story schaltet sie nicht ein)."""
        self.erschoepft(390)
        self.weigert("zielmittelregel_aus", self.anwenden)
        with kern.lesen() as db:
            self.assertFalse(controlling.ziel_angehalten(db, self.ziel))

    def test_widerruf_schalter_aus_verweigert(self):
        """k11-33 Nr. 17: Nach dem Ausschalten durch den Gründer verweigert `--als architekt ziel anhalten` (ziel_anhalten_aus)."""
        with self.als(None):
            self.ok(controlling.ziel_anhalten_einschalten_mensch("gruender", "Testkatalog"))
        with kern.im_kontext(architekt("chat")):
            self.ok(controlling.ziel_anhalten_architekt(self.ziel, "Grund", True))
        with kern.lesen() as db:
            self.assertTrue(controlling.ziel_angehalten(db, self.ziel))
        with self.als(None):
            self.ok(controlling.ziel_anhalten_ausschalten_mensch("gruender", "Befund"))
        with kern.im_kontext(architekt("chat")):
            self.nein(controlling.ziel_anhalten_architekt(self.ziel, "Grund", True), "ziel_anhalten_aus")

    def test_architekt_fortsetzt_mit_schalter(self):
        with self.als(None):
            self.ok(controlling.ziel_anhalten_mensch("gruender", self.ziel, "Grund"))
            self.ok(controlling.ziel_anhalten_einschalten_mensch("gruender", "Testkatalog"))
        with kern.im_kontext(architekt("chat")):
            self.ok(controlling.ziel_anhalten_architekt(self.ziel, "Grund", False))
        with kern.lesen() as db:
            self.assertFalse(controlling.ziel_angehalten(db, self.ziel))


# --- Nachbesserung S-456: Befunde der unabhängigen Prüfung (Befunddatei der Prüfung) ------------------------------------------------------------------------------

MELDEVORGAENGE = "(vorgang LIKE 'budget:%' OR vorgang LIKE 'wochenbudget:%' OR vorgang LIKE 'zielmittel:%')"


def _meldungen_architekt():
    with kern.lesen() as db:
        return [dict(z) for z in db.execute(
            f"SELECT von, an, code, vorgang, inhalt FROM nachrichten WHERE an = 'unternehmensarchitekt' AND {MELDEVORGAENGE} ORDER BY rowid")]


def _lauf_in_laeufe(einheit, kosten, ende):
    """Ein beendeter Lauf der Einheit direkt in `laeufe` (wie test_wochenbudget.WochenTest): Daraus misst `controlling.wochenbudget_stand`."""
    ts = ende.isoformat(timespec="seconds")
    with kern.transaktion() as db:
        run = kern.neue_id(db, "L")
        db.execute("INSERT INTO laeufe (run, agent, instanz, modell, org_version, story, kette, ziel, topf, einheit, team, start, ende, dauer_ms, turns, "
                   "kosten_usd, is_error, permission_denials) VALUES (?, 'a1-autor-1', 'I', 'm', '', '', '', '', 'betrieb', ?, '', ?, ?, 1, 1, ?, 0, '[]')",
                   (run, einheit, ts, ts, kosten))


class BefundTakt(LauferTest):
    """Befund 1: Ein angehaltenes Ziel ist im Takt der erste Grund, vor Topf und Wochenbudget der Einheit; sonst kämen Budgetmeldung und Stab-Weckruf."""

    def _story_unter_ziel(self):
        import buchung
        story = self.story_bereit()
        with kern.lesen() as db:
            return story, buchung.ziel_von(db, story)

    def _gruende(self, daten, story):
        return [u["grund"] for u in daten["uebersprungen"] if u.get("gegenstand") == story]

    def _an_stab(self):
        with kern.lesen() as db:
            return [z["vorgang"] for z in db.execute("SELECT vorgang FROM nachrichten WHERE an = 'stabs-agent' AND "
                                                     "(vorgang LIKE 'budget:%' OR vorgang LIKE 'wochenbudget:%') ORDER BY rowid")]

    def test_s456_befund_1_angehalten_vor_topf_keine_budgetmeldung_an_den_stab(self):
        """Topf betrieb der Einheit A aufgebraucht, die Story unter dem angehaltenen Ziel: Grund `angehalten`, keine Budgetmeldung an den Stab.
        Am alten Stand lieferte `_hindernis` zuerst `budget`, und `_budget_stopps_melden` schrieb budget:A an den Stab."""
        story, ziel = self._story_unter_ziel()
        self.budget(1.0)
        self.lauf_buchen("erschoepft", kosten=5.0)  # 5 USD über 1,00 EUR
        with self.als(None):
            self.ok(controlling.ziel_anhalten_mensch("gruender", ziel, "Befund 1"))
        daten = self.ok(takt.einmal())
        self.assertEqual(self._gruende(daten, story), ["angehalten"], daten["uebersprungen"])
        self.assertEqual(self._an_stab(), [])
        with self.als(None):  # Gegenprobe: fortgesetzt ist es wieder der Topf, mit Meldung an den Stab
            self.ok(controlling.ziel_fortsetzen_mensch("gruender", ziel, "Befund 1"))
        daten = self.ok(takt.einmal())
        self.assertEqual(self._gruende(daten, story), ["budget"], daten["uebersprungen"])
        self.assertTrue(self._an_stab())

    def test_s456_befund_1_angehalten_vor_wochenbudget(self):
        """Wochenbudget der Einheit erreicht, die Story unter dem angehaltenen Ziel: `_hindernis` liefert `angehalten`, nicht `wochenbudget`."""
        story, ziel = self._story_unter_ziel()
        self.budget(1000)
        with self.als(None):
            self.ok(controlling.wochenbudget_setzen_mensch("gruender", "A", 1))
        _lauf_in_laeufe("A", 2.0, kern.jetzt())
        arbeit = {"art": "umsetzung", "agent": "a1-autor-1", "gegenstand": story, "story": story, "zustand": ""}
        self.assertEqual(takt._hindernis(arbeit, kern.modell()), "wochenbudget")
        with self.als(None):
            self.ok(controlling.ziel_anhalten_mensch("gruender", ziel, "Befund 1"))
        self.assertEqual(takt._hindernis(arbeit, kern.modell()), "angehalten")


class BefundVorwarnung(LauferTest):
    """Befunde 2 und 4 am Launcher: Eskalation vor jeder Weigerung (Reservierungen, Gleichstand) und die Vorwarnung des Wochenbudgets je Budgetwoche."""

    def setUp(self):
        super().setUp()
        self.uhr = datetime(2026, 5, 1, 12, 0, tzinfo=timezone.utc)  # Freitag, ISO-Woche 2026-W18
        patcher = mock.patch.object(kern, "jetzt", lambda: self.uhr)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_s456_befund_2_reservierung_eskaliert_vor_weigerung(self):
        """Plan 1,00 EUR, Ist 0,60 USD, ein paralleler Lauf hat über den Rest reserviert: Der Launcher weist mit `budget` ab, vorher kommen Vorwarnung und
        Eskalation an den Architekten. Am alten Stand zählte der Anteil die Reservierung nicht (≈ 55 %), es kam keine Meldung."""
        self.budget(1.0)
        self.lauf_buchen("teil", kosten=0.6)
        parallel = {"run": "parallel", "agent": "a1-autor-2", "einheit": "A", "topf": "betrieb", "max_usd": 0.6, "story": "", "ziel": ""}
        with mock.patch.object(launcher, "aktive_laeufe", lambda: [dict(parallel)]):
            self.nein(launcher.lauf("a1-autor-1", "x"), "budget")
        msgs = _meldungen_architekt()
        self.assertEqual([m["code"] for m in msgs], ["info.system.notice", "escalation.raise"], msgs)
        self.assertTrue(msgs[1]["vorgang"].startswith("budget:A:betrieb:100:"), msgs)

    def test_s456_befund_2_wochenbudget_gleichstand_eskaliert(self):
        """Wochenbudget 10 USD, Ist genau 10 USD: Der Launcher weist mit `wochenbudget` ab (erreicht ab Ist ≥ Plan), vorher kommt die Eskalation.
        Am alten Stand eskalierte erst ein Anteil über 1,0 (strikt), bei Gleichstand nur die Vorwarnung."""
        self.budget(1000)
        with self.als(None):
            self.ok(controlling.wochenbudget_setzen_mensch("gruender", "A", 10))
        _lauf_in_laeufe("A", 10.0, self.uhr)
        self.nein(launcher.lauf("a1-autor-1", "x"), "wochenbudget")
        msgs = [m for m in _meldungen_architekt() if m["vorgang"].startswith("wochenbudget:")]
        self.assertEqual([(m["code"], m["vorgang"]) for m in msgs],
                         [("info.system.notice", "wochenbudget:A:2026-W18:80"), ("escalation.raise", "wochenbudget:A:2026-W18:100")], msgs)

    def test_s456_befund_80_genau_erreicht_warnt(self):
        """k1 „erreicht ein Topf … 80 %“: Wochenbudget 10 USD, Ist genau 8,00 USD, Schätzung 0 → genau eine Vorwarnung wochenbudget:A:<Woche>:80 an den
        Architekten, keine Eskalation. Am alten Stand prüfte `controlling._vorwarn_ereignisse` 80 % strikt (> 0.8), bei Gleichstand kam keine Meldung."""
        self.budget(1000)
        with self.als(None):
            self.ok(controlling.wochenbudget_setzen_mensch("gruender", "A", 10))
        _lauf_in_laeufe("A", 8.0, self.uhr - timedelta(hours=1))
        self.ok(launcher.lauf("a1-autor-1", "a"))
        msgs = _meldungen_architekt()
        self.assertEqual([(m["an"], m["code"], m["vorgang"]) for m in msgs],
                         [("unternehmensarchitekt", "info.system.notice", "wochenbudget:A:2026-W18:80")], msgs)

    def test_s456_befund_4_wochenbudget_vorwarnung_je_budgetwoche(self):
        """Wochenbudget 10 USD, Ist 8,50 USD: genau eine Vorwarnung an den Architekten mit Prognose (ISO-8601 UTC); am Folgetag derselben Budgetwoche keine
        zweite; in der nächsten Woche zählt das Ist neu (keine Meldung bei 0), über 80 % kommt eine Meldung mit der neuen Woche."""
        self.budget(1000)
        with self.als(None):
            self.ok(controlling.wochenbudget_setzen_mensch("gruender", "A", 10))
        _lauf_in_laeufe("A", 8.5, self.uhr - timedelta(hours=1))
        self.ok(launcher.lauf("a1-autor-1", "a"))
        msgs = _meldungen_architekt()
        self.assertEqual([(m["von"], m["an"], m["code"], m["vorgang"]) for m in msgs],
                         [("launcher", "unternehmensarchitekt", "info.system.notice", "wochenbudget:A:2026-W18:80")], msgs)
        self.assertRegex(msgs[0]["inhalt"], r"Prognose Erschöpfung \d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nachrichten WHERE an = 'stabs-agent' AND vorgang LIKE 'wochenbudget:A:2026-W18:%'").fetchone()[0], 0)
        self.uhr = datetime(2026, 5, 2, 12, 0, tzinfo=timezone.utc)  # Samstag, dieselbe Budgetwoche, anderer UTC-Tag
        self.ok(launcher.lauf("a1-autor-1", "b"))
        self.assertEqual(len(_meldungen_architekt()), 1)
        self.uhr = datetime(2026, 5, 5, 12, 0, tzinfo=timezone.utc)  # Dienstag, ISO-Woche 2026-W19: das Ist beginnt neu
        self.ok(launcher.lauf("a1-autor-1", "c"))
        self.assertEqual(len(_meldungen_architekt()), 1)
        _lauf_in_laeufe("A", 8.5, self.uhr - timedelta(hours=1))
        self.ok(launcher.lauf("a1-autor-1", "d"))
        self.assertEqual([m["vorgang"] for m in _meldungen_architekt()], ["wochenbudget:A:2026-W18:80", "wochenbudget:A:2026-W19:80"])


class BefundZiel(ZmBasis):
    """Befunde 2, 3 und 4 an den Zielmitteln: Reservierungen im Ziel, keine Meldung für ein angehaltenes Ziel, die Vorwarnung je Ziel."""

    LAUF = {"agent": "a1-autor-1", "einheit": "A", "topf": "betrieb", "story": "S-901", "art": ""}

    def warnen(self, aktive=()):
        daten = kern.modell()["agents"]["a1-autor-1"]
        with mock.patch.object(launcher, "aktive_laeufe", lambda: [dict(a) for a in aktive]):
            launcher._budget_warnen(dict(self.LAUF), daten)
        return _meldungen_architekt()

    def test_s456_befund_2_reservierung_im_ziel_eskaliert(self):
        """Zielmittel 150 EUR (300 USD), Ist 150 USD, ein paralleler Lauf desselben Ziels hat 160 USD reserviert: frei im Ziel ≤ 0, also Weigerung `budget`
        (ebene ziel). Vorher eskaliert die Plattform an den Architekten. Am alten Stand: Anteil 50 %, keine Meldung."""
        self.ok(self.zielmittel_setzen(150))
        self.buchen(150)
        parallel = {"run": "parallel", "agent": "a1-autor-2", "einheit": "A", "topf": "betrieb", "max_usd": 160.0, "story": "S-902", "ziel": self.ziel}
        msgs = [m for m in self.warnen([parallel]) if m["vorgang"].startswith("zielmittel:")]
        self.assertEqual([m["code"] for m in msgs], ["info.system.notice", "escalation.raise"], msgs)
        self.assertTrue(msgs[1]["vorgang"].startswith(f"zielmittel:{self.ziel}:betrieb:100:"), msgs)

    def test_s456_befund_3_angehaltenes_ziel_null_budgetmeldungen(self):
        """k8-anhalten (C-17), trennscharf: Einheitentopf über 100 %, Zielmittel über 80 %, das Ziel angehalten: `budget_vorwarnungen` liefert nichts, und
        `_budget_warnen` schreibt 0 Nachrichten. Gegenprobe nach dem Fortsetzen: dieselbe Lage meldet. Ohne die Rückgabe für ein angehaltenes Ziel in
        `controlling.budget_vorwarnungen` ist dieser Test rot."""
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "betrieb", 100))  # 200 USD
        self.ok(self.zielmittel_setzen(150))  # 300 USD
        self.buchen(255)  # Einheit 127,5 %, Ziel 85 %
        with self.als(None):
            self.ok(controlling.ziel_anhalten_mensch("gruender", self.ziel, "Befund 3"))
        daten = kern.modell()["agents"]["a1-autor-1"]
        with kern.lesen() as db:
            self.assertEqual(controlling.budget_vorwarnungen(db, dict(self.LAUF), daten, 0.0, kern.jetzt()), [])
        self.assertEqual(self.warnen(), [])
        with self.als(None):
            self.ok(controlling.ziel_fortsetzen_mensch("gruender", self.ziel, "Befund 3"))
        vorgaenge = [m["vorgang"].split(":")[0] for m in self.warnen()]
        self.assertIn("budget", vorgaenge)
        self.assertIn("zielmittel", vorgaenge)

    def test_s456_befund_4_zielmittel_vorwarnung_je_ziel(self):
        """Zielmittel 150 EUR (300 USD), Ist 255 USD (85 %), gebucht vor zwei Tagen: Gemessen wird über das ganze Ziel, nicht je Tag, also eine Vorwarnung
        an den Architekten, mit „keine Prognose“ (kein Verbrauch in 24 h); am selben UTC-Tag keine zweite. Ohne den Zweig Zielmittel ist der Test rot."""
        self.ok(self.zielmittel_setzen(150))
        self.buchen(255)
        spaeter = kern.jetzt() + timedelta(days=2)
        with mock.patch.object(kern, "jetzt", lambda: spaeter):
            msgs = self.warnen()
            self.assertEqual([(m["von"], m["code"]) for m in msgs], [("launcher", "info.system.notice")], msgs)
            self.assertEqual(msgs[0]["vorgang"], f"zielmittel:{self.ziel}:betrieb:80:{spaeter.date().isoformat()}")
            self.assertIn("keine Prognose", msgs[0]["inhalt"])
            self.assertEqual(len(self.warnen()), 1)


# --- Nachbesserung S-456, zweite Prüfung (Befunddatei der Prüfung, Befunde 1 und 2) -------------------------------------------------------------------------------


class BefundNachbesserung2(ZmBasis):
    """Befund 1: Schalter an, der Architekt auf Dauerauftrag oder Vollmacht wird mit `nur_architekt_chat` (und der Art) abgewiesen, nur Chat trägt (A7).
    Befund 2: Die automatische Pause nach G-35 nennt den Schritt des Gründers zum Fortsetzen in Rückgabe und Antrag nach Zeile 5.4."""

    def _architekt_weigert(self, art, anhalten):
        with kern.im_kontext(architekt(art)):
            antwort = self.nein(controlling.ziel_anhalten_architekt(self.ziel, "Grund", anhalten), "nur_architekt_chat")
        self.assertEqual(antwort["daten"]["art"], art, antwort)
        self.assertEqual(antwort["daten"]["handlung"], "ziel.anhalten" if anhalten else "ziel.fortsetzen", antwort)

    def test_s456_befund_schalter_an_dauerauftrag_und_vollmacht_verweigert(self):
        """Am alten Stand grün im Code, aber ungesichert: Ein Lockern von `_architekt_mit_chat` (etwa Dauerauftrag zulassen) macht diesen Test rot."""
        with self.als(None):
            self.ok(controlling.ziel_anhalten_einschalten_mensch("gruender", "Testkatalog"))
        for art in ("dauerauftrag", "vollmacht"):
            with self.subTest(art=art, anhalten=True):
                self._architekt_weigert(art, True)
        with kern.lesen() as db:
            self.assertFalse(controlling.ziel_angehalten(db, self.ziel))
        with self.als(None):
            self.ok(controlling.ziel_anhalten_mensch("gruender", self.ziel, "Grund"))
        for art in ("dauerauftrag", "vollmacht"):
            with self.subTest(art=art, anhalten=False):
                self._architekt_weigert(art, False)
        with kern.lesen() as db:
            self.assertTrue(controlling.ziel_angehalten(db, self.ziel))
        with kern.im_kontext(architekt("chat")):  # Gegenprobe: dieselbe Lage über Chat geht
            self.ok(controlling.ziel_anhalten_architekt(self.ziel, "Grund", False))
        with kern.lesen() as db:
            self.assertFalse(controlling.ziel_angehalten(db, self.ziel))

    def test_s456_befund_g35_pause_nennt_fortsetzen_des_gruenders(self):
        """`anhalten_noetig` hält an und nennt in der Rückgabe (`fortsetzen`) und im Antrag (rollback) `./firma ziel fortsetzen <Z> … --mensch gruender`, denn die
        Erteilung des Antrags setzt das Ziel nicht fort. Am alten Stand fehlte der Schlüssel, und der Antrag sagte nur „Ablehnen; das Ziel anhalten.“"""
        self.schalter_fixture("G-35")
        self.erschoepft(390)  # D − V = 5,00 < Restbedarf 6,00
        ergebnis = self.anwenden()
        befehl_soll = f"./firma ziel fortsetzen {self.ziel} --grund … --mensch gruender"
        self.assertEqual((ergebnis["ergebnis"], ergebnis["fortsetzen"]), ("anhalten_noetig", befehl_soll))
        with kern.lesen() as db:
            self.assertTrue(controlling.ziel_angehalten(db, self.ziel))
            zeile = db.execute("SELECT rollback FROM freigaben WHERE id = ?", (ergebnis["antrag"],)).fetchone()
        self.assertIn(befehl_soll, zeile["rollback"])
        self.assertIn("Die Erteilung setzt es nicht fort", zeile["rollback"])


# --- Nachbesserung S-456, dritte Prüfung (Befunddatei der Prüfung, Befund 1: Lücke 2) ------------------------------------------------------------------------------


class BefundAngehaltenOhneWeigerungBudget(LauferTest):
    """Befund 1 (Lücke 2): Ein angehaltenes Ziel erzeugt keine Budgetmeldung (C-17), und jede Weigerung `budget` kommt erst nach der Eskalation (k8-100).
    Beides zugleich hält nur, wenn der Launcher einen Lauf unter einem angehaltenen Ziel gar nicht erst zur Budgetprüfung lässt: Weigerung `ziel_angehalten`
    vor Reservierung und Meldung. So gibt es keine Weigerung `budget` ohne vorherige Eskalation, und es bleibt bei 0 Budgetmeldungen."""

    def _story_unter_ziel(self):
        import buchung
        story = self.story_bereit()
        with kern.lesen() as db:
            return story, buchung.ziel_von(db, story)

    def test_s456_befund_1_angehaltenes_ziel_keine_weigerung_budget_ohne_eskalation(self):
        """Topf betrieb der Einheit A über 100 %, die Story unter dem angehaltenen Ziel: Der Launcher weist mit `ziel_angehalten` ab, nicht mit `budget`,
        startet kein claude und schreibt 0 Budgetmeldungen. Am alten Stand wies er mit `budget` ab, ohne vorher zu eskalieren (rot).
        Gegenprobe nach dem Fortsetzen: Weigerung `budget`, vorher die Eskalation an den Architekten."""
        story, ziel = self._story_unter_ziel()
        self.assertTrue(ziel)
        self.budget(1.0)
        self.lauf_buchen("erschoepft", kosten=5.0)  # 5 USD über 1,00 EUR
        with self.als(None):
            self.ok(controlling.ziel_anhalten_mensch("gruender", ziel, "Befund 1"))
        antwort = self.nein(launcher.lauf("a1-autor-1", "x", story=story), "ziel_angehalten")
        self.assertEqual(antwort["daten"]["ziel"], ziel, antwort)
        self.assertIn(f"./firma ziel fortsetzen {ziel}", antwort["daten"]["ersatz"], antwort)
        self.assertEqual(self.claude.aufrufe(), [])
        self.assertEqual(_meldungen_architekt(), [])
        with kern.lesen() as db:
            self.assertEqual(db.execute(f"SELECT COUNT(*) FROM nachrichten WHERE {MELDEVORGAENGE}").fetchone()[0], 0)
        with self.als(None):
            self.ok(controlling.ziel_fortsetzen_mensch("gruender", ziel, "Befund 1"))
        self.nein(launcher.lauf("a1-autor-1", "x", story=story), "budget")
        self.assertTrue(any(m["code"] == "escalation.raise" and m["vorgang"].startswith("budget:A:betrieb:100:") for m in _meldungen_architekt()),
                        _meldungen_architekt())

    def test_s456_befund_1_lauf_ohne_story_unberuehrt(self):
        """Negativtest: Ein Lauf ohne Story hat kein Ziel; das Anhalten eines Ziels ändert an ihm nichts (Weigerung `budget` mit Eskalation wie heute)."""
        _story, ziel = self._story_unter_ziel()
        self.budget(1.0)
        self.lauf_buchen("erschoepft", kosten=5.0)
        with self.als(None):
            self.ok(controlling.ziel_anhalten_mensch("gruender", ziel, "Befund 1"))
        self.nein(launcher.lauf("a1-autor-1", "x"), "budget")
        self.assertTrue(any(m["code"] == "escalation.raise" for m in _meldungen_architekt()), _meldungen_architekt())


if __name__ == "__main__":
    unittest.main()
