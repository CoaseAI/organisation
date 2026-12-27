"""S-921 (Q-3): Guard und Ausführbarkeit sind fail-closed. Bei unklarem Zustand erlaubt der Guard nichts; `darf_ausfuehren` wird echt aufgerufen, nicht gemockt.

(a) Tabellentest mit exakten Codes: fehlende oder kaputte prozess.json (D-1831: ohne prozess.json wird Schreiben verweigert), eine Story mit `/` oder `..`,
kaputte .git-Datei, hooks-Verzeichnis ohne Rechte (git_push_klon_unklar). (b) Guard wirft und Rückfrage ergeben je False, `git statusX` ergibt False.
(c) `echo guard.py || exit 2` ist kein Guard-Hook."""
import json
import os
from unittest import mock

from hilfe import FirmaTest

import ausfuehrbarkeit
import guard
import kern
import profile

STORY = "S-921"
ARCH = "unternehmensarchitekt"
ROOT = hasattr(os, "geteuid") and os.geteuid() == 0


class Schreiben(FirmaTest):
    """(a) Positivliste für Write: ohne verwertbare Story des Laufs ist alles gesperrt, exakter Code `schreiben_ohne_claim`."""

    def setUp(self):
        super().setUp()
        (self.home / "geruest").mkdir(exist_ok=True)
        (self.home / "werkstatt" / STORY / "organisation").mkdir(parents=True)
        self.lauf = self.home / "laufzeit" / "laeufe" / "run-test"
        self.lauf.mkdir(parents=True)

    def schreib(self, pfad=f"werkstatt/{STORY}/organisation/x.py"):
        return guard.ausfuehren(json.dumps({"tool_name": "Write", "tool_input": {"file_path": pfad}, "cwd": str(self.home)}))

    def gesperrt(self, code_erwartet="schreiben_ohne_claim"):
        code, _, fehler = self.schreib()
        self.assertEqual(code, 2, "Schreiben erlaubt trotz unklarem Zustand")
        self.assertTrue(fehler.startswith("REFUSED"), fehler)
        self.assertIn(code_erwartet, fehler)

    def prozess(self, inhalt):
        (self.lauf / "prozess.json").write_text(inhalt, encoding="utf-8")

    def test_kontrolle_mit_story_ist_frei(self):
        self.prozess(json.dumps({"run": "run-test", "story": STORY}))
        code, ausgabe, fehler = self.schreib()
        self.assertEqual((code, ausgabe), (0, ""), fehler)

    def test_fehlende_prozess_json_verweigert_schreiben(self):
        """D-1831."""
        self.assertFalse((self.lauf / "prozess.json").exists())
        self.gesperrt()

    def test_kaputte_prozess_json_verweigert_schreiben(self):
        for inhalt in ("{kaputt", "", "[]", "null", '"S-921"', "\x00\x01"):
            with self.subTest(inhalt=inhalt):
                self.prozess(inhalt)
                self.gesperrt()

    def test_story_mit_schraegstrich_oder_punkten(self):
        for story in (f"{STORY}/..", "../S-1", "a/b", "a\\b", ".", "..", "", None, 5, ["S-921"]):
            with self.subTest(story=story):
                self.prozess(json.dumps({"run": "run-test", "story": story}))
                self.gesperrt()

    def test_story_ohne_feld(self):
        self.prozess(json.dumps({"run": "run-test"}))
        self.gesperrt()

    def test_story_vorgabe_der_plattform_gilt_ohne_prozess_json(self):
        """`storyfelder.darf_schreiben` fragt zu einer Story, nicht zu einem Lauf: Die Vorgabe ersetzt prozess.json, fremde Stories bleiben gesperrt."""
        m = kern.modell()
        agent = "a1-autor-1"
        for ziel, frei in ((f"werkstatt/{STORY}/organisation/x.py", True), ("werkstatt/S-1/organisation/x.py", False), ("x.py", False)):
            with self.subTest(ziel=ziel):
                pruefung = guard.Pruefung({**m["agents"][agent], "id": agent}, m, str(self.home))
                pruefung.story_vorgabe = STORY
                if frei:
                    pruefung.schreib_positivliste(ziel)
                else:
                    with self.assertRaises(guard.Sperre):
                        pruefung.schreib_positivliste(ziel)


