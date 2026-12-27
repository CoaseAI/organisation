"""U17h (Nachbesserung U17f nach blinder Prüfung, 13.12.): Stab-Schalter nach dem Muster der Gründer-Schalter, Absicherung der deny-Lockerung,
Reihenfolge des Nachweises.

k1: `stab_nachrichten` und `stab_lauf_ohne_rueckfrage` sind k9-Schalter (`backlog.STAB_NACHRICHTEN_SCHALTER`, `backlog.STAB_LAUF_SCHALTER` in
`backlog.K9_SCHALTER`, Tabelle `k9_schalter`, jüngste Zeile, ausgeliefert aus). Setzen nur der Gründer im eigenen Terminal über `backlog._k9_schalten`
(`k9_einschalten_mensch`, `k9_ausschalten_mensch`) mit Pflicht-Grund und Nachweis; Guard und Launcher lesen über `backlog.schalter_an`;
laufzeit/konfiguration.json zählt nicht mehr.
k2: Der Guard verweigert SendMessage und ListAgents in jeder Sitzung außer der Stab-Sitzung mit gültigem Beleg, als erste Prüfung und unabhängig vom
Schalter (`guard.Pruefung.stab_sitzung_pruefen`): Architekten-Sitzung, Sitzung ohne Marke oder ohne `COASE_SITZUNG`, Lauf.
k3: Die Nachweiszeile `guard.nachricht` entsteht erst nach dem gesicherten Detailsatz; scheitert er, keine Zeile.
k4: Entscheidungseintrag 117 nach dem Muster S-459.
Alter Stand (U17g): Die Namen fehlen in `K9_SCHALTER` (`k9_einschalten_mensch` verweigert `schalter_unbekannt`, `backlog.STAB_NACHRICHTEN_SCHALTER` fehlt),
Guard und Launcher lesen laufzeit/konfiguration.json, die Profilregel eines Umsetzers und die Buchung eines Subagenten sperren vor der Sitzungsprüfung mit
anderer Regel, und der Nachweis steht vor dem Detailsatz in der Kette; jeder Test hier ist dort rot."""
import inspect
import json
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest
import test_guard  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal
import test_stab_sitzung
import test_u17f_stab_sitzung

import backlog
import detail
import guard
import kern
import launcher
import profile

REPO = Path(PLATTFORMEN_ORDNER).parent
NACHRICHT, LISTE = "SendMessage", "ListAgents"
WERKZEUGE = (NACHRICHT, LISTE)
GRUND = "Gruender 13.12.: Eng lockern (Probe U17h)"
EINTRAG = REPO / "decisions" / "2026-12-13-117-u17f-stab-sitzung-nachrichten-und-lauf.md"
UMSETZER = "a1-autor-1"  # T-UT mit Subagenten (Profil umsetzung_*): Bei ihm sperrte vor U17h die Profilregel zuerst


def schalter():
    return backlog.STAB_NACHRICHTEN_SCHALTER, backlog.STAB_LAUF_SCHALTER


class Grundlage(test_guard.GuardTest, test_stab_sitzung.SitzungTest):
    def schalten(self, stand, *namen):
        with self.als(None):
            test_u17f_stab_sitzung.schalten(stand, *(namen or schalter()))

    def senden(self, text="Hallo Architekt"):
        return self.werkzeug(NACHRICHT, to="unternehmensarchitekt", message=text)

    def alle_gesperrt_mit(self, regel):
        for name in WERKZEUGE:
            with self.subTest(werkzeug=name):
                self.gesperrt(self.senden() if name == NACHRICHT else self.werkzeug(LISTE), regel)
                self.assertEqual(self.letzter("guard.sperre")["daten"]["regel"], regel)

    def als_subagent(self, name, **eingabe):
        return guard.ausfuehren(json.dumps({"tool_name": name, "tool_input": eingabe, "cwd": str(self.home), "agent_type": "general-purpose",
                                            "agent_id": "a1b2c3"}))

    def nachweise(self):
        return [e for e in self.kette() if e["art"] == "guard.nachricht"]


