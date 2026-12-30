"""S-652 (Z-38, Etappe 3, Messzeit senken, Teil b): gestuft messen. Vor dem fertigen Bericht misst ein Messlauf nur die Auswahl aus dem Messplan der Story;
den fertigen Bericht nimmt die Plattform nur mit voller grüner Messung jeder Pflicht-Suite am Commit an, fordert sie selbst an und nimmt den vorgemerkten
Bericht bei Grün ohne neue Abgabe an. Zustimmungsläufe messen immer voll.

Der Prozessstart ist ersetzt (`prueflauf._laufen`, `parallel_suite.laufen`): Jeder Start meldet seine Prozesse und Argumente an und hält, bis der Test ihn
freigibt. Die Läufe gehen über `messlauf.messlauf_anfordern`, `backlog.bericht_abgeben`, `zustimmung.zustimmen`, `messlauf.ausfuehren` und
`zustimmung.testlauf`, also den Weg echter Mess- und Zustimmungsläufe; die Vollmessung beim Bericht entsteht nur über `bericht_abgeben`. Jeder Test der
Klasse `Gestuft` hat gleichzeitige Läufe aus zwei Stories, eine Vollmessung beim Bericht einer dritten und einen Zustimmungslauf unter dem Kern-Budget
(S-642). Ersetzt sind außerdem die Sandbox, der Export und `messlauf.modell_des_commits` (wie in `test_kernbudget.py`). Die Testkarte des Fixtures ist
JSON; `zustimmung._yaml_lesen` liest sie hier ohne PyYAML und gibt alles andere an den echten Leser weiter. Kein Ergebnis hängt an einer Dauer."""
import json
import threading
import time
import types
import unittest
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, schreibe_json
from test_kernbudget import alle_plaetze, fehlen_plaetze
from test_messlauf import MessTest, echte_daten, echte_organisation, modell_mit_messen

import backlog
import festpruefung
import kern
import kernbudget
import messlauf
import parallel_suite
import planung
import prueflauf
import takt
import vergabe
import werkstatt
import zustimmung

MELDEN = messlauf._melden  # S-717: die echte Meldung am Ende eines Laufs, vor jedem Ersatz
FRIST_S = 30  # nur gegen ein Hängen des Tests
BUDGET = 5
SUITEN = ["org-modell", "org-plattform", "org-plattform-2", "org-bootstrap"]
T = "plattformen/tests/"
KARTE = {
    "bereiche": [{"id": "alpha", "module": ["plattformen/alpha.py"], "tests": [T + "test_alpha.py", T + "test_kappa.py"]},
                 {"id": "beta", "module": ["plattformen/beta.py"], "tests": [T + "test_beta.py", T + "test_lambda.py"]}],
    "querschnitt": {"linter": ["operator/uebergabe/linter/test_lint.py"], "statisch": [T + "test_statisch.py"]},
}
# org-plattform (test_[a-j]*): alpha, beta, gamma; org-plattform-2 (test_[k-z]*): kappa, lambda, statisch. `gamma.py` steht in keinem Bereich.
DATEIEN = {"plattformen/alpha.py": "x = 1\n", "plattformen/beta.py": "x = 1\n", "plattformen/gamma.py": "x = 1\n",
           **{T + f"test_{n}.py": "x = 1\n" for n in ("alpha", "beta", "gamma", "kappa", "lambda", "statisch")},
           "operator/uebergabe/linter/test_lint.py": "x = 1\n", "bootstrap/tests/test_paket.py": "x = 1\n", "model/testkarte.yaml": json.dumps(KARTE)}
AUSWAHL_ALPHA = [("org-modell", []), ("org-plattform", [T + "test_alpha.py"]), ("org-plattform-2", [T + "test_kappa.py", T + "test_statisch.py"])]
AUSWAHL_BETA = [("org-modell", []), ("org-plattform", [T + "test_beta.py"]), ("org-plattform-2", [T + "test_lambda.py", T + "test_statisch.py"])]
GRUEN = ("gruen", "", "Ran 1 test in 0.001s\n\nOK\n")
ROT = ("rot", "exit 1", "FAIL: test_a (paket.Klasse.test_a)\nRan 1 test in 0.001s\n\nFAILED (failures=1)\n")


def modell_gestuft():
    """`modell_mit_messen` mit den vier Pflicht-Suiten in der Form der Organisation: zwei Suiten über denselben Testordner mit `prozesse: 4`."""
    m = modell_mit_messen()

    def suite(kennung, ordner, muster=None, prozesse=None):
        befehl = ["python3", "-m", "unittest", "discover", "-s", ordner, "-t", ordner, *(["-p", muster] if muster else [])]
        return {"id": kennung, "art": "test", "befehl": befehl, "zeitlimit_s": 60, "nur_vor_zustimmung": True, **({"prozesse": prozesse} if prozesse else {})}

    eigene = [suite("org-modell", "operator/uebergabe/linter", "test_*.py"), suite("org-plattform", "plattformen/tests", "test_[a-j]*.py", 4),
              suite("org-plattform-2", "plattformen/tests", "test_[k-z]*.py", 4), suite("org-bootstrap", "bootstrap/tests")]
    m["platforms"]["pruefungen"] = [p for p in m["platforms"]["pruefungen"] if p["id"] not in SUITEN] + eigene
    m["platforms"]["produkt_pruefungen"][0]["vor_zustimmung"] = list(SUITEN)
    return m


class Starts:
    """Der ersetzte Prozessstart: zählt die gleichzeitig gestarteten Testprozesse und hält die Argumente je Lauf fest."""

    def __init__(self):
        self.schloss = threading.Lock()
        self.laufend, self.hoechstens, self.prozesse, self.argumente, self.ergebnis, self.halten = {}, 0, {}, {}, {}, False

    def start(self, name, prozesse, argumente):
        halt = threading.Event()
        with self.schloss:
            self.laufend[name] = (prozesse, halt)
            self.prozesse.setdefault(name, []).append(prozesse)
            self.argumente.setdefault(name, []).append(list(argumente))
            self.hoechstens = max(self.hoechstens, sum(n for n, _ in self.laufend.values()))
            if not self.halten:
                halt.set()
        if not halt.wait(FRIST_S):
            raise AssertionError(f"{name} nie freigegeben")
        with self.schloss:
            del self.laufend[name]
        return self.ergebnis.get(name, GRUEN)

    def frei(self, name):
        self.laufend[name][1].set()

    def alle_frei(self):
        with self.schloss:
            self.halten = False
            for _, halt in self.laufend.values():
                halt.set()


