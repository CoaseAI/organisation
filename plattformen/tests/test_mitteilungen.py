"""0.15.0, Baustein a (A1): Mitteilungen ohne Handlungsbedarf wecken nicht. Die Plattform schließt sie beim Schreiben mit info.cc.awareness (`bus.mitteilung`):
die Einladung zur Sitzung, das Protokoll einer Sitzung mit Planung und den Bescheid „erteilt“ der Arten in `freigabe.ERTEILT_OHNE_WECKEN`. Für jede dieser Arten
belegt ein Test, dass der Takt die Arbeit danach aus dem Zustand fortsetzt. Alles andere weckt weiter (Gegenproben)."""
import falsches_claude
from test_launcher import LauferTest

import bus
import controlling
import freigabe
import kern
import planung
import sitzung
import takt

TEXTE = dict(was="Was", warum="Warum", risiko="R1", rollback="Zurück", nachweis="Beleg")


class MitteilungTest(LauferTest):
    def setUp(self):
        super().setUp()
        self.budget()
        self.budget(einheit="pruefzelle")
        self.budget(einheit="stabs")

    def nachrichten(self, vorgang, code=None):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT * FROM nachrichten WHERE vorgang = ? AND (? IS NULL OR code = ?) ORDER BY rowid", (vorgang, code, code))]

    def eingang_fuer(self, *agenten):
        return sorted(a["agent"] for a in takt.faellige_arbeit()[0] if a["art"] == "eingang" and a["agent"] in agenten)

    def geschlossen(self, nachrichten):
        return {(n["status"], n["erledigt_code"]) for n in nachrichten} == {("erledigt", bus.MITWISSEN)}


class Einladung(MitteilungTest):
    def test_einladung_weckt_nicht(self):
        with self.als("a1-po"):
            termin = self.ok(bus.termin_anfragen(["a1-teamcoach", "a1-autor-1"], "Schnittstelle klären"))["id"]
        einladungen = self.nachrichten(termin, "meeting.schedule.internal")
        self.assertEqual(sorted(n["an"] for n in einladungen), ["a1-autor-1", "a1-teamcoach"])
        self.assertTrue(self.geschlossen(einladungen))
        self.assertEqual(self.eingang_fuer("a1-teamcoach", "a1-autor-1"), [])
        nachweise = [e for e in self.kette() if e["art"] == "bus.mitteilung"]
        self.assertEqual(sorted((e["daten"]["an"], e["daten"]["code"], e["daten"]["abschluss"]) for e in nachweise),
                         [("a1-autor-1", "meeting.schedule.internal", bus.MITWISSEN), ("a1-teamcoach", "meeting.schedule.internal", bus.MITWISSEN)])
        self.assertIn(("sitzung", termin), [(a["art"], a["gegenstand"]) for a in takt.faellige_arbeit()[0]], "der Takt führt die Sitzung trotzdem durch")

    def test_agenten_nachricht_weckt_weiter(self):
        with kern.transaktion() as db:
            bus.systemnachricht(db, "a1-po", "a1-autor-1", "delegate.task.done", "v1", "Bitte ansehen")
        self.assertEqual(self.eingang_fuer("a1-autor-1"), ["a1-autor-1"])


class Protokoll(MitteilungTest):
    def test_mit_planung_weckt_nicht_der_t_po_wird_ueber_die_planung_geweckt(self):
        story = self.story_bereit(freigeben=False)
        p = self.planung_von(story)["id"]
        with self.als("a1-po"):
            termin = self.ok(bus.termin_anfragen(["a1-teamcoach", "a1-autor-1"], "Schätzrunde", planung=p, runden=1))["id"]
        vorher = {a["agent"]: a["zustand"] for a in takt.faellige_arbeit()[0] if a["art"] == "planung_team"}
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, result="Bin dagegen."))
        self.assertEqual(self.ok(sitzung.durchfuehren(termin))["ende"], "limit")
        protokolle = self.nachrichten(termin, "info.share")
        self.assertEqual(sorted(n["an"] for n in protokolle), ["a1-autor-1", "a1-po", "a1-teamcoach"])
        self.assertTrue(self.geschlossen(protokolle))
        self.assertEqual(self.eingang_fuer("a1-po", "a1-teamcoach", "a1-autor-1"), [])
        nachher = {a["agent"]: a["zustand"] for a in takt.faellige_arbeit()[0] if a["art"] == "planung_team"}
        self.assertIn("a1-po", nachher, "Weckweg aus dem Zustand: Die Planung des Teams ist wieder fällig")
        self.assertNotEqual(nachher["a1-po"], vorher.get("a1-po"), "mit neuem Zustand, also ein neuer Versuch")
        self.assertIn(("planung_team", "a1-po"), [(g["art"], g["agent"]) for g in self.ok(takt.einmal())["gestartet"]])

    def test_ohne_planung_weckt_weiter(self):
        with self.als("a1-po"):
            termin = self.ok(bus.termin_anfragen(["a1-teamcoach", "a1-autor-1"], "Schnittstelle klären", runden=1))["id"]
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, result="Bin dagegen."))
        self.ok(sitzung.durchfuehren(termin))
        protokolle = self.nachrichten(termin, bus.AUFTRAG)  # S-419 (R-5): `info.*` weckt nicht
        self.assertEqual({n["status"] for n in protokolle}, {"offen"})
        self.assertEqual(self.eingang_fuer("a1-po", "a1-teamcoach", "a1-autor-1"), ["a1-autor-1", "a1-po", "a1-teamcoach"])