class K1Register(Grundlage):
    """k1: Register, Weg des Gründers, Nachweis, jüngste Zeile."""

    def test_s1_schalter_sind_k9_schalter_ausgeliefert_aus(self):
        self.assertEqual(schalter(), ("stab_nachrichten", "stab_lauf_ohne_rueckfrage"))
        for name in schalter():
            with self.subTest(schalter=name):
                self.assertIn(name, backlog.K9_SCHALTER)
                self.assertFalse(backlog.schalter_an(name), "ausgeliefert aus")
                self.assertNotIn(name, kern.KONFIG_STANDARD)
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM k9_schalter").fetchone()[0], 0)

    def test_s1_einschalten_nur_gruender_mit_grund_und_nachweis(self):
        for name in schalter():
            with self.subTest(schalter=name), self.als(None):
                antwort = self.ok(backlog.k9_einschalten_mensch("gruender", name, GRUND))
                self.assertEqual((antwort["schalter"], antwort["stand"]), (name, backlog.K9_AN))
                self.assertTrue(backlog.schalter_an(name))
                e = self.letzter(f"{name}.einschalten")
                self.assertEqual((e["agent"], e["ergebnis"], e["daten"]["schalter"], e["daten"]["stand"]), ("mensch:gruender", "DECIDED", name, backlog.K9_AN))
                self.assertIn("grund_sha256", e["daten"])
                self.assertNotIn(GRUND, json.dumps(e, ensure_ascii=False), "der Grund steht nur in der Tabelle")
        with kern.lesen() as db:
            gruende = [z["grund"] for z in db.execute("SELECT grund FROM k9_schalter ORDER BY rowid")]
        self.assertEqual(gruende, [GRUND, GRUND])

    def test_s1_negativ_ohne_grund_verweigert(self):
        for name in schalter():
            for grund in ("", "   "):
                with self.subTest(schalter=name, grund=grund), self.als(None):
                    self.nein(backlog.k9_einschalten_mensch("gruender", name, grund), "pflichtfeld_leer:grund")
                    self.assertFalse(backlog.schalter_an(name))

    def test_s1_negativ_nur_der_gruender_im_eigenen_terminal(self):
        """Kein Agent, keine Stab-Sitzung, nicht das Sparring: `nur_gruender_terminal`, keine Zeile, der Schalter bleibt aus."""
        name = backlog.STAB_NACHRICHTEN_SCHALTER
        with self.als("stabs-agent"):
            self.nein(backlog.k9_einschalten_mensch("gruender", name, GRUND), "nur_gruender_terminal")
        sid = self._sitzung("stabs-agent")
        with self.drin("stabs-agent", sid):
            self.nein(backlog.k9_einschalten_mensch("gruender", name, GRUND), "nur_gruender_terminal")
        with self.als(None):
            self.nein(backlog.k9_einschalten_mensch("sparring", name, GRUND), "nur_gruender_terminal")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM k9_schalter WHERE schalter = ?", (name,)).fetchone()[0], 0)
        self.assertFalse(backlog.schalter_an(name))
        with self.drin("stabs-agent", sid):
            self.gesperrt(self.senden(), "nachricht_schalter_aus")

    def test_s1_juengste_zeile_gilt_ausschalten_nimmt_zurueck(self):
        sid = self._sitzung("stabs-agent")
        self.schalten(True, backlog.STAB_NACHRICHTEN_SCHALTER)
        with self.drin("stabs-agent", sid):
            self.erlaubt(self.senden("vorher"))
        self.schalten(False, backlog.STAB_NACHRICHTEN_SCHALTER)
        self.assertEqual(self.letzter("stab_nachrichten.ausschalten")["agent"], "mensch:gruender")
        with self.drin("stabs-agent", sid):
            self.gesperrt(self.senden("nachher"), "nachricht_schalter_aus")
            self.gesperrt(self.werkzeug(LISTE), "nachricht_schalter_aus")
        self.assertEqual([e["daten"]["auszug"] for e in self.nachweise()], ["vorher"])