def _pruefung(cwd):
    m = kern.modell()
    return guard.Pruefung({**m["agents"][ARCH], "id": ARCH}, m, str(cwd))


class PushKlon(FirmaTest):
    """(a) `_push_ziel_pruefen` erlaubt nichts, wenn der Klon nicht zu lesen ist: `git_push_klon_unklar`."""

    def setUp(self):
        super().setUp()
        self.klon = self.home / "klon"
        self.klon.mkdir()

    def pruefen(self):
        with self.assertRaises(guard.Sperre) as r:
            _pruefung(self.klon)._push_ziel_pruefen([], [])
        return r.exception.regel

    def test_kontrolle_sauberer_klon_ist_frei(self):
        (self.klon / ".git" / "hooks").mkdir(parents=True)
        _pruefung(self.klon)._push_ziel_pruefen([], [])

    def test_git_datei_ohne_gitdir(self):
        (self.klon / ".git").write_text("kaputt\n", encoding="utf-8")
        self.assertEqual(self.pruefen(), "git_push_klon_unklar")

    def test_leere_git_datei(self):
        (self.klon / ".git").write_text("", encoding="utf-8")
        self.assertEqual(self.pruefen(), "git_push_klon_unklar")

    def test_git_datei_zeigt_ins_leere(self):
        (self.klon / ".git").write_text("gitdir: ../gibt-es-nicht\n", encoding="utf-8")
        self.assertEqual(self.pruefen(), "git_push_klon_unklar")

    def test_git_datei_kein_utf8(self):
        (self.klon / ".git").write_bytes(b"gitdir: \xff\xfe\n")
        self.assertEqual(self.pruefen(), "git_push_klon_unklar")

    def test_hooks_verzeichnis_ohne_rechte(self):
        if ROOT:
            self.skipTest("root liest auch ein Verzeichnis mit Modus 000")
        hooks = self.klon / ".git" / "hooks"
        hooks.mkdir(parents=True)
        self.addCleanup(os.chmod, hooks, 0o755)
        os.chmod(hooks, 0)
        self.assertEqual(self.pruefen(), "git_push_klon_unklar")

    def test_git_datei_ohne_rechte(self):
        if ROOT:
            self.skipTest("root liest auch eine Datei mit Modus 000")
        datei = self.klon / ".git"
        datei.write_text("gitdir: x\n", encoding="utf-8")
        self.addCleanup(os.chmod, datei, 0o644)
        os.chmod(datei, 0)
        self.assertEqual(self.pruefen(), "git_push_klon_unklar")