class GestuftTest(MessTest):
    def setUp(self):
        super().setUp()
        schreibe_json(kern.modell_pfad(), modell_gestuft())
        self.starts = Starts()
        self.threads, self.fehler, self.ergebnisse, self.aufrufe = {}, [], {}, {}
        sandbox = mock.Mock(art="seatbelt")
        sandbox.return_value = True
        echt_yaml, echt_pruefen = zustimmung._yaml_lesen, prueflauf.commit_pruefen

        def einzellauf(art, argumente, baum, platz, zeitlimit, lesbar=()):
            return self.starts.start(threading.current_thread().name, 1, argumente)

        def parallel(eintrag, *rest, **benannt):
            if benannt.get("auch_eine") and eintrag.get("prozesse", 1) <= 1:  # S-849 (BF-444): ein Prozess fällt auf den seriellen Lauf zurück, wie bisher
                return None
            with alle_plaetze(eintrag["prozesse"]):  # S-1718
                return self.starts.start(threading.current_thread().name, eintrag["prozesse"], ["parallel", eintrag["id"]])

        def yaml_lesen(texte):
            try:
                return [json.loads(text) for text in texte]
            except ValueError:
                return echt_yaml(texte)

        def commit_pruefen(pruefung, produkt, commit, m, **mehr):  # unverändert durchgereicht; hält nur fest, womit der Lauf gerufen wurde
            self.aufrufe[threading.current_thread().name] = {"pruefung": pruefung, "commit": commit, **mehr}
            return echt_pruefen(pruefung, produkt, commit, m, **mehr)

        for ziel, name, ersatz in ((prueflauf, "_Sandbox", lambda temp: sandbox), (prueflauf, "_programm", lambda eintrag: ("python3", ())),
                                   (prueflauf, "_export", lambda *a: None), (prueflauf, "_laufen", einzellauf), (parallel_suite, "laufen", parallel),
                                   (prueflauf, "commit_pruefen", commit_pruefen), (messlauf, "modell_des_commits", lambda produkt, commit, modell: modell),
                                   (messlauf, "_melden", lambda *a: None), (zustimmung, "_yaml_lesen", yaml_lesen),
                                   (kernbudget, "budget", lambda m=None: BUDGET), (kernbudget, "TAKT_S", 0.01)):
            patcher = mock.patch.object(ziel, name, ersatz)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.alle_beenden)

    # --- Läufe ----------------------------------------------------------------

    def alle_beenden(self):
        ende = time.monotonic() + FRIST_S
        while any(t.is_alive() for t in self.threads.values()) and time.monotonic() < ende:
            self.starts.alle_frei()
            time.sleep(0.01)

    def bis(self, bedingung, was):
        ende = time.monotonic() + FRIST_S
        while not bedingung():
            self.assertLess(time.monotonic(), ende, f"nie erreicht: {was}; {self.fehler}")
            time.sleep(0.005)

    def wartende(self):
        return fehlen_plaetze(self.home / "laufzeit" / "kernbudget")

    def starten(self, kennung):
        """Führt einen angeforderten Lauf aus wie der Takt: ML-n über `messlauf.ausfuehren`, ZL-n über `zustimmung.testlauf`."""
        funktion = zustimmung.testlauf if kennung.startswith("ZL-") else messlauf.ausfuehren

        def arbeit():
            try:
                self.ergebnisse[kennung] = funktion(kennung)
            except BaseException as fehler:  # im Test sichtbar machen
                self.fehler.append(f"{kennung}: {fehler!r}")

        self.threads[kennung] = threading.Thread(target=arbeit, name=kennung, daemon=True)
        self.threads[kennung].start()

    def gestartet(self, *namen):
        self.bis(lambda: set(self.starts.laufend) == set(namen), f"laufend {namen}, ist {sorted(self.starts.laufend)}")

    def fertig(self, *kennungen):
        self.bis(lambda: all(k in self.ergebnisse for k in kennungen) or self.fehler, f"fertig {kennungen}")
        self.assertEqual(self.fehler, [])
        for kennung in kennungen:
            self.threads[kennung].join(FRIST_S)

    def laufen_lassen(self, *kennungen):
        """Ohne Halt, einer nach dem anderen."""
        for kennung in kennungen:
            self.starten(kennung)
            self.fertig(kennung)

    # --- Stories ---------------------------------------------------------------

    def basis(self):
        self.committen(self.repo, DATEIEN, "Basis mit Testkarte")

    def story(self, agent, aenderung):
        kennung, fence = self.story_gezogen(agent)
        with self.als(agent):
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(kennung, fence, "organisation"))["ordner"]
        return types.SimpleNamespace(id=kennung, fence=fence, agent=agent, ordner=ordner, commit=self.committen(ordner, aenderung))

    def berichten(self, s, text="fertig"):
        with self.als(s.agent):
            return backlog.bericht_abgeben(s.id, s.fence, text, ["commit"])

    def offene(self, story, commit=None):
        """{Prüfung: ML-n} der angeforderten vollen Läufe der Story."""
        return {z["pruefung"]: z["id"] for z in self.zeilen("messlaeufe")
                if z["story"] == story and z["zustand"] == "angefordert" and not z["auswahl"] and commit in (None, z["commit_hash"])}

    def plan(self, story):
        return [(z["pruefung"], messlauf._auswahl_lesen(z)) for z in self.zeilen("messlaeufe") if z["story"] == story]

    def arten(self, art):
        return [n["daten"] for n in self.kette() if n["art"] == art and n["ergebnis"] == "DECIDED"]

    def gewaehlt(self, kennung):
        """Die Testmodule, die der Prozessstart einer Teilmessung mit unittest bekam (`prueflauf.UNITTEST_AUSWAHL`, Startordner, Namen)."""
        (argumente,) = self.starts.argumente[kennung]
        self.assertEqual(argumente[:4], ["python3", "-c", prueflauf.UNITTEST_AUSWAHL, "plattformen/tests"])
        return argumente[4:]