class K1Konfiguration(Grundlage):
    """k1: laufzeit/konfiguration.json zählt nicht mehr, für Guard und Launcher; beide lesen über `backlog.schalter_an`."""

    def test_s1_negativ_konfiguration_schaltet_den_guard_nicht_ein(self):
        kern.konfiguration_setzen(**{name: True for name in schalter()})
        sid = self._sitzung("stabs-agent")
        with self.drin("stabs-agent", sid):
            self.gesperrt(self.senden(), "nachricht_schalter_aus")
            self.gesperrt(self.werkzeug(LISTE), "nachricht_schalter_aus")
        self.assertEqual(self.nachweise(), [])

    def test_s1_negativ_konfiguration_schaltet_das_overlay_nicht_ein(self):
        kern.konfiguration_setzen(**{name: True for name in schalter()})
        self.assertEqual(launcher._stab_schalter(), (False, False))
        pfad = kern.laufzeit() / "sitzungen_aktiv" / "s-probe.settings.json"
        self.assertEqual(launcher._stab_overlay(pfad), [])
        self.assertFalse(pfad.exists())

    def test_s1_guard_und_launcher_lesen_ueber_schalter_an(self):
        self.schalten(True)
        echt, gelesen = backlog.schalter_an, []

        def spion(name, db=None):
            gelesen.append(name)
            return echt(name, db)

        sid = self._sitzung("stabs-agent")
        with mock.patch.object(backlog, "schalter_an", side_effect=spion):
            with self.drin("stabs-agent", sid):
                self.erlaubt(self.senden())
            # U17t (geänderte Erwartung): Der Guard liest seit U17t zuerst den k9-Schalter `stab_sitzung_voll` (volle Stab-Sitzung, ausgeschaltet), dann
            # wie bisher `stab_nachrichten`; beide über `schalter_an`, keiner aus der Konfiguration.
            self.assertEqual(gelesen, [backlog.STAB_SITZUNG_VOLL_SCHALTER, backlog.STAB_NACHRICHTEN_SCHALTER])
            gelesen.clear()
            self.assertEqual(launcher._stab_schalter(), (True, True))
            self.assertEqual(gelesen, list(schalter()))
        pfad = kern.laufzeit() / "sitzungen_aktiv" / "s-probe.settings.json"
        self.assertEqual(launcher._stab_overlay(pfad), ["--settings", str(pfad)])
        self.assertEqual(json.loads(pfad.read_text(encoding="utf-8")), {"permissions": {"allow": [NACHRICHT, LISTE, *profile.STAB_LAUF_BASH]}})

    def test_s1_negativ_keine_reste_der_konfiguration(self):
        """Kein Leser der Konfiguration für diese Schalter mehr: weder in profile, noch im Guard, noch im Launcher."""
        for name in ("STAB_NACHRICHTEN", "STAB_LAUF_OHNE_RUECKFRAGE", "STAB_SCHALTER", "stab_schalter"):
            with self.subTest(profile=name):
                self.assertFalse(hasattr(profile, name))
        self.assertFalse(hasattr(launcher, "_stab_konfiguration"))
        for funktion in (guard.Pruefung._stab_nachrichten_an, launcher._stab_schalter, launcher._stab_overlay, profile.stab_sitzung_overlay):
            with self.subTest(funktion=funktion.__qualname__):
                self.assertNotIn("konfiguration(", inspect.getsource(funktion))
        self.assertEqual(inspect.signature(profile.stab_sitzung_overlay).parameters.keys() - {"nachrichten", "lauf"}, set())


class K2ErstePruefung(Grundlage):
    """k2: SendMessage und ListAgents außerhalb der Stab-Sitzung mit gültigem Beleg gesperrt, als erste Prüfung und unabhängig vom Schalter."""

    def test_s2_architekten_sitzung_gesperrt(self):
        sid = self._sitzung("unternehmensarchitekt")
        for an in (False, True):
            if an:
                self.schalten(True)
            with self.subTest(schalter=an), self.drin("unternehmensarchitekt", sid):
                self.assertEqual(kern.stab_sitzung_beleg(), "", "die Sitzung des Architekten ist gültig")
                self.alle_gesperrt_mit("nachricht_nur_stab")
        # als erste Prüfung: Eine spätere Prüfung (Buchung des Subagenten, S-420) sperrte mit einer anderen Regel, es zählt die Sitzung
        with self.drin("unternehmensarchitekt", sid), mock.patch.object(guard.Pruefung, "subagent_gebucht", side_effect=guard.Sperre("spaetere_pruefung")):
            self.gesperrt(self.als_subagent(NACHRICHT, to="stabs-agent", message="x"), "nachricht_subagent")
        self.assertEqual(self.nachweise(), [])

    def test_s2_sitzung_ohne_marke_gesperrt(self):
        self.schalten(True)
        sid = self._sitzung("stabs-agent", marke=False)
        with self.drin("stabs-agent", sid):
            self.alle_gesperrt_mit("nachricht_ohne_stab_sitzung")
        with self.als_sitzung("stabs-agent"):  # claude im Ordner der Firma ohne COASE_SITZUNG
            self.alle_gesperrt_mit("nachricht_ohne_stab_sitzung")
        with self.als_sitzung(UMSETZER):  # ein Agent mit Subagenten: vor U17h sperrte die Profilregel mit anderer Regel zuerst
            self.assertTrue(profile.hat_subagenten(kern.profil_von(kern.ich(kern.modell()), kern.modell())))
            self.alle_gesperrt_mit("nachricht_nur_stab")
        self.assertEqual(self.nachweise(), [])

    def test_s2_lauf_gesperrt(self):
        self.schalten(True)
        sid = self._sitzung("stabs-agent")
        with self.drin("stabs-agent", sid, run="run-1"):
            self.alle_gesperrt_mit("nachricht_im_lauf")
        for agent in ("stabs-agent", "unternehmensarchitekt", UMSETZER):
            with self.subTest(agent=agent), self.als(agent):
                self.alle_gesperrt_mit("nachricht_im_lauf")
        # als erste Prüfung, vor der Buchung des Subagenten (S-420): ein Subagent im Lauf bekommt die Regel des Laufs
        with self.als("stabs-agent"), mock.patch.object(guard.Pruefung, "subagent_gebucht", side_effect=guard.Sperre("subagent_ohne_lauf")):
            self.gesperrt(self.als_subagent(LISTE), "nachricht_im_lauf")
        self.assertEqual(self.nachweise(), [])