class Ausfuehrbarkeit(FirmaTest):
    """(b) `darf_ausfuehren` echt, mit dem Profil des Architekten (`git -C werkstatt/*`) und dem echten Guard."""

    def darf(self, text, agent=ARCH):
        return ausfuehrbarkeit.darf_ausfuehren(agent, text, kern.modell())

    def test_kontrolle_lesendes_git_ist_erlaubt(self):
        self.assertTrue(self.darf("git -C werkstatt/x status"))

    def test_guard_wirft_ergibt_false(self):
        """Das Profil lässt `git -C werkstatt/* …` zu, der Guard sperrt den zweiten Befehl."""
        for text in ("git -C werkstatt/x status; curl https://example.com", "git -C werkstatt/x status && rm -rf /", "git -C werkstatt/x push origin main"):
            with self.subTest(text=text):
                self.assertTrue(any(ausfuehrbarkeit._muster_trifft(b, text) for b in profile.bash_muster("architekt")), "das Profil lässt den Anfang zu")
                self.assertFalse(self.darf(text))

    def test_verboten_ergibt_false(self):
        """Der Zweig `profile.VERBOTEN` in `darf_ausfuehren`: Das Profil lässt den Befehl zu und ein Bash-Muster aus VERBOTEN sperrt ihn, bevor der Guard gefragt wird.
        Kein echtes Profil überschneidet sich mit VERBOTEN (siehe nächster Test); darum bekommt das Profil des Architekten hier das Muster `Bash(./firma:*)`
        (`profile.STAB_BASH_FIRMA`, so steht es im Overlay der Stab-Sitzung). Beleg, dass der Zweig greift: Der Guard wird nicht aufgerufen."""
        m = kern.modell()
        name = kern.profil_von(m["agents"][ARCH], m)
        breit = {**profile.PROFILE[name], "bash": list(profile.STAB_BASH_FIRMA)}
        for text in ("./firma freigabe erteilen F-1 --mensch gruender", "./firma freigabe ablehnen F-1", "./firma freigabe erteilen"):
            with self.subTest(text=text), mock.patch.dict(profile.PROFILE, {name: breit}), mock.patch.object(guard, "Pruefung") as g:
                self.assertTrue(any(ausfuehrbarkeit._muster_trifft(b, text) for b in profile.bash_muster(name)), "das Profil lässt den Befehl zu")
                self.assertTrue(any(b.startswith("Bash(") and ausfuehrbarkeit._muster_trifft(b, text) for b in profile.VERBOTEN), "VERBOTEN sperrt ihn")
                self.assertFalse(self.darf(text))
                g.assert_not_called()

    def test_kein_echtes_profil_ueberschneidet_sich_mit_verboten(self):
        """Belegt, dass der Zweig mit den echten Profilen nicht erreichbar ist: kein Bash-Muster eines Profils trifft einen Text, den ein VERBOTEN-Muster trifft."""
        sperren = [b.removeprefix("Bash(").removesuffix(")").removesuffix(":*") for b in profile.VERBOTEN if b.startswith("Bash(")]
        for name in profile.PROFILE:
            for muster in profile.bash_muster(name):
                for sperre in sperren:
                    with self.subTest(profil=name, muster=muster, sperre=sperre):
                        self.assertFalse(ausfuehrbarkeit._muster_trifft(muster, sperre), f"{muster} lässt {sperre} zu")

    def test_rueckfrage_ergibt_false(self):
        """Der Architekt ohne Lauf (Session) bekommt bei `git fetch` eine Rückfrage des Menschen: nicht ausführbar im Lauf."""
        with mock.patch.dict(os.environ):
            del os.environ["COASE_RUN"]
            pruefung = guard.Pruefung({**kern.modell()["agents"][ARCH], "id": ARCH}, kern.modell(), str(kern.home()))
            pruefung.werkzeug("Bash", {"command": "git -C werkstatt/x fetch origin"})
            self.assertTrue(pruefung.rueckfrage, "Voraussetzung: der Guard fragt")
            self.assertFalse(self.darf("git -C werkstatt/x fetch origin"))

    def test_git_status_x_ist_false(self):
        for text in ("git statusX", "git status", "git -C geruest statusX"):
            with self.subTest(text=text):
                self.assertFalse(self.darf(text, "a1-autor-1"), text)

    def test_unbekannter_agent_oder_profil_ist_false(self):
        for text in ("", "   ", "git -C werkstatt/x status\x00", "ls"):
            with self.subTest(text=text):
                self.assertFalse(self.darf(text, "a1-autor-1"))
        with self.assertRaises(KeyError):  # unbekannte Rolle: kein Ja, auch nicht still
            self.darf("git status", "gibt-es-nicht")


class GuardImHook(FirmaTest):
    """(c) Ein Kommando, das `guard.py` nur nennt, ist kein Guard."""

    @staticmethod
    def einstellungen(befehl):
        return {"hooks": {"PreToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": befehl}]}]}}

    def test_echo_guard_py_ist_kein_hook(self):
        for befehl in ("echo guard.py || exit 2", "echo guard.py || exit 2 ", "true # guard.py || exit 2"):
            with self.subTest(befehl=befehl):
                self.assertFalse(profile._guard_im_hook(self.einstellungen(befehl)), befehl)
                self.assertIsNone(profile.stab_sitzung_voll_einstellungen(self.einstellungen(befehl)))
