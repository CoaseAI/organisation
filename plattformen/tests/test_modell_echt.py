"""Prüft die Annahmen der Plattformen gegen das echte model/ des Repos. PyYAML nur hier, der Produktcode kommt ohne aus."""
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from hilfe import PLATTFORMEN_ORDNER, RAHMEN, FirmaTest, linter

import bus
import kern
import modell_abschnitte
import plattformschalter
import profile
import rahmen

try:
    import yaml
except ImportError:
    yaml = None

MODELL = PLATTFORMEN_ORDNER.parent / "model"


def _lade(pfad):
    return yaml.safe_load(Path(pfad).read_text(encoding="utf-8"))


def kompilieren():
    """Das Format, das bootstrap/erzeugen.py nach laufzeit/modell.json schreiben soll (SCHNITTSTELLEN.md)."""
    return {
        "organisation": _lade(MODELL / "organisation.yaml"),
        "codes": _lade(MODELL / "codes.yaml")["codes"],
        "agents": [_lade(p) for p in sorted((MODELL / "agents").glob("*.yaml"))],
        "blueprints": [_lade(p) for p in sorted((MODELL / "blueprints").glob("*.yaml"))],
        "teams": [_lade(p) for p in sorted((MODELL / "teams").glob("*.yaml"))],
        "units": [_lade(p) for p in sorted((MODELL / "units").glob("*.yaml"))],
        "platforms": plattformschalter.mischen(modell_abschnitte.laden(MODELL), PLATTFORMEN_ORDNER),  # S-780
        "policies": {"unvereinbarkeiten": _lade(MODELL / "policies" / "unvereinbarkeiten.yaml"), "unumstoesslich": _lade(MODELL / "policies" / "unumstoesslich.yaml")},
        "verantwortung": _lade(MODELL / "verantwortung.yaml")["eintraege"],  # 0.16.0, Baustein 1
    }