class Gestuft(GestuftTest):
    """Die fünf Teilaussagen von k1 (b). Jeder Test läuft durch `betrieb`: zwei Stories mit Läufen vor dem Bericht, die Vollmessung beim Bericht einer
    dritten und ein Zustimmungslauf, gleichzeitig unter dem Kern-Budget."""

    def aufbau(self):
        """Eine Version mit angeforderten Zustimmungsläufen, dann der Hauptzweig mit Testkarte und drei Stories: a ändert `alpha.py`, b `beta.py`, c `alpha.py`."""
        version = self.version({"mandates/a1.md": "# neu\n"}, tests=None)
        bekannt = prueflauf.pruefungen(kern.modell())
        with kern.transaktion() as db:  # grüne Teilmessungen am Commit der Version: Für einen Zustimmungslauf zählen sie nie.
            for pid, datei in (("org-plattform", "test_alpha.py"), ("org-plattform-2", "test_kappa.py")):
                db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert, beendet, auswahl, "
                           "definition) VALUES (?, 'organisation', ?, 1, 'O1', ?, ?, 'gruen', 'o1-ut-1', ?, ?, ?, ?)",
                           (kern.neue_id(db, "ML"), f"S-{self.nummer}", version, pid, kern.jetzt_iso(), kern.jetzt_iso(), json.dumps([T + datei]),
                            prueflauf.definition_sha(bekannt[pid])))
        self.ausstehend = self.nein(self.zustimmen(version), "tests_ausstehend")["daten"]
        self.zl = {z["pruefung"]: z["id"] for z in self.zeilen("zustimmungslaeufe")}
        self.basis()
        self.a = self.story("a1-autor-1", {"plattformen/alpha.py": "x = 2\n"})
        self.b = self.story("a1-autor-2", {"plattformen/beta.py": "x = 2\n"})
        with mock.patch.object(vergabe, "offener_claim", return_value=""):  # S-458: Aufbau mit zwei Claims des a1-autor-1; die Grenze selbst prüft test_staffel
            self.c = self.story("a1-autor-1", {"plattformen/alpha.py": "x = 3\n"})
        self.teil_a = {x["pruefung"]: x["id"] for x in self.ok(self.anfordern(self.a.agent, self.a.id))["angefordert"]}
        self.teil_b = {x["pruefung"]: x["id"] for x in self.ok(self.anfordern(self.b.agent, self.b.id))["angefordert"]}
        return version

    def zeit_setzen(self, tabelle, kennung, sekunde):
        with kern.transaktion() as db:
            db.execute(f"UPDATE {tabelle} SET angefordert = ? WHERE id = ?", (f"2026-11-26T10:00:{sekunde:02d}+00:00", kennung))

    def betrieb(self, suiten=SUITEN):
        """Gleichzeitig: Zustimmungslauf org-plattform (4 Prozesse), Teilmessung der Story a (1), Vollmessung beim Bericht der Story c (4), Teilmessung der
        Story b (1), bei Budget 5. Danach alle übrigen Läufe. Verlangt: Der Bericht der Story c ist vorgemerkt, seine Vollmessung (`suiten`) angefordert."""
        voll = self.offene(self.c.id, self.c.commit)
        self.assertEqual(sorted(voll), sorted(suiten))
        zl, teil_a, voll_c, teil_b = self.zl["org-plattform"], self.teil_a["org-plattform"], voll["org-plattform"], self.teil_b["org-plattform"]
        for sekunde, (tabelle, kennung) in enumerate((("zustimmungslaeufe", zl), ("messlaeufe", teil_a), ("messlaeufe", voll_c), ("messlaeufe", teil_b)), 1):
            self.zeit_setzen(tabelle, kennung, sekunde)
        self.starts.halten = True
        self.starten(zl)
        self.gestartet(zl)
        self.starten(teil_a)
        self.gestartet(zl, teil_a)  # 4 + 1 = 5
        self.starten(voll_c)  # die Vollmessung beim Bericht braucht 4 Prozesse und wartet im Kern-Budget
        self.bis(lambda: self.wartende() == 1, "Vollmessung wartet")
        self.starten(teil_b)  # passte ins Budget, überholt die Vollmessung aber nicht
        self.bis(lambda: self.wartende() == 2, "Teilmessung b wartet")
        self.assertEqual(set(self.starts.laufend), {zl, teil_a})
        self.starts.frei(zl)
        self.gestartet(teil_a, voll_c)
        self.assertEqual(self.wartende(), 1)
        self.starts.frei(teil_a)
        self.gestartet(voll_c, teil_b)
        self.starts.alle_frei()
        self.fertig(zl, teil_a, voll_c, teil_b)
        rest = [k for gruppe in (self.zl, self.teil_a, self.teil_b, voll) for k in gruppe.values() if k not in self.ergebnisse]
        for kennung in rest:
            self.starten(kennung)
        self.fertig(*rest)
        self.assertEqual([k for k, e in self.ergebnisse.items() if e["status"] != "DECIDED"], [])
        self.assertLessEqual(self.starts.hoechstens, BUDGET)
        self.assertEqual((self.starts.prozesse[zl], self.starts.prozesse[voll_c], self.starts.prozesse[teil_a], self.starts.prozesse[teil_b]), ([4], [4], [1], [1]))
        return voll

    def test_vor_dem_fertigen_bericht_misst_ein_lauf_nur_die_auswahl(self):
        self.aufbau()
        antwort = self.ok(self.anfordern("a1-po", self.c.id))  # auch der T-PO misst vor dem Bericht nur die Auswahl
        self.assertEqual([(x["pruefung"], x.get("auswahl", [])) for x in antwort["angefordert"]], AUSWAHL_ALPHA)
        self.assertEqual(antwort["uebersprungen"], [{"pruefung": "org-bootstrap", "produkt": "organisation", "grund": "nicht_in_auswahl"}])
        self.assertEqual((self.plan(self.a.id), self.plan(self.b.id), self.plan(self.c.id)), (AUSWAHL_ALPHA, AUSWAHL_BETA, AUSWAHL_ALPHA))
        teil_c = {x["pruefung"]: x["id"] for x in antwort["angefordert"]}
        self.laufen_lassen(*teil_c.values())
        self.nein(self.berichten(self.c), "messplan_offen")
        self.betrieb(SUITEN[1:])  # org-modell ist am Commit schon voll und grün gemessen: Die Auswahl nennt jede seiner Testdateien
        # Was der Prozessstart bekam: je Story nur die gewählten Testmodule, nie die Suite.
        self.assertEqual((self.gewaehlt(self.teil_a["org-plattform"]), self.gewaehlt(self.teil_a["org-plattform-2"])), (["test_alpha"], ["test_kappa", "test_statisch"]))
        self.assertEqual((self.gewaehlt(self.teil_b["org-plattform"]), self.gewaehlt(self.teil_b["org-plattform-2"])), (["test_beta"], ["test_lambda", "test_statisch"]))
        self.assertEqual((self.gewaehlt(teil_c["org-plattform"]), self.gewaehlt(teil_c["org-plattform-2"])), (["test_alpha"], ["test_kappa", "test_statisch"]))
        for gruppe in (self.teil_a, self.teil_b, teil_c):
            for pid in ("org-plattform", "org-plattform-2"):
                with self.subTest(lauf=gruppe[pid]):
                    self.assertEqual(self.aufrufe[gruppe[pid]]["auswahl"], dict(AUSWAHL_ALPHA + AUSWAHL_BETA if gruppe is self.teil_b else AUSWAHL_ALPHA)[pid])
                    zeile = self.zeile(gruppe[pid])
                    self.assertTrue(zeile["auswahl"], "als Teilmessung gekennzeichnet")
                    self.assertEqual(zeile["zustand"], "gruen")
        # Keine Story hat vor dem Bericht eine ganze Suite über plattformen/tests oder org-bootstrap gemessen.
        vor_bericht = [z for z in self.zeilen("messlaeufe") if z["id"] in {*self.teil_a.values(), *self.teil_b.values(), *teil_c.values()}]
        self.assertEqual(sorted({z["pruefung"] for z in vor_bericht if not z["auswahl"]}), ["org-modell"])
        self.assertEqual(sorted({z["pruefung"] for z in vor_bericht}), ["org-modell", "org-plattform", "org-plattform-2"])

    def test_eine_genannte_pruefung_misst_vor_dem_bericht_nur_ihren_teil(self):
        self.aufbau()
        with self.als(self.c.agent):
            teil = self.ok(messlauf.messlauf_anfordern(self.c.id, "org-plattform-2"))
            daten = self.nein(messlauf.messlauf_anfordern(self.c.id, "org-bootstrap"), "nichts_anzufordern")["daten"]
        self.assertEqual([(x["pruefung"], x["auswahl"]) for x in teil["angefordert"]], [AUSWAHL_ALPHA[2]])
        self.assertEqual(daten["uebersprungen"], [{"pruefung": "org-bootstrap", "produkt": "organisation", "grund": "nicht_in_auswahl"}])
        self.laufen_lassen(teil["id"])
        self.assertEqual(self.gewaehlt(teil["id"]), ["test_kappa", "test_statisch"])
        self.assertEqual(self.zeile(teil["id"])["zustand"], "gruen")
        self.nein(self.berichten(self.c), "messplan_offen")
        self.betrieb()  # die grüne Teilmessung von org-plattform-2 ersetzt dessen Vollmessung nicht

    def test_die_auswahl_hat_in_beiden_suiten_echt_weniger_testdateien_als_die_suite(self):
        """Die Stories a, b und c ändern je ein einzelnes Modul mit Eintrag in der Testkarte."""
        self.aufbau()
        self.nein(self.berichten(self.c), "messplan_offen")
        self.betrieb()
        bekannt = prueflauf.pruefungen(kern.modell())
        for s, teile in ((self.a, self.teil_a), (self.b, self.teil_b)):
            dateien = self.git(self.repo, "ls-tree", "-r", "--name-only", s.commit).splitlines()
            for pid in ("org-plattform", "org-plattform-2"):
                with self.subTest(story=s.id, suite=pid):
                    start, muster = prueflauf.unittest_teile(bekannt[pid])
                    suite = {d for d in dateien if prueflauf.unittest_testdatei(d, start, muster)}
                    gewaehlt = set(messlauf._auswahl_lesen(self.zeile(teile[pid])))
                    self.assertGreaterEqual(len(suite), 3)
                    self.assertTrue(gewaehlt and gewaehlt < suite, (gewaehlt, suite))
                    self.assertEqual(len(self.gewaehlt(teile[pid])), len(gewaehlt))  # so viele Testmodule bekam der Prozessstart
                    self.assertLess(len(self.gewaehlt(teile[pid])), len(suite))

    def test_fertig_verweigert_ohne_volle_gruene_messung_jeder_pflicht_suite_am_commit(self):
        self.aufbau()
        c = self.c
        teil_c = [x["id"] for x in self.ok(self.anfordern(c.agent, c.id))["angefordert"]]
        self.laufen_lassen(*teil_c)
        self.assertEqual({self.zeile(k)["zustand"] for k in teil_c}, {"gruen"})

        def nicht_angenommen():
            self.assertEqual((self.eintrag(c.id)["bericht_fertig"], [b for b in self.zeilen("berichte") if b["eintrag"] == c.id]), (0, []))

        with self.subTest(fall="ein grüner Auswahl-Lauf reicht nicht"):
            # org-plattform und org-plattform-2 haben am Commit eine grüne Teilmessung, org-bootstrap hat keine Messung; org-modell lief als ganze Suite.
            daten = self.nein(self.berichten(c), "messplan_offen")["daten"]
            self.assertEqual([(x["pruefung"], x["commit"], x.get("auswahl")) for x in daten["laeufe"]], [(pid, c.commit, None) for pid in SUITEN[1:]])
            nicht_angenommen()
            self.nein(self.berichten(c), "messlauf_offen")
        with self.subTest(fall="eine volle grüne Messung an einem anderen Commit reicht nicht"):
            for kennung in self.offene(c.id).values():  # nur der Zustand ist gesetzt: Die Zeilen stammen aus `bericht_abgeben`
                self.setzen(kennung, zustand="gruen")
            alt, c.commit = c.commit, self.committen(c.ordner, {"plattformen/alpha.py": "x = 4\n"})
            with kern.lesen() as db:
                self.assertEqual(messlauf.vollmessung_stand(db, [("organisation", alt, pid, []) for pid in SUITEN])["fehlt"], [])
            daten = self.nein(self.berichten(c), "messplan_offen")["daten"]
            self.assertEqual([(x["pruefung"], x["commit"]) for x in daten["laeufe"]], [(pid, c.commit) for pid in SUITEN])
            nicht_angenommen()
        for fehlt in SUITEN:
            with self.subTest(fall="jede Pflicht-Suite", suite=fehlt):
                offen = self.offene(c.id, c.commit)
                for pid, kennung in offen.items():
                    if pid != fehlt:
                        self.setzen(kennung, zustand="gruen")
                self.nein(self.berichten(c), "messlauf_offen")
                self.setzen(offen[fehlt], zustand="fehler", grund="lauf_abgebrochen")  # Infrastruktur ist kein Ergebnis
                daten = self.nein(self.berichten(c), "messplan_offen")["daten"]
                self.assertEqual([(x["pruefung"], x["commit"]) for x in daten["laeufe"]], [(fehlt, c.commit)])
                # Eine übernommene Zeile (S-707) ist nicht am Commit gemessen.
                self.setzen(daten["laeufe"][0]["id"], zustand="gruen", ursprung=offen[fehlt])
                daten = self.nein(self.berichten(c), "messplan_offen")["daten"]
                self.assertEqual([(x["pruefung"], x["commit"]) for x in daten["laeufe"]], [(fehlt, c.commit)])
                nicht_angenommen()
                c.commit = self.committen(c.ordner, {"plattformen/alpha.py": f"x = '{fehlt}'\n"})
                self.setzen(daten["laeufe"][0]["id"], zustand="fehler", grund="lauf_abgebrochen")
                self.nein(self.berichten(c), "messplan_offen")
        with self.subTest(fall="ein roter Lauf verweigert messplan_rot"):
            offen = self.offene(c.id, c.commit)
            for pid, kennung in offen.items():
                # S-824: eine Suite aus der Auswahl der Story (alpha.py: org-modell, org-plattform, org-plattform-2); org-bootstrap läge außerhalb
                self.setzen(kennung, zustand="gruen" if pid != "org-plattform" else "rot", grund="" if pid != "org-plattform" else "exit 1")
            daten = self.nein(self.berichten(c), "messplan_rot")["daten"]
            self.assertEqual([(x["id"], x["pruefung"], x["zustand"]) for x in daten["laeufe"]], [(offen["org-plattform"], "org-plattform", "rot")])
            nicht_angenommen()
        c.commit = self.committen(c.ordner, {"plattformen/alpha.py": "x = 5\n"})
        self.nein(self.berichten(c), "messplan_offen")
        voll = self.betrieb()
        self.assertEqual(self.eintrag(c.id)["bericht_fertig"], 1)
        self.assertEqual([self.zeile(k)["commit_hash"] for k in voll.values()], [c.commit] * 4)

    def test_die_plattform_fordert_die_vollmessung_an_und_nimmt_den_bericht_bei_gruen_ohne_neue_abgabe_an(self):
        self.aufbau()
        c = self.c
        daten = self.nein(self.berichten(c, "Bericht der Story c"), "messplan_offen")["daten"]
        self.assertTrue(daten["vorgemerkt"])
        self.assertEqual([(x["pruefung"], x["commit"], x.get("auswahl")) for x in daten["laeufe"]], [(pid, c.commit, None) for pid in SUITEN])
        angefordert = [n for n in self.arten("messlauf.angefordert") if n["story"] == c.id]
        self.assertEqual([(n["pruefung"], n.get("messplan"), n["angefordert_von"], n.get("auswahl")) for n in angefordert],
                         [(pid, True, c.agent, None) for pid in SUITEN])
        (merk,) = self.zeilen("bericht_vormerkungen")
        self.assertEqual((merk["story"], merk["agent"], merk["fence"], merk["zusammenfassung"]), (c.id, c.agent, c.fence, "Bericht der Story c"))
        self.assertEqual([n["laeufe"] for n in self.arten("messlauf.bericht_vorgemerkt")], [[x["id"] for x in daten["laeufe"]]])
        self.assertEqual((self.eintrag(c.id)["bericht_fertig"], [b for b in self.zeilen("berichte") if b["eintrag"] == c.id]), (0, []))
        abgaben = len([n for n in self.kette() if n["art"] == "backlog.bericht_abgeben"])
        voll = self.betrieb()
        # Angenommen ohne neue Abgabe: Seit der Weigerung hat kein Agent `bericht_abgeben` gerufen.
        (bericht,) = [b for b in self.zeilen("berichte") if b["eintrag"] == c.id]
        self.assertEqual((bericht["agent"], bericht["fence"], bericht["zusammenfassung"], json.loads(bericht["belege"]), bericht["fertig"]),
                         (c.agent, c.fence, "Bericht der Story c", ["commit"], 1))
        eintrag = self.eintrag(c.id)
        self.assertEqual((eintrag["bericht_fertig"], eintrag["status"], eintrag["claim_agent"]), (1, "in_arbeit", c.agent))
        self.assertEqual(self.zeilen("bericht_vormerkungen"), [])
        self.assertEqual([(z["produkt"], z["commit_hash"], z["bericht"]) for z in self.zeilen("berichtsstaende") if z["story"] == c.id],
                         [("organisation", c.commit, bericht["id"])])
        zeilen = [n for n in self.kette() if n["art"] == "backlog.bericht_abgeben"]
        self.assertEqual(len(zeilen), abgaben + 1)
        self.assertEqual((zeilen[-1]["ergebnis"], zeilen[-1]["daten"]["bericht"], sorted(zeilen[-1]["daten"]["vollmessung"]), zeilen[-1]["daten"]["stand"]),
                         ("DECIDED", bericht["id"], sorted(voll.values()), {"organisation": c.commit}))
        self.assertEqual({self.zeile(k)["zustand"] for k in voll.values()}, {"gruen"})
        self.assertEqual([self.ergebnisse[k].get("daten", {}).get("bericht") for k in voll.values() if self.ergebnisse[k].get("daten", {}).get("bericht")],
                         [{"bericht": bericht["id"]}])
        # Auch die Vollmessung beim Bericht lief unter dem Kern-Budget: mit allen 4 Prozessen, erst nach dem Warten, nie über dem Budget (`betrieb`).
        self.assertEqual((self.starts.argumente[voll["org-plattform"]], self.starts.argumente[voll["org-plattform-2"]]),
                         ([["parallel", "org-plattform"]], [["parallel", "org-plattform-2"]]))
        self.assertNotIn("auswahl", self.aufrufe[voll["org-plattform"]])
        self.nein(self.berichten(c), "bericht_bereits_fertig")
        # Die Stories a und b haben nur Teilmessungen: Für sie gibt es keinen Bericht.
        self.assertEqual((self.eintrag(self.a.id)["bericht_fertig"], self.eintrag(self.b.id)["bericht_fertig"]), (0, 0))

    def test_zustimmungslaeufe_messen_immer_alle_pflicht_suiten_voll(self):
        version = self.aufbau()
        self.assertEqual((self.ausstehend["pruefungen"], sorted(self.zl), [z["commit_hash"] for z in self.zeilen("zustimmungslaeufe")]),
                         (SUITEN, sorted(SUITEN), [version] * 4), "die grünen Teilmessungen am Commit ersetzen keinen Zustimmungslauf")
        self.nein(self.berichten(self.c), "messplan_offen")
        self.betrieb()
        with kern.lesen() as db:
            self.assertNotIn("auswahl", [z["name"] for z in db.execute("PRAGMA table_info(zustimmungslaeufe)")])
        for pid in SUITEN:
            with self.subTest(suite=pid):
                self.assertEqual(self.aufrufe[self.zl[pid]], {"pruefung": pid, "commit": version})  # ohne Auswahl, ohne neue Fälle
        self.assertEqual((self.starts.argumente[self.zl["org-plattform"]], self.starts.prozesse[self.zl["org-plattform"]]), ([["parallel", "org-plattform"]], [4]))
        self.assertEqual((self.starts.argumente[self.zl["org-plattform-2"]], self.starts.prozesse[self.zl["org-plattform-2"]]), ([["parallel", "org-plattform-2"]], [4]))
        bekannt = prueflauf.pruefungen(kern.modell())
        for pid in ("org-modell", "org-bootstrap"):
            self.assertEqual(self.starts.argumente[self.zl[pid]], [["python3", *bekannt[pid]["befehl"][1:]]])
        self.assertEqual([(z["pruefung"], z["zustand"], z["messlauf"]) for z in self.zeilen("zustimmungslaeufe")], [(pid, "gruen", "") for pid in SUITEN])