class K3Reihenfolge(Grundlage):
    """k3: erst der Detailsatz, dann die Nachweiszeile; scheitert der Detailsatz, wird verweigert und es entsteht keine Zeile."""

    def test_s3_negativ_detailsatz_scheitert_keine_nachweiszeile(self):
        self.schalten(True, backlog.STAB_NACHRICHTEN_SCHALTER)
        sid = self._sitzung("stabs-agent")
        echt = detail.satz_schreiben

        def scheitert(werkzeug, phase, ergebnis, *args, **kwargs):
            if ergebnis == "erlaubt":
                raise OSError("Detailprotokoll nicht schreibbar")
            return echt(werkzeug, phase, ergebnis, *args, **kwargs)

        with self.drin("stabs-agent", sid), mock.patch.object(detail, "satz_schreiben", side_effect=scheitert):
            self.gesperrt(self.senden(), "detail_nicht_geschrieben_OSError")
        self.assertEqual(self.nachweise(), [])
        self.assertEqual(self.letzter("guard.sperre")["daten"]["regel"], "detail_nicht_geschrieben_OSError")

    def test_s3_nachweiszeile_nach_dem_detailsatz(self):
        self.schalten(True, backlog.STAB_NACHRICHTEN_SCHALTER)
        sid = self._sitzung("stabs-agent")
        folge = []
        echt_satz, echt_nachweis = detail.satz_schreiben, kern.nachweis

        def satz(*args, **kwargs):
            folge.append(f"detail:{args[2]}")
            return echt_satz(*args, **kwargs)

        def nachweis(art, *args, **kwargs):
            folge.append(art)
            return echt_nachweis(art, *args, **kwargs)

        with self.drin("stabs-agent", sid), mock.patch.object(detail, "satz_schreiben", side_effect=satz), \
                mock.patch.object(kern, "nachweis", side_effect=nachweis):
            self.erlaubt(self.senden())
        self.assertIn("guard.nachricht", folge)
        self.assertLess(folge.index("detail:erlaubt"), folge.index("guard.nachricht"))
        self.assertEqual(len(self.nachweise()), 1)


class K4Doku(FirmaTest):
    """k4: Eintrag 117 nach S-459; k2: Messung U17h-M1 in OFFEN; CHANGELOG."""

    def pruefe_s4_eintrag_117_nennt_den_weg_des_gruenders(self):
        text = EINTRAG.read_text(encoding="utf-8")
        for teil in ("`backlog.STAB_NACHRICHTEN_SCHALTER`", "`backlog.STAB_LAUF_SCHALTER`", "`backlog.K9_SCHALTER`", "Tabelle `k9_schalter`",
                     "`backlog._k9_schalten`", "nur der Gründer im eigenen Terminal", "Pflicht-Grund", "jüngste Zeile", "ausgeliefert aus",
                     "backlog.k9_einschalten_mensch('gruender', 'stab_nachrichten',", "backlog.k9_ausschalten_mensch('gruender', 'stab_nachrichten',",
                     "backlog.k9_einschalten_mensch('gruender', 'stab_lauf_ohne_rueckfrage',", "Nachtrag U17h"):
            with self.subTest(teil=teil):
                self.assertIn(teil, text)
        self.assertNotIn("`stab_nachrichten` und `stab_lauf_ohne_rueckfrage` in `laufzeit/konfiguration.json`, ausgeliefert aus", text)
        zeilen = [z for z in text.splitlines() if "k9_einschalten_mensch('gruender', 'stab_nachrichten'" in z and z.strip().startswith("`")]
        self.assertTrue(zeilen, "der Befehl zum Einschalten als eine Zeile")
        self.assertIn("COASE_HOME", zeilen[0])

    def pruefe_s2_offen_u17h_m1(self):
        text = (PLATTFORMEN_ORDNER / "OFFEN.md").read_text(encoding="utf-8")
        self.assertIn("## U17h ", text)
        zeile = next(z for z in text.splitlines() if z.startswith("- U17h-M1,"))
        for teil in ("`deny` vor `allow`", "Overlay wirkt", "`./firma lauf`", "Feldnamen einer echten SendMessage", "Wer handelt:"):
            with self.subTest(teil=teil):
                self.assertIn(teil, zeile)

    def pruefe_s5_changelog_u17h(self):
        zeilen = (PLATTFORMEN_ORDNER / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()
        eintrag = next(z for z in zeilen if z.startswith("- 2026-12-13 U17h"))
        self.assertIn("org-v0.19.17", eintrag)
        self.assertIn("org-v0.19.17", (REPO / "CHANGELOG.md").read_text(encoding="utf-8").split("U17h", 1)[0])


if __name__ == "__main__":
    import unittest
    unittest.main()