@unittest.skipIf(yaml is None or not MODELL.exists(), "PyYAML oder model/ fehlt")
class EchtesModell(FirmaTest):
    def setUp(self):
        super().setUp()
        kern.modell_pfad().write_text(json.dumps(kompilieren(), ensure_ascii=False, default=str), encoding="utf-8")
        self.m = kern.modell()

    def test_jeder_agent_hat_profil_und_modell(self):
        for kennung, daten in self.m["agents"].items():
            with self.subTest(agent=kennung):
                self.assertIn(kern.profil_von(daten, self.m), profile.PROFILE)
                self.assertIn(kern.modell_von(daten, self.m), self.m["platforms"]["modelle_gepinnt"])

    def test_altes_modell_im_overlay_bekommt_den_nachfolger(self):
        """Entscheidung 123: Ein zur Laufzeit angelegter Agent nennt das abgelöste Modell; der Lauf bekommt den gepinnten Nachfolger."""
        for alt, neu in self.m["platforms"]["modell_nachfolger"].items():
            with self.subTest(alt=alt):
                self.assertEqual(kern.modell_von({"modell": alt}, self.m), neu)
                self.assertIn(neu, self.m["platforms"]["modelle_gepinnt"])
        self.assertEqual(kern.modell_von({"modell": "claude-haiku-5-5"}, self.m), "claude-haiku-5-5")
        self.assertEqual(kern.modell_von({"modell": "claude-opus-5-5"}, {"platforms": {}, "blueprints": {}}), "claude-opus-5-5")

    def test_kein_agent_bekommt_ein_abgeloestes_modell(self):
        """S-1265 (Entscheidung 123, AS-744): Agentendatei und beide Stab-Varianten nennen dasselbe Modell wie der Launcher (`kern.modell_von`),
        nie ein Modell, das in `platforms.modell_nachfolger` als alt steht."""
        alt = set(self.m["platforms"]["modell_nachfolger"])
        self.assertTrue(alt)
        for kennung in self.m["agents"]:
            with self.subTest(agent=kennung):
                daten = kern.agent(kennung, self.m)
                blueprint = kern.blueprint_von(daten, self.m)
                erwartet = kern.modell_von(daten, self.m)
                self.assertNotIn(erwartet, alt)
                text = profile.agentendatei(daten, blueprint, self.m)
                self.assertIn(f"model: {erwartet}\n", text)
                for variante in (profile.stab_sitzung_agent(daten, blueprint, self.m, nachrichten=True),
                                 profile.stab_sitzung_voll_agent(daten, blueprint, self.m, voll=True)):
                    if variante is not None:
                        self.assertEqual(variante[kennung]["model"], erwartet)
        # Ein Agent mit abgelöstem Modell im Overlay: Datei und Stab-Varianten tragen den Nachfolger.
        for alt_name, neu in self.m["platforms"]["modell_nachfolger"].items():
            with self.subTest(alt=alt_name):
                daten = dict(kern.agent("stabs-agent", self.m), modell=alt_name)
                blueprint = kern.blueprint_von(daten, self.m)
                self.assertIn(f"model: {neu}\n", profile.agentendatei(daten, blueprint, self.m))
                for variante in (profile.stab_sitzung_agent(daten, blueprint, self.m, nachrichten=True),
                                 profile.stab_sitzung_voll_agent(daten, blueprint, self.m, voll=True)):
                    self.assertEqual(variante[daten["id"]]["model"], neu)

    def test_agentendatei_fuer_jeden_agenten(self):
        for kennung in self.m["agents"]:
            with self.subTest(agent=kennung):
                daten = kern.agent(kennung, self.m)
                text = profile.agentendatei(daten, kern.blueprint_von(daten, self.m), self.m)
                self.assertIn(f"name: {kennung}\n", text)
                self.assertNotIn("model: None", text)

    def test_benannte_pruefungen_sind_gueltig(self):
        """Eintrag 039: Jede Prüfung im echten Modell ist gültig, und es gibt mindestens unittest."""
        import prueflauf
        roh = self.m["platforms"].get("pruefungen") or []
        gueltig = prueflauf.pruefungen(self.m)
        self.assertEqual(sorted(e["id"] for e in roh), sorted(gueltig))
        self.assertEqual(gueltig["unittest"]["art"], "test")

    def test_planungsgrenzen_im_modell_sind_die_des_codes(self):
        """Eintrag 038: Die Grenzen stehen im Modell (LR18) und in planung.py. Beide müssen gleich sein."""
        import planung
        grenzen = self.m["organisation"]["planung"]
        self.assertEqual(grenzen["etappen"], [planung.ETAPPEN_MIN, planung.ETAPPEN_MAX])
        self.assertEqual(grenzen["sprints_je_etappe"], planung.SPRINTS_MAX)
        self.assertFalse(any("takt" in d for d in [*self.m["units"].values(), *self.m["teams"].values()]))

    def test_obergrenze_fuer_teilkriterien_steht_in_den_daten(self):
        """S-656 (E7-c): Standard 5, gleich dem Wert, der ohne Schlüssel gilt."""
        import backlog
        self.assertEqual(self.m["platforms"]["story_max_teilkriterien"], 5)
        self.assertEqual(backlog.STORY_MAX_TEILKRITERIEN, 5)

    def test_teams_und_einheiten_verweisen_auf_agenten(self):
        for team in self.m["teams"].values():
            for kennung in [team["po_agent"], team["teamcoach_agent"], *team["umsetzung"]]:
                self.assertIn(kennung, self.m["agents"])
            self.assertIn(team["unit"], self.m["units"])
            self.assertLessEqual(len(team["umsetzung"]), 7)
        for einheit in self.m["units"].values():
            self.assertIn(einheit["tandem"]["po_agent"], self.m["agents"])
            self.assertIn(einheit["tandem"]["teamcoach_agent"], self.m["agents"])

    def test_rollen_passen_zu_den_pruefern(self):
        self.assertTrue(kern.ist_pruefzelle(kern.agent("qs-pruefer-1", self.m)))
        self.assertTrue(kern.recht(kern.agent("qs-pruefer-1", self.m), "qa.holdout.read", self.m))
        k5 = {k for k, d in self.m["agents"].items() if kern.ist_pruefzelle(d)}
        self.assertEqual(k5, {"qs-pruefer-1", "qs-pruefer-2"})  # 0.13.0, Block 2: zweite Prüfzelle (Richtung Gruender 14.11.)
        self.assertFalse(kern.recht(kern.agent("a1-teamcoach", self.m), "qa.holdout.read", self.m))
        self.assertEqual(kern.einheit_des_po("einheit-a-po", self.m), "A")
        self.assertTrue(kern.ist_ut("a1-spec-autor-1", "A1", self.m))

    def test_codes_die_der_code_benutzt_gibt_es(self):
        for code in ("info.share", "info.system.notice", "meeting.schedule.internal", "meeting.reschedule", "meeting.contribute", "escalation.raise", "delegate.task.done"):
            self.assertIn(code, self.m["codes"])
        self.assertTrue({c["decke"] for c in self.m["codes"].values()} <= {"auto", "ask", "decke"})

    def test_ein_echter_code_laeuft_ueber_den_bus(self):
        self.vorgaenge()
        with self.als("a1-spec-autor-1"):
            self.ok(bus.code_senden("a1-po", "info.share", "V-1"))
            self.nein(bus.code_senden("a1-po", "payment.release", "V-1"), "decke_mensch_entscheidet")

    def test_rahmen_vorschlag_passt_zu_den_verben(self):
        vorschlag = _lade(MODELL / "rahmen-stabs-agent.yaml")
        self.assertEqual(vorschlag["status"], "vorschlag")
        rahmen.verben_pruefen(vorschlag["verben"], self.m)
        ids = {v["id"] for v in vorschlag["verben"]}
        self.assertEqual(ids, set(rahmen.VERBEN))
        definition = {v["id"]: v for v in vorschlag["verben"]}
        self.assertEqual(rahmen._hoechstens(definition["retry"]), 3)
        self.assertEqual(rahmen._hoechstens(definition["defer"]), 6)
        self.assertEqual(rahmen._hoechstens(definition["repair.request"]), 2)
        self.assertEqual(rahmen._tage_spanne(definition["accept.until"]), (1, 30))

    def test_defer_fristgrenze_im_vorschlag(self):
        """Eintrag 046: Der Grenzentext von defer nennt die Obergrenze der Frist, und „höchstens 6“ bleibt der erste Treffer für `_hoechstens`."""
        definition = {v["id"]: v for v in _lade(MODELL / "rahmen-stabs-agent.yaml")["verben"]}
        self.assertEqual(rahmen._frist_tage(definition["defer"]), 30)
        self.assertEqual(rahmen._hoechstens(definition["defer"]), 6)
        self.assertIn("freigabe:<A-n>", definition["defer"]["grenze"])
        self.assertIn("beide ohne Obergrenze", definition["defer"]["grenze"], "Prüfung zu 046: Gruender gibt frei, was gilt; nur die Frist ist begrenzt")
        self.assertIsNone(rahmen._frist_tage(definition["retry"]))
        self.assertEqual(definition["defer"]["grenze"], next(v for v in RAHMEN["verben"] if v["id"] == "defer")["grenze"], "Fixture und Modell gleich")

    def test_leitstand_verben_sind_bekannt(self):
        for name, bp in self.m["blueprints"].items():
            for verb in bp.get("leitstand_verben", []):
                self.assertIn(verb, rahmen.VERBEN, name)
            for verb in bp.get("entscheidet_im_rahmen", []):
                self.assertIn(verb, rahmen.VERBEN, name)