class Vormerkung(GestuftTest):
    """Was mit dem vorgemerkten Bericht geschieht, wenn die Vollmessung nicht grün endet. Ohne gleichzeitige Läufe."""

    def setUp(self):
        super().setUp()
        self.basis()
        self.c = self.story("a1-autor-1", {"plattformen/alpha.py": "x = 2\n"})
        self.misst_t_ut()  # S-445 (Fall 13): Jeder Verfallsgrund unten läuft mit einem Kriterium, das der T-UT misst

    def mit_stufe(self, stufe):
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET stufe = ? WHERE eintrag = ? AND schluessel = 's1'", (stufe, self.c.id))

    def abgeben(self, wert=None):
        messungen = None if wert is None else {"s1": {"status": "erfuellt", "wert": wert, "beleg": f"ML-{wert}"}}
        with self.als(self.c.agent):
            return backlog.bericht_abgeben(self.c.id, self.c.fence, "fertig", ["commit"], messungen=messungen)

    def werte(self):
        return [(z["version"], z["wert"], z["beleg"]) for z in self.zeilen("schritt_bindungen")]

    def test_neue_fassung_waehrend_der_vormerkung(self):
        """S-445 (Fälle 11, 12): Gebunden wird die Fassung der Abgabe, nie die neue. `lesen` zeigt bei offener Vormerkung kein Ergebnis."""
        self.nein(self.abgeben(), "messplan_offen")
        voll = {x["id"] for x in self.zeilen("messlaeufe")}
        with self.als(self.c.agent):
            self.ok(backlog.lesen(self.c.id))
        self.assertEqual((self.zeilen("schritt_bindungen"), self.zeilen("kriterium_ergebnisse")), ([], []))
        with kern.transaktion() as db:
            zeile = dict(db.execute("SELECT * FROM kriterien WHERE eintrag = ? AND schluessel = 's1' ORDER BY version DESC LIMIT 1", (self.c.id,)).fetchone())
            alt = zeile["version"]
            zeile.update(version=alt + 1)
            db.execute(f"INSERT INTO kriterien ({', '.join(zeile)}) VALUES ({', '.join('?' * len(zeile))})", tuple(zeile.values()))
        self.laufen_lassen(*sorted(voll))
        self.assertEqual([v for v, _, _ in self.werte()], [alt])

    def test_nach_der_vormerkung_wird_nichts_geerbt(self):
        """S-445 (Fälle 14, 15): Nur die zweite Angabe zählt; ohne Angabe verweigert soll."""
        self.mit_stufe("soll")
        self.nein(self.abgeben("1"), "messplan_offen")
        self.nein(self.abgeben("2"), "messlauf_offen")  # solange die Vollmessung läuft, ersetzt nichts die Vormerkung
        for lauf in self.zeilen("messlaeufe"):  # beendet ohne `bericht_nach_vollmessung`, wie nach einem Absturz: die Vormerkung steht noch
            self.setzen(lauf["id"], zustand="gruen")
        self.nein(self.abgeben(), "messung_fehlt")
        self.assertEqual(self.zeilen("schritt_bindungen"), [])
        self.ok(self.abgeben("2"))
        self.assertEqual([(w, b) for _, w, b in self.werte()], [("2", "ML-2")])

    def test_neuer_fence_nimmt_den_alten_wert_nicht_mit(self):
        """S-445 (Fälle 19, S4): derselbe Agent mit neuem Fence."""
        self.mit_stufe("soll")
        self.nein(self.abgeben("1"), "messplan_offen")
        laeufe = [x["id"] for x in self.zeilen("messlaeufe")]
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET fence = fence + 1 WHERE id = ?", (self.c.id,))
        self.laufen_lassen(*laeufe)
        self.assertEqual(self.zeilen("schritt_bindungen"), [])
        self.c.fence += 1
        self.nein(self.abgeben(), "messung_fehlt")
        self.ok(self.abgeben("2"))
        self.assertEqual([(w, b) for _, w, b in self.werte()], [("2", "ML-2")])

    def vorgemerkt(self):
        daten = self.nein(self.berichten(self.c), "messplan_offen")["daten"]
        return {x["pruefung"]: x["id"] for x in daten["laeufe"]}

    def verworfen(self):
        return [(n["story"], n["grund"]) for n in self.arten("messlauf.bericht_vormerkung_verworfen")]

    def nicht_angenommen(self):
        eintrag = self.eintrag(self.c.id)
        self.assertEqual((eintrag["bericht_fertig"], eintrag["status"], eintrag["claim_agent"], eintrag["runde"]), (0, "gezogen", self.c.agent, 1))
        self.assertEqual((self.zeilen("berichte"), self.zeilen("bericht_vormerkungen"), self.zeilen("berichtsstaende")), ([], [], []))
        self.assertEqual(self.zeilen("schritt_bindungen"), [])

    def test_schrittbindung_erst_bei_der_annahme(self):
        """S-445 (Fälle 11, 13, 41): Die Vormerkung trägt die Daten der Abgabe; gebunden wird erst der angenommene Bericht. Ohne diese Daten (Bestand) nie."""
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET misst = 'T-UT' WHERE eintrag = ? AND schluessel = 's1'", (self.c.id,))
        for bestand in (False, True):
            voll = self.vorgemerkt()
            self.assertEqual(self.zeilen("schritt_bindungen"), [])
            self.assertEqual(self.zeilen("kriterium_ergebnisse"), [])
            if bestand:
                with kern.transaktion() as db:
                    db.execute("UPDATE bericht_vormerkungen SET schritt = '' WHERE story = ?", (self.c.id,))
            self.laufen_lassen(*voll.values())
            (bericht,) = self.zeilen("berichte")
            gebunden = [(z["schritt"], z["schluessel"], z["person"], json.loads(z["stand"])) for z in self.zeilen("schritt_bindungen")]
            self.assertEqual(gebunden, [] if bestand else [(bericht["id"], "s1", self.c.agent, {"organisation": self.c.commit})])
            if not bestand:  # neue Runde mit neuem Commit für den Bestandsfall
                with self.als("a1-po"):
                    self.ok(backlog.zurueckgeben(self.c.id, "noch einmal", ursache="bau"))
                with kern.transaktion() as db:
                    db.execute("DELETE FROM berichte WHERE eintrag = ?", (self.c.id,))
                    db.execute("DELETE FROM schritt_bindungen")
                with self.als("a1-autor-2"):
                    self.c.fence = self.ok(backlog.ziehen(self.c.id))["fence"]
                self.c.agent = "a1-autor-2"
                with self.als(self.c.agent):
                    self.ok(backlog.arbeitsbaum_anlegen(self.c.id, self.c.fence, "organisation"))
                self.c.commit = self.committen(self.c.ordner, {"plattformen/alpha.py": "x = 4\n"})

    def misst_t_ut(self):
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET misst = 'T-UT' WHERE eintrag = ? AND schluessel = 's1'", (self.c.id,))

    def test_abweichender_stand_wird_nicht_gebunden(self):
        """S-445 (H2): Weicht der festgehaltene Stand der Abgabe vom Stand bei der Annahme ab, verfällt die Vormerkung."""
        self.misst_t_ut()
        voll = self.vorgemerkt()
        with kern.transaktion() as db:
            angaben = json.loads(db.execute("SELECT schritt FROM bericht_vormerkungen WHERE story = ?", (self.c.id,)).fetchone()[0])
            angaben["stand"] = {"organisation": "a" * 40}
            db.execute("UPDATE bericht_vormerkungen SET schritt = ? WHERE story = ?", (json.dumps(angaben), self.c.id))
        self.laufen_lassen(*voll.values())
        self.assertEqual(self.verworfen(), [(self.c.id, "neuer_commit")])
        self.assertEqual((self.zeilen("schritt_bindungen"), self.zeilen("kriterium_ergebnisse")), ([], []))
        self.nicht_angenommen()

    def test_verfallene_vormerkung_hinterlaesst_keine_bindung(self):
        """S-445 (Fall 13, S3)."""
        self.misst_t_ut()
        voll = self.vorgemerkt()
        self.starts.ergebnis[voll["org-plattform-2"]] = ROT
        self.laufen_lassen(*voll.values())
        self.assertEqual((self.zeilen("schritt_bindungen"), self.zeilen("kriterium_ergebnisse")), ([], []))
        self.nicht_angenommen()

    def test_rote_vollmessung_laesst_die_story_in_arbeit(self):
        voll = self.vorgemerkt()
        self.starts.ergebnis[voll["org-plattform-2"]] = ROT
        self.laufen_lassen(*voll.values())
        self.assertEqual(self.verworfen(), [(self.c.id, "vollmessung_rot")])
        self.nicht_angenommen()
        self.assertEqual(self.ergebnisse[voll["org-bootstrap"]]["daten"]["bericht"], {"verworfen": "vollmessung_rot"})
        daten = self.nein(self.berichten(self.c), "messplan_rot")["daten"]
        self.assertEqual([(x["id"], x["zustand"]) for x in daten["laeufe"]], [(voll["org-plattform-2"], "rot")])
        # Nach der Korrektur am neuen Commit: neue Vollmessung, grün, angenommen.
        self.c.commit = self.committen(self.c.ordner, {"plattformen/alpha.py": "x = 3\n"})
        neu = self.vorgemerkt()
        self.laufen_lassen(*neu.values())
        self.assertEqual((self.eintrag(self.c.id)["bericht_fertig"], len(self.zeilen("berichte"))), (1, 1))

    def test_ein_neuer_commit_verwirft_die_laufende_vollmessung(self):
        voll = self.vorgemerkt()
        laufend = voll["org-plattform"]
        self.starts.halten = True
        self.starten(laufend)
        self.gestartet(laufend)
        self.schreiben(self.c.ordner, {"plattformen/alpha.py": "x = 3\n"})
        with self.als(self.c.agent), mock.patch.object(festpruefung, "pruefen", return_value=[]):
            neu = self.ok(werkstatt.commit_erstellen(self.c.id, self.c.fence, "organisation", "Korrektur"))["commit"]
        self.assertEqual({(z["zustand"], z["grund"]) for z in self.zeilen("messlaeufe")}, {("fehler", "abgeloest")})
        self.assertEqual(self.arten("messlauf.vollmessung_verworfen"), [{"story": self.c.id, "grund": "neuer_commit", "laeufe": list(voll.values())}])
        self.assertTrue(messlauf.ist_abgeloest(laufend), "der laufende Prozess bricht über prueflauf.ABBRUCH ab")
        self.starts.alle_frei()
        self.fertig(laufend)
        self.assertTrue(self.ergebnisse[laufend]["daten"]["verspaetet"])
        self.nicht_angenommen()
        self.c.commit = neu
        neue = self.vorgemerkt()
        self.assertEqual({self.zeile(k)["commit_hash"] for k in neue.values()}, {neu})
        self.laufen_lassen(*neue.values())
        self.assertEqual(self.eintrag(self.c.id)["bericht_fertig"], 1)
        self.assertEqual([z["commit_hash"] for z in self.zeilen("berichtsstaende")], [neu])

    def test_ein_commit_am_werkzeug_vorbei_verwirft_die_vormerkung_bei_gruen(self):
        voll = self.vorgemerkt()
        self.committen(self.c.ordner, {"plattformen/alpha.py": "x = 3\n"})
        self.laufen_lassen(*voll.values())
        self.assertEqual({self.zeile(k)["zustand"] for k in voll.values()}, {"gruen"})
        self.assertEqual(self.verworfen(), [(self.c.id, "neuer_commit")])
        self.nicht_angenommen()

    def test_ein_arbeitsbaum_in_einem_weiteren_produkt_nach_der_vormerkung_wird_nicht_angenommen(self):
        """Nacharbeit zu S-652, Runde 2 (Befund 7 der blinden Prüfung): Der vorgemerkte Plan kennt nur die Arbeitsbäume der Abgabe. Entsteht während der
        Vollmessung ein Arbeitsbaum in einem weiteren Produkt mit Pflicht-Suiten, schriebe die Annahme dessen Commit ungemessen in `berichtsstaende`.
        Die Plattform nimmt nicht an (`neuer_commit`); die neue Abgabe fordert die Vollmessung für das weitere Produkt an."""
        m = modell_gestuft()
        m["platforms"]["produkt_pruefungen"].append({"produkt": "zweit", "pruefungen": ["unittest"], "vor_zustimmung": ["org-modell"], "quelle": "Test"})
        next(t for t in m["teams"] if t["id"] == "A1")["produkte"] = ["organisation", "zweit"]
        schreibe_json(kern.modell_pfad(), m)
        repo = self.home / "produkte" / "zweit"
        repo.mkdir(parents=True)
        self.git(repo, "init", "--quiet", "-b", "main")
        zweit = self.committen(repo, {"README.md": "zweit\n"}, "Start")
        voll = self.vorgemerkt()
        self.assertEqual(list(voll), list(SUITEN))
        with self.als(self.c.agent):
            self.ok(backlog.arbeitsbaum_anlegen(self.c.id, self.c.fence, "zweit"))
        self.assertEqual({b["produkt"]: b["commit"] for b in prueflauf.koepfe(self.c.id)}, {"organisation": self.c.commit, "zweit": zweit},
                         "beide Arbeitsbäume gültig: Nur der Vergleich mit dem Plan fängt den neuen")
        self.laufen_lassen(*voll.values())
        self.assertEqual({self.zeile(k)["zustand"] for k in voll.values()}, {"gruen"})
        self.assertEqual(self.verworfen(), [(self.c.id, "neuer_commit")])
        self.nicht_angenommen()
        neu = self.nein(self.berichten(self.c), "messplan_offen")["daten"]["laeufe"]
        self.assertEqual([(x["pruefung"], x["produkt"], x["commit"]) for x in neu], [("org-modell", "zweit", zweit)])
        self.laufen_lassen(neu[0]["id"])
        self.assertEqual((self.eintrag(self.c.id)["bericht_fertig"], len(self.zeilen("berichte"))), (1, 1))
        self.assertEqual({z["produkt"]: z["commit_hash"] for z in self.zeilen("berichtsstaende")}, {"organisation": self.c.commit, "zweit": zweit})

    def test_ohne_ergebnis_und_mit_anderem_claim_wird_nicht_angenommen(self):
        voll = self.vorgemerkt()
        self.laufen_lassen(*[k for pid, k in voll.items() if pid != "org-bootstrap"])
        self.assertEqual(self.zeilen("berichte"), [])
        self.assertTrue(messlauf.aufgeben(voll["org-bootstrap"]))  # wie der Takt nach MAX_VERSUCHE
        self.assertEqual(self.verworfen(), [(self.c.id, "vollmessung_ohne_ergebnis")])
        self.nicht_angenommen()
        neu = self.vorgemerkt()
        self.assertEqual(list(neu), ["org-bootstrap"])
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET fence = fence + 1 WHERE id = ?", (self.c.id,))
        self.laufen_lassen(*neu.values())
        self.assertEqual(self.verworfen()[-1], (self.c.id, "claim_geaendert"))
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET fence = fence - 1 WHERE id = ?", (self.c.id,))
        self.nicht_angenommen()
        # Liegt die volle grüne Messung schon vor, speichert die Abgabe den Bericht sofort.
        self.ok(self.berichten(self.c))
        self.assertEqual(self.eintrag(self.c.id)["bericht_fertig"], 1)

    # --- S-717: Der Claim läuft während der Vollmessung ab ---------------------

    def claim_ablaufen(self):
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET claim_ablauf = ? WHERE id = ?", (kern.in_minuten(-1), self.c.id))

    def takt_lage(self):
        """(Arbeit an der Story c, Gründe ihrer Übersprünge) eines Durchgangs, ohne etwas zu starten."""
        arbeit, uebersprungen = takt.faellige_arbeit()
        return ([a["art"] for a in arbeit if a["gegenstand"] == self.c.id],
                [u["grund"] for u in uebersprungen if u["gegenstand"] == self.c.id])

    def nachrichten_an_umsetzer(self):
        return [n for n in self.zeilen("nachrichten") if n["an"] == self.c.agent and n["vorgang"] == self.c.id]

    def test_abgelaufener_claim_und_gruene_vollmessung_ergeben_den_fertigen_bericht(self):
        voll = self.vorgemerkt()
        self.claim_ablaufen()
        self.laufen_lassen(*voll.values())
        self.assertEqual({self.zeile(k)["zustand"] for k in voll.values()}, {"gruen"})
        (bericht,) = self.zeilen("berichte")
        self.assertEqual((bericht["agent"], bericht["fence"], bericht["fertig"]), (self.c.agent, self.c.fence, 1))
        eintrag = self.eintrag(self.c.id)
        self.assertEqual((eintrag["bericht_fertig"], eintrag["status"], eintrag["claim_agent"], eintrag["fence"], eintrag["runde"]),
                         (1, "in_arbeit", self.c.agent, self.c.fence, 1))
        self.assertEqual([(z["produkt"], z["commit_hash"]) for z in self.zeilen("berichtsstaende")], [("organisation", self.c.commit)])
        self.assertEqual((self.verworfen(), self.zeilen("bericht_vormerkungen")), ([], []))
        self.assertEqual(self.ergebnisse[voll["org-bootstrap"]]["daten"]["bericht"], {"bericht": bericht["id"]})
        self.assertNotIn("umsetzung", self.takt_lage()[0])

    def test_abgelaufener_claim_mit_offener_vorgaengerin_ergibt_den_fertigen_bericht(self):
        vorher = self.story("a1-autor-2", {"plattformen/beta.py": "x = 2\n"})
        voll = self.vorgemerkt()
        with kern.transaktion() as db:
            db.execute("INSERT INTO story_vorgaenger (story, vorgaengerin, von, ts) VALUES (?, ?, 'a1-po', 't')", (self.c.id, vorher.id))
        self.claim_ablaufen()
        self.laufen_lassen(*voll.values())
        with kern.lesen() as db:
            self.assertEqual(planung.vorgaenger_offen(db, self.c.id), [vorher.id])
        self.assertEqual((self.eintrag(self.c.id)["bericht_fertig"], [b["eintrag"] for b in self.zeilen("berichte")]), (1, [self.c.id]))

    def test_waehrend_der_vollmessung_weckt_nach_ablauf_niemand_den_umsetzer(self):
        voll = self.vorgemerkt()
        self.claim_ablaufen()
        with mock.patch.object(messlauf, "_melden", MELDEN):  # die echte Meldung; `GestuftTest` ersetzt sie sonst
            for kennung in voll.values():
                with self.subTest(vor=kennung):
                    self.assertEqual(self.takt_lage(), ([], ["messlauf"]))
                self.laufen_lassen(kennung)
        self.assertEqual(self.nachrichten_an_umsetzer(), [])
        self.assertEqual(self.eintrag(self.c.id)["bericht_fertig"], 1)
        self.assertNotIn("umsetzung", self.takt_lage()[0])

    def test_der_takt_holt_eine_liegengebliebene_annahme_nach(self):
        """Alle Läufe sind grün beendet, die Annahme blieb aus (wie nach einem Absturz zwischen beiden Schritten)."""
        voll = self.vorgemerkt()
        for kennung in voll.values():
            self.setzen(kennung, zustand="gruen")
        self.claim_ablaufen()
        self.assertEqual(self.takt_lage(), ([], ["messlauf"]))
        messlauf.vormerkungen_nachholen()
        self.assertEqual((self.eintrag(self.c.id)["bericht_fertig"], len(self.zeilen("berichte")), self.zeilen("bericht_vormerkungen")), (1, 1, []))

    def test_nach_ablauf_wird_bei_rot_nicht_angenommen_und_die_story_neu_vergeben(self):
        voll = self.vorgemerkt()
        self.claim_ablaufen()
        self.starts.ergebnis[voll["org-modell"]] = ROT
        with mock.patch.object(messlauf, "_melden", MELDEN):
            self.laufen_lassen(voll["org-modell"])
            self.assertEqual(self.takt_lage()[0], ["umsetzung"], "mit dem roten Lauf trägt die Vormerkung nicht mehr")
            self.assertEqual(len(self.nachrichten_an_umsetzer()), 1, "das rote Ergebnis erreicht den Umsetzer")
            self.laufen_lassen(*[k for pid, k in voll.items() if pid != "org-modell"])
        self.assertEqual(self.verworfen(), [(self.c.id, "vollmessung_rot")])
        self.nicht_angenommen()

    def test_nach_ablauf_wird_ohne_ergebnis_nicht_angenommen(self):
        voll = self.vorgemerkt()
        self.claim_ablaufen()
        self.laufen_lassen(*[k for pid, k in voll.items() if pid != "org-bootstrap"])
        self.assertTrue(messlauf.aufgeben(voll["org-bootstrap"]))
        self.assertEqual(self.verworfen(), [(self.c.id, "vollmessung_ohne_ergebnis")])
        self.nicht_angenommen()
        self.assertEqual(self.takt_lage()[0], ["umsetzung"])

    def test_nach_ablauf_wird_ein_neuer_commit_nicht_angenommen(self):
        voll = self.vorgemerkt()
        self.claim_ablaufen()
        self.committen(self.c.ordner, {"plattformen/alpha.py": "x = 3\n"})
        self.laufen_lassen(*voll.values())
        self.assertEqual(self.verworfen(), [(self.c.id, "neuer_commit")])
        self.nicht_angenommen()

    def test_nach_ablauf_wird_bei_neuem_claim_der_alte_bericht_nicht_angenommen(self):
        voll = self.vorgemerkt()
        self.claim_ablaufen()
        self.nein(self.berichten(self.c), "claim_abgelaufen")  # eine neue Abgabe braucht weiter einen gültigen Claim
        with self.als(self.c.agent):  # auch derselbe T-UT bekommt beim neuen Ziehen einen neuen Fence
            self.assertEqual(self.ok(backlog.ziehen(self.c.id))["fence"], self.c.fence + 1)
        self.laufen_lassen(*voll.values())
        self.assertEqual({self.zeile(k)["zustand"] for k in voll.values()}, {"gruen"})
        self.assertEqual(self.verworfen(), [(self.c.id, "claim_geaendert")])
        self.assertEqual((self.eintrag(self.c.id)["bericht_fertig"], self.zeilen("berichte"), self.zeilen("bericht_vormerkungen")), (0, [], []))

    def test_eine_vormerkung_die_nicht_zur_abgabe_passt_verfaellt_mit_kettenzeile(self):
        """Nacharbeit zu S-652: Speichert `bericht_abgeben` den Bericht selbst und steht noch eine Vormerkung mit anderem Fence da (hier: die Läufe sind
        ohne `bericht_nach_vollmessung` beendet, wie nach einem Absturz), verfällt sie mit Kettenzeile. Die Vormerkung derselben Abgabe hinterlässt keine."""
        voll = self.vorgemerkt()
        for kennung in voll.values():
            self.setzen(kennung, zustand="gruen")
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET fence = fence + 1 WHERE id = ?", (self.c.id,))
        self.assertEqual(len(self.zeilen("bericht_vormerkungen")), 1)
        with self.als(self.c.agent):
            self.ok(backlog.bericht_abgeben(self.c.id, self.c.fence + 1, "fertig", ["commit"]))
        self.assertEqual((self.eintrag(self.c.id)["bericht_fertig"], self.zeilen("bericht_vormerkungen")), (1, []))
        zeilen = [n for n in self.kette() if n["art"] == "messlauf.bericht_vormerkung_verworfen"]
        self.assertEqual([(n["daten"]["story"], n["daten"]["grund"], n["daten"]["fence"]) for n in zeilen], [(self.c.id, "claim_geaendert", self.c.fence)])
        self.assertNotIn("takt", json.dumps(zeilen[0], ensure_ascii=False), "der Berichtende handelt, nicht der Takt")
        # Gegenprobe: dieselbe Abgabe (gleiche Runde, Fence, Agent) speichert ohne Kettenzeile über einen Verfall.
        d = self.story("a1-autor-2", {"plattformen/beta.py": "x = 2\n"})
        for lauf in self.nein(self.berichten(d), "messplan_offen")["daten"]["laeufe"]:
            self.setzen(lauf["id"], zustand="gruen")
        self.ok(self.berichten(d))
        self.assertEqual(len(self.verworfen()), 1)

    def test_abgebrochene_vollmessung_haelt_keine_vormerkung(self):
        voll = self.vorgemerkt()
        for kennung in voll.values():
            self.setzen(kennung, zustand="laeuft", begonnen=kern.jetzt_iso())
        self.assertEqual(messlauf.abgebrochene_schliessen(), list(voll.values()))
        self.assertEqual(self.verworfen(), [(self.c.id, "vollmessung_ohne_ergebnis")])
        self.nicht_angenommen()