class Bescheid(MitteilungTest):
    def anfragen(self, art, gegenstand, agent="stabs-agent"):
        with self.als(agent):
            return self.ok(freigabe.freigabe_anfragen(art, f"{art} {gegenstand}", **{k: v for k, v in TEXTE.items() if k != "was"}, gegenstand=gegenstand))["id"]

    def bescheid(self, antrag):
        return [n for n in self.nachrichten(antrag) if n["von"].startswith("mensch:")]  # ohne Wecken info.system.notice, sonst auftrag_an (S-419)

    def test_arten_ohne_wecken(self):
        self.assertEqual(freigabe.ERTEILT_OHNE_WECKEN, ("planung", "budget"))
        self.assertLessEqual(set(freigabe.ERTEILT_OHNE_WECKEN), set(freigabe.ARTEN))

    def test_planung_erteilt_weckt_nicht_die_umsetzung_beginnt(self):
        """Weckweg aus dem Zustand: Mit der Freigabe beginnt die erste Etappe, die bereite Story geht an den T-UT."""
        story = self.story_bereit(freigeben=False)
        p = self.planung_von(story)["id"]
        self.teams_fertig(p)
        self.assertNotIn(("umsetzung", story), [(a["art"], a["gegenstand"]) for a in takt.faellige_arbeit()[0]])
        antrag = self.anfragen("planung", {"planung": p})
        with self.als(None):
            self.ok(freigabe.erteilen(antrag, "gruender"))
        self.assertTrue(self.geschlossen(self.bescheid(antrag)))
        self.assertEqual(self.eingang_fuer("stabs-agent"), [])
        self.assertIn(("umsetzung", "a1-autor-1", story), [(g["art"], g["agent"], g["gegenstand"]) for g in self.ok(takt.einmal())["gestartet"]])

    def test_budget_erteilt_weckt_nicht_die_wartende_arbeit_startet(self):
        """Weckweg aus dem Zustand: Arbeit, die am Budget stand (`takt._hindernis`), startet nach der Erteilung im nächsten Durchgang."""
        story = self.story_bereit()
        self.budget(betrag=0)
        self.assertIn({"gegenstand": story, "agent": "a1-autor-1", "grund": "budget"},
                      [{k: u.get(k) for k in ("gegenstand", "agent", "grund")} for u in self.ok(takt.einmal())["uebersprungen"]])
        with kern.transaktion() as db:  # die Budgetmeldung an den Stab weckt nicht (S-419); hier ist sie gelesen
            db.execute("UPDATE nachrichten SET status = 'erledigt', erledigt_code = 'info.share' WHERE an = 'stabs-agent'")
        antrag = self.anfragen("budget", {"ebene": "einheit", "id": "A", "topf": "betrieb", "betrag": 10})
        with self.als(None):
            self.ok(freigabe.erteilen(antrag, "gruender"))
        self.assertTrue(self.geschlossen(self.bescheid(antrag)))
        self.assertEqual(self.eingang_fuer("stabs-agent"), [])
        self.assertIn(("umsetzung", story), [(g["art"], g["gegenstand"]) for g in self.ok(takt.einmal())["gestartet"]])

    def test_abgelehnt_und_umkehr_wecken(self):
        antrag = self.anfragen("budget", {"ebene": "einheit", "id": "A", "topf": "betrieb", "betrag": 10})
        with self.als(None):
            self.ok(freigabe.ablehnen(antrag, "sparring", "zu hoch"))
        self.assertEqual([n["status"] for n in self.bescheid(antrag)], ["offen"], "abgelehnt weckt")
        with kern.transaktion() as db:
            db.execute("UPDATE nachrichten SET status = 'erledigt', erledigt_code = 'info.share' WHERE vorgang = ?", (antrag,))
        with self.als(None):
            self.ok(freigabe.erteilen(antrag, "gruender"))  # N14: Gruender entscheidet nach dem Sparring anders
        self.assertEqual([n["status"] for n in self.bescheid(antrag)], ["erledigt", "offen"], "eine Umkehr weckt, der Antragsteller rechnet mit dem Nein")

    def test_andere_arten_wecken_weiter(self):
        for art, gegenstand, agent in (("aktion", {"frei": "Probe"}, "a1-po"), ("regel", {"regel": "Probe", "gilt_fuer": "A1"}, "stabs-agent"),
                                       ("rahmen", {}, "stabs-agent"), ("kosten", {"eur_je_usd": 0.9}, "stabs-agent")):
            with self.subTest(art=art):
                antrag = self.anfragen(art, gegenstand, agent)
                with self.als(None):
                    self.ok(freigabe.erteilen(antrag, "gruender"))
                self.assertEqual([(n["an"], n["status"], n["decke"]) for n in self.bescheid(antrag)], [(agent, "offen", "auto")])
                self.assertIn(agent, self.eingang_fuer(agent))