class MandateFreigegeben(unittest.TestCase):
    """Eintrag 064 (Richtung Gruender 2026-11-14: „alle Mandate final freigeben“, „du prüfst“): Kein Mandat, das ein Agent trägt, steht ohne Freigabe. Ohne PyYAML,
    über den Pin `mandate: <datei>@<Version>` wie Linter-Regel LR7. Strenger als LR1, das den Vermerk nur bei `status: active` prüft (OFFEN.md, m0140-2)."""

    def test_kein_getragenes_mandat_ohne_freigabe(self):
        getragen = {}
        for datei in sorted((MODELL / "agents").glob("*.yaml")):
            pin = re.search(r"^mandate:\s*(\S+)@([\d.]+)", datei.read_text(encoding="utf-8"), re.M)
            self.assertIsNotNone(pin, datei.name)
            getragen.setdefault(pin.group(1), []).append(datei.stem)
        self.assertGreaterEqual(len(getragen), 15, "weniger getragene Mandate als freigegeben, Muster prüfen")
        for pfad, agenten in sorted(getragen.items()):
            with self.subTest(mandat=pfad, agenten=agenten):
                text = (MODELL.parent / pfad).read_text(encoding="utf-8")
                self.assertNotIn("Freigegeben: ______", text)
                self.assertRegex(text.splitlines()[0], r"Version: [\d.]+ +Freigegeben: \d{4}-\d{2}-\d{2} von Gruender")


