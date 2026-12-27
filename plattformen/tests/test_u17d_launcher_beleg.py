"""U17d (Notfallpatch Linux, org-v0.19.16): Launcher-Beleg unter WSL, gemeinsame Vorfahren zählen nicht.

Befund (Main, ML-3069): Unter WSL steht /init (PID 2) in jeder über wsl.exe gestarteten Elternkette, ebenso Relay und SessionLeader; `systemd --user` ist
gemeinsamer Vorfahr aller Units. `kern._vom_launcher` zählte jede PID über 1 aus `prozess.json` oder der Sitzungsmarke, die in der Elternkette stand, und
`test_kern_identitaet.BelegLauncher.test_datei_allein_reicht_nicht` (launcher_pid 1, kind_pid 2) war dort rot.

Behebung (k1): Eine PID zählt nur mit der Startzeit, die der Launcher daneben schreibt (`launcher_start_genau`, `kind_start_genau`; `launcher.startzeit`),
und die der Prozess unter ihr jetzt hat (`launcher.prozess_start`); unter Linux und WSL dazu aus diesem Systemstart (`boot_id`). Ohne Startfeld oder bei
unlesbarer Startzeit: Beleg `umgebung`, kein Abbruch; der Prüfvermerk des Stabs bleibt fail closed.

Je Teilaussage von k1 und k2 ein Test (`test_s1` bis `test_s6`). Am alten Stand ist jeder rot: Dort zählte die PID in der Kette ohne Startzeit."""
import os
import subprocess
import sys
from contextlib import contextmanager
from unittest import mock

from hilfe import FirmaTest

import kern
import launcher
import nachweis