class TorOhneMessplan(GestuftTest):
    """Nacharbeit zu S-652 (blinde Prüfung): Das Tor beim fertigen Bericht hängt nicht am Messplan. Auch ohne Testkarte und auch ohne Änderung im Produkt
    verlangt `bericht_abgeben` die volle grüne Messung jeder Pflicht-Suite am Commit des Arbeitsbaums, fordert sie an und nimmt den Bericht bei Grün ohne
    neue Abgabe an (Vorgabe „Messzeit senken“, Inhalt 2; k1 (b), dritte und vierte Teilaussage, beide ohne Ausnahme)."""

    def voll_und_angenommen(self, s):
        self.assertEqual(messlauf.messplan(s.id, prueflauf.koepfe(s.id), kern.modell()), [], "kein Messplan: Vor dem Bericht gibt es keine Auswahl")
        daten = self.nein(self.berichten(s), "messplan_offen")["daten"]
        self.assertTrue(daten["vorgemerkt"])
        self.assertEqual([(x["pruefung"], x["commit"], x.get("auswahl")) for x in daten["laeufe"]], [(pid, s.commit, None) for pid in SUITEN])
        self.assertEqual((self.eintrag(s.id)["bericht_fertig"], self.zeilen("berichte")), (0, []))
        laeufe = [x["id"] for x in daten["laeufe"]]
        self.laufen_lassen(*laeufe[:-1])
        self.assertEqual((self.eintrag(s.id)["bericht_fertig"], self.zeilen("berichte")), (0, []), "solange eine Pflicht-Suite fehlt, kein Bericht")
        self.laufen_lassen(laeufe[-1])
        self.assertEqual((self.eintrag(s.id)["bericht_fertig"], len(self.zeilen("berichte"))), (1, 1))
        self.assertEqual([z["commit_hash"] for z in self.zeilen("berichtsstaende")], [s.commit])
        self.assertEqual(self.arten("backlog.bericht_abgeben")[-1]["vollmessung"], laeufe)

    def test_ohne_testkarte_verlangt_der_fertige_bericht_die_vollmessung(self):
        self.committen(self.repo, {pfad: inhalt for pfad, inhalt in DATEIEN.items() if pfad != "model/testkarte.yaml"}, "Basis ohne Testkarte")
        self.voll_und_angenommen(self.story("a1-autor-1", {"plattformen/alpha.py": "x = 2\n"}))

    def test_ohne_aenderung_im_produkt_verlangt_der_fertige_bericht_die_vollmessung(self):
        """Der Arbeitsbaum steht auf dem Commit des Hauptzweigs, die Story ändert im Produkt nichts. Berichtet wird trotzdem dieser Commit
        (`berichtsstaende`), also gilt das Tor. Eine volle grüne Messung desselben Commits zählt auch für die nächste Story: Sie berichtet ohne neue Messung."""
        self.basis()
        kopf = self.git(self.repo, "rev-parse", "HEAD")
        kennung, fence = self.story_gezogen("a1-autor-1")
        with self.als("a1-autor-1"):
            self.ok(backlog.arbeitsbaum_anlegen(kennung, fence, "organisation"))
        self.voll_und_angenommen(types.SimpleNamespace(id=kennung, fence=fence, agent="a1-autor-1", commit=kopf))
        zweite, fence2 = self.story_gezogen("a1-autor-2")
        with self.als("a1-autor-2"):
            self.ok(backlog.arbeitsbaum_anlegen(zweite, fence2, "organisation"))
            self.ok(backlog.bericht_abgeben(zweite, fence2, "fertig", ["commit"]))
        self.assertEqual(len(self.zeilen("messlaeufe")), len(SUITEN))