class M2ImModell(unittest.TestCase):
    """S-493 (Z-38 A-k27, N-13): M2 steht im Modell der Organisation, und der Linter verweigert ein Modell ohne M2 (LR32). Ohne PyYAML rot, nicht übersprungen."""
    AGENTEN = {"m2-po": ("team-po@0.1", "K2"), "m2-teamcoach": ("team-teamcoach@0.1", "K5A"),
               "m2-texte-1": ("referenz-implementierer@0.1", "K4"), "m2-web-1": ("referenz-implementierer@0.1", "K4")}

    def befunde(self, aendern=None):
        """aendern(model) ändert die Kopie. Gibt (Befunde LR32, Exit-Code) zurück; andere Regeln lesen Dateien, die der Kopie fehlen."""
        with tempfile.TemporaryDirectory() as ordner:
            wurzel = Path(ordner)
            for teil in ("model", "playbooks", "mandates"):
                shutil.copytree(MODELL.parent / teil, wurzel / teil)
            if aendern:
                aendern(wurzel / "model")
            fertig = linter(wurzel)
        return [z for z in fertig.stdout.splitlines() if z.startswith("LR32:")], fertig.returncode

    def aendern_yaml(self, pfad, aendern):
        daten = _lade(pfad)
        aendern(daten)
        pfad.write_text(yaml.safe_dump(daten, allow_unicode=True, sort_keys=False), encoding="utf-8")

    def test_m2_steht_im_modell(self):
        """Team, Einheit und Agenten stehen in model/; Blueprint, Kettenglied und Mandat sind die des Teammusters, M2 bekommt keine weiteren Befugnisse."""
        team, einheit = _lade(MODELL / "teams" / "M2.yaml"), _lade(MODELL / "units" / "M.yaml")
        self.assertIn("M2", einheit["teams"])
        self.assertEqual((team["unit"], team["po_agent"], team["teamcoach_agent"], team["umsetzung"]), ("M", "m2-po", "m2-teamcoach", ["m2-texte-1", "m2-web-1"]))
        for kennung, (blueprint, glied) in self.AGENTEN.items():
            with self.subTest(agent=kennung):
                agent = _lade(MODELL / "agents" / f"{kennung}.yaml")
                self.assertEqual((agent["team"], agent["unit"], agent["blueprint"], agent["chain_link"], agent["mandate"]),
                                 ("M2", "M", blueprint, glied, "mandates/team-muster.md@0.1"))
                self.assertNotIn("faehigkeiten", agent, "Fähigkeiten nur aus dem Blueprint")

    def test_linter_ohne_befund_mit_m2(self):
        self.assertEqual(self.befunde()[0], [])

    def test_modell_ohne_m2_wird_verweigert(self):
        """Teamdatei, Eintrag in der Einheit und alle Agenten fehlen zugleich: Nur LR32 sieht das."""
        def ohne_m2(model):
            (model / "teams" / "M2.yaml").unlink()
            for kennung in self.AGENTEN:
                (model / "agents" / f"{kennung}.yaml").unlink()
            self.aendern_yaml(model / "units" / "M.yaml", lambda d: d["teams"].remove("M2"))
        befunde, code = self.befunde(ohne_m2)
        self.assertEqual(befunde, ["LR32: Pflichtteam M2: fehlt in model/teams/", "LR32: Pflichtteam M2: steht nicht in Einheit M"])
        self.assertEqual(code, 1)

    def test_agent_von_m2_fehlt_wird_verweigert(self):
        for kennung in self.AGENTEN:
            with self.subTest(agent=kennung):
                befunde, code = self.befunde(lambda model, k=kennung: (model / "agents" / f"{k}.yaml").unlink())
                self.assertEqual((befunde, code), ([f"LR32: Pflichtteam M2: Agent {kennung} fehlt in model/agents/"], 1))

    def test_halbes_m2_wird_verweigert(self):
        """Falsche Einheit, leere Umsetzung, fehlender T-PO, Agent in anderem Team, nicht in der Einheit."""
        for datei, aenderung, text in (("units/M.yaml", lambda d: d["teams"].remove("M2"), "steht nicht in Einheit M"),
                                       ("teams/M2.yaml", lambda d: d.update(unit="A"), "unit A statt M"),
                                       ("teams/M2.yaml", lambda d: d.update(umsetzung=[]), "umsetzung ist leer"),
                                       ("teams/M2.yaml", lambda d: d.pop("po_agent"), "Agent None fehlt in model/agents/"),
                                       ("agents/m2-web-1.yaml", lambda d: d.update(team="M1"), "Agent m2-web-1 trägt team=M1")):
            with self.subTest(text=text):
                befunde, code = self.befunde(lambda model, d=datei, a=aenderung: self.aendern_yaml(model / d, a))
                self.assertEqual((befunde, code), ([f"LR32: Pflichtteam M2: {text}"], 1))