def ohne_firma(**dazu):
    return {**{k: v for k, v in os.environ.items() if k not in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ", "COASE_SITZUNG", "CLAUDECODE")}, **dazu}


class BelegLauncherStartzeit(FirmaTest):
    """Attrappe der in coase-firma (WSL2, systemd) gemessenen Ketten: interaktiv claude ← python3 (./firma stab) ← bash ← Relay ← SessionLeader ← 2 (/init,
    root) ← 1, die Takt-Unit python3 ← systemd --user ← 1. Relay, SessionLeader und /init gehören root: `launcher.prozess_start` liefert für sie wie
    `launcher._start_linux` None. Ersetzt werden nur Elternkette, Startzeit, Betriebsart und Boot-ID; `kern._vom_launcher` läuft echt."""

    LAUNCHER, KIND, BASH, RELAY, LEADER, INIT, SYSTEMD_USER = 4141, 4242, 700, 650, 640, 2, 327
    START = {4141: "proc:9000", 4242: "proc:9100", 700: "proc:800", 327: "proc:150", 650: None, 640: None, 2: None, 1: None}
    BOOT = "0123abcd-4567-89ab-cdef-0123456789ab"
    VORFAHREN = {"interaktiv": (700, 650, 640, 2), "takt": (327,)}  # gemeinsame Vorfahren je Kette

    def setUp(self):
        super().setUp()
        self.fremd = subprocess.Popen([sys.executable, "-I", "-c", "import sys; sys.stdin.read()"], stdin=subprocess.PIPE)  # lebt, steht aber nicht in der Elternkette
        self.addCleanup(self._beenden)
        tot = subprocess.Popen([sys.executable, "-I", "-c", "pass"])
        tot.wait()
        self.tot = tot.pid

    def _beenden(self):
        self.fremd.stdin.close()
        self.fremd.wait()

    def beleg(self, datei, daten, **umgebung):
        """Wie `test_kern_identitaet.BelegLauncher.beleg`: Datei schreiben, Kontext des Agenten a1-po lesen, (Beleg, Herkunft)."""
        kern._VOM_LAUNCHER.clear()
        kern.json_schreiben(kern.laufzeit() / datei, daten)
        with mock.patch.dict(os.environ, ohne_firma(COASE_AGENT="a1-po", **umgebung), clear=True), kern.im_kontext(None):
            k = kern.kontext()
        kern._VOM_LAUNCHER.clear()
        return k["beleg"], k["herkunft"]

    def ketten(self):
        selbst = os.getpid()
        return {"interaktiv": [(selbst, ["python3"]), (self.KIND, ["claude"]), (self.LAUNCHER, ["python3", "./firma", "stab"]), (self.BASH, ["bash"]),
                               (self.RELAY, ["Relay(701)"]), (self.LEADER, ["SessionLeader"]), (self.INIT, ["/init"]), (1, ["systemd"])],
                "takt": [(selbst, ["python3"]), (self.KIND, ["claude"]), (self.LAUNCHER, ["python3", "./firma", "takt"]), (self.SYSTEMD_USER, ["systemd", "--user"]),
                         (1, ["systemd"])]}

    @contextmanager
    def wsl(self, kette):
        with mock.patch.object(kern, "elternkette", return_value=kette), mock.patch.object(launcher, "prozess_start", side_effect=self.START.get), \
                mock.patch.object(kern, "betriebsart", return_value="wsl"), mock.patch.object(launcher, "boot_id", return_value=self.BOOT):
            yield

    def belege(self, pids):
        """(Beleg im Lauf, Beleg in der Sitzung) mit denselben PIDs und Startfeldern. `prozess.json` trägt wie unter WSL die Boot-ID, die Marke nicht."""
        lauf = self.beleg("laeufe/L-77/prozess.json", {"agent": "a1-po", "run": "L-77", "boot_id": self.BOOT, **pids}, COASE_RUN="L-77")[0]
        sitzung = self.beleg("sitzungen_aktiv/s-9.json", {"agent": "a1-po", "sitzung": "s-9", **pids}, COASE_SITZUNG="s-9")[0]
        return lauf, sitzung

    def test_s1_datei_allein_reicht_nicht_auch_in_der_wsl_kette(self):
        """k2: dieselben Dateien wie `BelegLauncher.test_datei_allein_reicht_nicht`, aber in der Kette unter WSL, in der PID 2 steht."""
        for name, kette in self.ketten().items():
            with self.wsl(kette):
                for pids in ({"launcher_pid": 1, "kind_pid": 2}, {"launcher_pid": self.fremd.pid, "kind_pid": self.tot}, {"launcher_pid": self.tot}, {},
                             {"launcher_pid": True}, {"launcher_pid": str(os.getpid())}, {"launcher_pid": 0, "kind_pid": -1}):
                    with self.subTest(kette=name, pids=pids):
                        self.assertEqual(self.belege(pids), ("umgebung", "umgebung"))

    def test_s2_gefaelschte_datei_mit_gemeinsamem_vorfahren_ist_kein_launcher(self):
        """k1, k2: Eine Datei, die einen gemeinsamen Vorfahren als `launcher_pid` oder `kind_pid` nennt, ist kein Beleg: ohne Startfeld, mit der Startzeit eines
        anderen Prozesses, mit einer erfundenen; ein Vorfahr von root (/init, Relay, SessionLeader) hat gar keine Startzeit, egal was die Datei sagt."""
        echt = self.START[self.LAUNCHER]
        for name, kette in self.ketten().items():
            with self.wsl(kette):
                for pid in self.VORFAHREN[name]:
                    for pids in ({"launcher_pid": pid}, {"kind_pid": pid}, {"launcher_pid": pid, "kind_pid": 1},
                                 {"launcher_pid": pid, "launcher_start_genau": echt}, {"kind_pid": pid, "kind_start_genau": echt},
                                 {"launcher_pid": pid, "launcher_start_genau": "proc:1"}, {"launcher_pid": pid, "launcher_start_genau": "laeuft"},
                                 {"launcher_pid": pid, "launcher_start_genau": ""}, {"launcher_pid": pid, "launcher_start_genau": 800},
                                 {"launcher_pid": pid, "launcher_start": "Sun Dec 13 08:00:00 2026"}):
                        with self.subTest(kette=name, pid=pid, pids=pids):
                            self.assertEqual(self.belege(pids), ("umgebung", "umgebung"))
                    if self.START[pid] is None:
                        for start in ("proc:0", "proc:150", "laeuft"):
                            with self.subTest(kette=name, pid=pid, root=start):
                                self.assertEqual(self.belege({"launcher_pid": pid, "launcher_start_genau": start, "kind_pid": pid, "kind_start_genau": start}),
                                                 ("umgebung", "umgebung"))

    def test_s3_echter_launcher_in_der_linux_attrappe_und_nur_mit_seiner_startzeit(self):
        """k1, k2: Der Launcher des Laufs oder sein Kind mit der Startzeit, die er geschrieben hat, trägt `launcher`, in beiden Ketten, auch wenn die Datei
        daneben einen gemeinsamen Vorfahren nennt. Dieselbe PID mit einer anderen Startzeit (wiedervergeben) und eine Datei aus einem anderen Systemstart
        tragen `umgebung`."""
        launcher_feld = {"launcher_pid": self.LAUNCHER, "launcher_start_genau": self.START[self.LAUNCHER]}
        kind_feld = {"kind_pid": self.KIND, "kind_start_genau": self.START[self.KIND]}
        for name, kette in self.ketten().items():
            with self.wsl(kette):
                for pids in (launcher_feld, {"launcher_pid": self.tot, **kind_feld}, {**launcher_feld, **kind_feld},
                             {**launcher_feld, "kind_pid": self.INIT}, {"launcher_pid": self.INIT, **kind_feld}):
                    with self.subTest(kette=name, echt=pids):
                        self.assertEqual(self.belege(pids), ("launcher", "launcher"))
                for pids in ({"launcher_pid": self.LAUNCHER, "launcher_start_genau": "proc:8999"}, {"kind_pid": self.KIND, "kind_start_genau": self.START[self.LAUNCHER]},
                             {"launcher_pid": self.LAUNCHER, "launcher_start_genau": self.START[self.KIND], "kind_pid": self.KIND, "kind_start_genau": "proc:1"}):
                    with self.subTest(kette=name, wiedervergeben=pids):
                        self.assertEqual(self.belege(pids), ("umgebung", "umgebung"))
                with self.subTest(kette=name, boot="fremd"):
                    self.assertEqual(self.beleg("laeufe/L-77/prozess.json", {"agent": "a1-po", "run": "L-77", **launcher_feld, "boot_id": "f" * 8 + self.BOOT[8:]},
                                                COASE_RUN="L-77"), ("umgebung", "lauf:L-77"))

    def test_s4_echter_launcher_im_echten_prozess(self):
        """k2 (Mac und Linux ohne Attrappe): Der Testprozess ist der Launcher, mit der Startzeit aus `launcher.startzeit` wie in `launcher.lauf` und
        `launcher.interaktiv`; unter Linux und WSL mit der Boot-ID. Dieselbe PID mit einer anderen Startzeit trägt `umgebung`."""
        boot = launcher.boot_id()
        eigen = {"launcher_pid": os.getpid(), **({"boot_id": boot} if boot is not None else {})}
        echt = launcher.startzeit(os.getpid())[1]
        self.assertTrue(echt)
        self.assertEqual(self.beleg("laeufe/L-77/prozess.json", {"agent": "a1-po", "run": "L-77", **eigen, "launcher_start_genau": echt}, COASE_RUN="L-77"),
                         ("launcher", "lauf:L-77"))
        self.assertEqual(self.beleg("sitzungen_aktiv/s-9.json", {"agent": "a1-po", "sitzung": "s-9", "launcher_pid": os.getpid(), "launcher_start_genau": echt},
                                    COASE_SITZUNG="s-9"), ("launcher", "sitzung:s-9"))
        for falsch in ("bsd:1.000000", "proc:1", echt + "0"):
            with self.subTest(falsch=falsch):
                self.assertEqual(self.beleg("laeufe/L-77/prozess.json", {"agent": "a1-po", "run": "L-77", **eigen, "launcher_start_genau": falsch}, COASE_RUN="L-77"),
                                 ("umgebung", "lauf:L-77"))

    def test_s5_ohne_startfeld_oder_unlesbar_ist_umgebung_ohne_abbruch(self):
        """k1: Eine alte Datei ohne genaues Startfeld (nur `launcher_start` im Format von `ps`, oder gar keines) und eine unlesbare Startzeit oder Boot-ID ergeben
        den Beleg `umgebung` wie eine unlesbare Kette, nie eine Ausnahme."""
        alt = {"agent": "a1-po", "run": "L-77", "launcher_pid": os.getpid()}
        self.assertEqual(self.beleg("laeufe/L-77/prozess.json", alt, COASE_RUN="L-77"), ("umgebung", "lauf:L-77"))
        self.assertEqual(self.beleg("laeufe/L-77/prozess.json", {**alt, "launcher_start": launcher.startzeit(os.getpid())[0]}, COASE_RUN="L-77"), ("umgebung", "lauf:L-77"))
        echt = {**alt, "launcher_start_genau": launcher.prozess_start(os.getpid())}
        with mock.patch.object(launcher, "prozess_start", side_effect=PermissionError(13, "zu")):
            self.assertEqual(self.beleg("laeufe/L-77/prozess.json", echt, COASE_RUN="L-77"), ("umgebung", "lauf:L-77"))
        with mock.patch.object(kern, "betriebsart", return_value="wsl"), mock.patch.object(launcher, "boot_id", side_effect=PermissionError(13, "zu")):
            self.assertEqual(self.beleg("laeufe/L-77/prozess.json", {**echt, "boot_id": self.BOOT}, COASE_RUN="L-77"), ("umgebung", "lauf:L-77"))

    def test_s6_pruefvermerk_des_stabs_bleibt_fail_closed(self):
        """k1: Die Handlung, die `launcher` verlangt (S-666), verweigert mit einer Datei ohne Startfeld (`nur_stab`); mit dem Startfeld des Launchers bucht sie."""
        vermerk = {"handlung": "einspielen", "gegenstand": "A-12", "urteil": "einverstanden", "grund": "Stand geprüft."}
        datei = kern.laufzeit() / "laeufe" / "L-79" / "prozess.json"
        for daten, gebucht in (({"launcher_pid": os.getpid()}, False), ({"launcher_pid": os.getpid(), "launcher_start_genau": launcher.prozess_start(os.getpid())}, True)):
            kern._VOM_LAUNCHER.clear()
            kern.json_schreiben(datei, {"run": "L-79", "agent": "stabs-agent", **daten})
            with self.subTest(gebucht=gebucht), mock.patch.dict(os.environ, ohne_firma(COASE_AGENT="stabs-agent", COASE_RUN="L-79"), clear=True), kern.im_kontext(None):
                antwort = nachweis.pruefvermerk_buchen(**vermerk)
                if gebucht:
                    self.ok(antwort)
                else:
                    self.nein(antwort, "nur_stab")
            kern._VOM_LAUNCHER.clear()
        self.assertEqual([e["beleg"] for e in self.kette() if e["art"] == "pruefvermerk" and e["ergebnis"] == "DECIDED"], ["launcher"])