class Auswahl(GestuftTest):
    """Die Auswahl vor dem Bericht: ohne Eintrag in der Testkarte und bei unlesbarer Karte die ganze Suite mit Vermerk, sonst Teilmessungen."""

    def setUp(self):
        super().setUp()
        self.basis()

    def test_modul_ohne_eintrag_in_der_testkarte_misst_die_volle_suite_mit_vermerk(self):
        s = self.story("a1-autor-1", {"plattformen/gamma.py": "x = 2\n"})
        antwort = self.ok(self.anfordern(s.agent, s.id))
        grund = "modul_ohne_testkarte:plattformen/gamma.py"
        self.assertEqual([(x["pruefung"], x.get("auswahl"), x["voll_grund"]) for x in antwort["angefordert"]], [(pid, None, grund) for pid in SUITEN])
        self.assertEqual([n["voll_grund"] for n in self.arten("messlauf.angefordert")], [grund] * 4)
        self.laufen_lassen(*[x["id"] for x in antwort["angefordert"]])
        for zeile in self.zeilen("messlaeufe"):
            self.assertEqual((zeile["zustand"], zeile["auswahl"], json.loads(zeile["befund"])["voll_grund"]), ("gruen", "", grund))
        with self.als(s.agent):
            liste = self.ok(messlauf.messlaeufe(s.id))["messlaeufe"]
        self.assertEqual([z["befund"]["voll_grund"] for z in liste], [grund] * 4)
        self.assertEqual(self.starts.argumente[antwort["angefordert"][1]["id"]], [["parallel", "org-plattform"]])

    def test_der_vermerk_bleibt_auch_an_einem_lauf_ohne_ergebnis(self):
        s = self.story("a1-autor-1", {"plattformen/gamma.py": "x = 2\n"})
        kennung = self.ok(self.anfordern(s.agent, s.id))["id"]
        self.assertTrue(messlauf.aufgeben(kennung))
        zeile = self.zeile(kennung)
        self.assertEqual((zeile["zustand"], zeile["grund"], json.loads(zeile["befund"])), ("fehler", "lauf_ohne_wirkung", {"voll_grund": "modul_ohne_testkarte:plattformen/gamma.py"}))

    def test_modul_mit_eintrag_und_geaenderte_testdatei_ohne_vermerk(self):
        s = self.story("a1-autor-1", {"plattformen/beta.py": "x = 2\n", T + "test_gamma.py": "x = 2\n"})
        antwort = self.ok(self.anfordern(s.agent, s.id))
        self.assertEqual([(x["pruefung"], x.get("auswahl", [])) for x in antwort["angefordert"]],
                         [("org-modell", []), ("org-plattform", [T + "test_beta.py", T + "test_gamma.py"]), AUSWAHL_BETA[2]])
        self.assertEqual([x for x in antwort["angefordert"] if "voll_grund" in x], [])
        self.assertEqual({z["befund"] for z in self.zeilen("messlaeufe")}, {""})

    def test_unlesbarer_messplan_misst_alles_mit_vermerk(self):
        """Fail-closed: Eine Testkarte in falscher Form verweigert den Messlauf nicht und verkleinert ihn nicht."""
        s = self.story("a1-autor-1", {"plattformen/alpha.py": "x = 2\n", "model/testkarte.yaml": json.dumps({"bereiche": []})})
        antwort = self.ok(self.anfordern(s.agent, s.id))
        self.assertEqual([(x["pruefung"], x.get("auswahl"), x["voll_grund"]) for x in antwort["angefordert"]],
                         [(pid, None, "messplan_unlesbar:testkarte_form") for pid in SUITEN])
        self.assertEqual(self.nein(self.berichten(s), "messplan_unlesbar")["daten"]["ursache"], "testkarte_form")

    def test_ohne_aenderung_im_produkt_und_mit_auswahl_wie_bisher(self):
        """Ohne Messplan (die Story ändert nichts gegenüber dem Hauptzweig) misst ein Lauf die ganzen Suiten, mit `auswahl` genau die Auswahl."""
        kennung, fence = self.story_gezogen("a1-autor-1")
        with self.als("a1-autor-1"):
            self.ok(backlog.arbeitsbaum_anlegen(kennung, fence, "organisation"))
            antwort = self.ok(messlauf.messlauf_anfordern(kennung))
        self.assertEqual([(x["pruefung"], x.get("auswahl"), x.get("voll_grund")) for x in antwort["angefordert"]], [(pid, None, None) for pid in SUITEN])
        s = self.story("a1-autor-2", {"plattformen/alpha.py": "x = 2\n"})
        with self.als(s.agent):
            teil = self.ok(messlauf.messlauf_anfordern(s.id, "org-plattform", [T + "test_gamma.py"]))
        self.assertEqual([(x["pruefung"], x["auswahl"]) for x in teil["angefordert"]], [("org-plattform", [T + "test_gamma.py"])])

    def test_eine_pruefung_nur_des_commits_laeuft_ganz(self):
        """Z-38 A-k24 Teil 4: Eine Suite, die nur der gemessene Commit in `vor_zustimmung` führt, kennt der Messplan des laufenden Modells nicht. Genannt
        läuft sie ganz, statt als `nicht_in_auswahl` zu entfallen."""
        s = self.story("a1-autor-1", {"plattformen/alpha.py": "x = 2\n"})
        eigenes = modell_gestuft()
        eigenes["platforms"]["pruefungen"].append({"id": "org-neu", "art": "test", "befehl": ["python3", "-m", "unittest", "discover", "-s", "neu/tests"],
                                                  "zeitlimit_s": 60, "nur_vor_zustimmung": True})
        eigenes["platforms"]["produkt_pruefungen"][0]["vor_zustimmung"].append("org-neu")
        with mock.patch.object(messlauf, "modell_des_commits", lambda produkt, commit, modell: eigenes), self.als(s.agent):
            antwort = self.ok(messlauf.messlauf_anfordern(s.id, "org-neu"))
        self.assertEqual([(x["pruefung"], x.get("auswahl")) for x in antwort["angefordert"]], [("org-neu", None)])
        self.assertEqual(antwort["uebersprungen"], [])

    def test_nach_dem_fertigen_bericht_misst_ein_lauf_ohne_auswahl_die_ganze_suite(self):
        s = self.story("a1-autor-1", {"plattformen/alpha.py": "x = 2\n"})
        voll = self.nein(self.berichten(s), "messplan_offen")["daten"]["laeufe"]
        self.laufen_lassen(*[x["id"] for x in voll])
        self.assertEqual(self.eintrag(s.id)["bericht_fertig"], 1)
        for kennung in [x["id"] for x in voll]:
            self.setzen(kennung, zustand="fehler", grund="lauf_abgebrochen")  # kein Ergebnis: derselbe Commit darf neu gemessen werden
        antwort = self.ok(self.anfordern("a1-po", s.id))
        self.assertEqual([(x["pruefung"], x.get("auswahl")) for x in antwort["angefordert"]], [(pid, None) for pid in SUITEN])

    def test_suitenweite_dateien_nur_als_knoten_bloecke_und_ganze_suite(self):
        bekannt = prueflauf.pruefungen(kern.modell())
        weit = sorted(messlauf.PLAN_SUITENWEIT)
        dateien = {T + f"test_a{i:02d}.py" for i in range(prueflauf.AUSWAHL_MAX + 2)} | {T + "test_kappa.py", *weit}
        gewaehlt = {d for d in dateien if d != T + "test_a00.py"}
        laeufe = messlauf.plan_laeufe("organisation", "a" * 40, gewaehlt, set(), SUITEN, bekannt, dateien)
        je = {}
        for _, _, pid, auswahl in laeufe:
            je.setdefault(pid, []).append(auswahl)
        # org-plattform: 21 Dateien und der Knoten der Abdeckung, in zwei Blöcken; die Datei mit Abdeckung je Suite nie ganz.
        self.assertEqual([len(a) for a in je["org-plattform"]], [prueflauf.AUSWAHL_MAX, 2])
        eintraege = [e for a in je["org-plattform"] for e in a]
        self.assertIn(T + "test_jz_abdeckung.py::Zuordnung", eintraege)
        self.assertNotIn(T + "test_jz_abdeckung.py", eintraege)
        # org-plattform-2: test_kappa.py ist gewählt, test_zz_abdeckung_suite.py läuft in keiner Teilmessung; die Suite ist damit nicht ganz genannt.
        self.assertEqual(je["org-plattform-2"], [[T + "test_kappa.py"]])
        # Nennt die Auswahl jede Testdatei der Suite, läuft die Suite voll; ohne `dateien` bleibt es beim alten Verhalten (ganze Suite).
        ohne_weit = dateien - set(weit)
        alle = messlauf.plan_laeufe("organisation", "a" * 40, ohne_weit, set(), SUITEN, bekannt, ohne_weit)
        self.assertEqual([(pid, auswahl) for _, _, pid, auswahl in alle], [("org-plattform", []), ("org-plattform-2", [])])
        alt = messlauf.plan_laeufe("organisation", "a" * 40, gewaehlt, set(), SUITEN, bekannt)
        self.assertEqual([(pid, auswahl) for _, _, pid, auswahl in alt], [("org-plattform", []), ("org-plattform-2", [])])
        with self.assertRaises(kern.Verweigert):
            messlauf.plan_laeufe("organisation", "a" * 40, {"anderswo/test_x.py"}, set(), SUITEN, bekannt, dateien)


class EchteTestkarte(unittest.TestCase):
    """Teilaussage 2 gegen die Daten des Stands: model/testkarte.yaml, model/platforms.yaml und die Testdateien des Repos. Ohne PyYAML rot, nicht übersprungen."""

    def test_jedes_einzelne_modul_mit_eintrag_waehlt_in_beiden_suiten_echt_weniger_testdateien_als_die_suite(self):
        wurzel = PLATTFORMEN_ORDNER.parent
        karte = echte_daten("testkarte.yaml")
        daten, zeile = echte_organisation()
        bekannt, suiten = prueflauf.pruefungen({"platforms": daten}), zeile["vor_zustimmung"]
        dateien = {p.relative_to(wurzel).as_posix() for ordner in ("plattformen", "operator", "bootstrap") for p in (wurzel / ordner).rglob("*.py")}
        module = sorted({m for bereich in karte["bereiche"] for m in bereich["module"] if m in dateien})
        self.assertGreater(len(module), 50)
        je_suite = {}
        for pid in ("org-plattform", "org-plattform-2"):
            start, muster = prueflauf.unittest_teile(bekannt[pid])
            je_suite[pid] = {d for d in dateien if prueflauf.unittest_testdatei(d, start, muster)}
        for modul in module:
            with self.subTest(modul=modul):
                verlangt = messlauf.karte_auswahl(karte, [modul])
                gewaehlt = {d for d in dateien if any(messlauf._trifft(d, x) for x in verlangt)}
                laeufe = messlauf.plan_laeufe("organisation", "a" * 40, gewaehlt, set(), suiten, bekannt, dateien)
                self.assertIn(("org-modell", []), [(pid, auswahl) for _, _, pid, auswahl in laeufe], "immer org-modell")
                for pid, suite in je_suite.items():
                    teile = [auswahl for _, _, p, auswahl in laeufe if p == pid]
                    self.assertTrue(teile and all(teile), f"{pid}: Teilmessung, kein voller Lauf")
                    eintraege = [e for auswahl in teile for e in auswahl]
                    gewaehlte = {e.split("::")[0] for e in eintraege}
                    self.assertTrue(gewaehlte <= suite)
                    self.assertLess(len(gewaehlte), len(suite))
                    self.assertEqual([e for e in eintraege if e in messlauf.PLAN_SUITENWEIT], [], "Abdeckung je Suite nie als ganze Datei")


if __name__ == "__main__":
    unittest.main()
