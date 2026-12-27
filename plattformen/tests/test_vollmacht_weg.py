"""S-697 (S-646b): der Weg `--als architekt --vollmacht` an den Handlungen. Im Produkt ist keine Zeile wirksam; nur diese Tests schalten Zeilen in ihrem eigenen
Prozess frei (`vollmacht.WIRKSAM`). Negativfälle, Ausnahmen (a) bis (e), Deckelregel, Widerruf, Daueraufträge und Doku."""
import contextlib
import contextvars
import io
import itertools
import json
import os
import re
import tempfile
from pathlib import Path
from unittest import mock

import hilfe  # noqa: F401  (S-709: setzt den Suchpfad, damit die Datei auch allein sammelbar ist)
import aussen
import bus
import cli
import controlling
import dauerauftrag
import einspielen
import kern
import nachweis
import sicherung
import vollmacht
import test_stab_sitzung  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal
from test_vollmacht import block

ZIEL = ("ziel", "anlegen", "--was", "Neues Ziel", "--fuer-wen", "Kunden", "--wozu", "Nutzen", "--konsequenz", "kein Umsatz", "--qualitaet", "hoch",
        "--kriterium", "k1|Es ist messbar|urteil")
WURZEL = Path(__file__).resolve().parents[2]
# S-668 (E7-f4): Jeder Aufruf unter Vollmacht nennt eine Rücknahme in einer der vier Formen; die Helfer nehmen diese, wenn ein Test keine andere nennt.
RUECKNAHME = "./firma vollmacht widerrufen --mensch gruender"


class WegTest(test_stab_sitzung.SitzungTest):
    def setUp(self):
        super().setUp()
        modell = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        modell["platforms"] = {**(modell.get("platforms") or {}), "vollmacht_architekt": block()}
        kern.modell_pfad().write_text(json.dumps(modell), encoding="utf-8")

    def wirksam(self, *zeilen):
        return mock.patch.object(vollmacht, "WIRKSAM", frozenset(zeilen))

    @contextlib.contextmanager
    def sitzung(self):
        """Die Session des Architekten: Claude Code außerhalb der Firma."""
        werte = {k: v for k, v in os.environ.items() if k not in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ", "COASE_SITZUNG")}
        with mock.patch.dict(os.environ, {**werte, "CLAUDECODE": "1"}, clear=True), kern.im_kontext(None):
            yield

    def firma(self, *argumente, ruecknahme=RUECKNAHME):
        ausgabe = io.StringIO()
        with self.sitzung(), contextlib.redirect_stdout(ausgabe):
            code = contextvars.copy_context().run(cli.main, [*argumente, "--als", "architekt", "--vollmacht", "--grund", "Warum", "--ruecknahme", ruecknahme])
        return code, ausgabe.getvalue()

    def gelingt(self, *argumente):
        code, text = self.firma(*argumente)
        self.assertEqual(code, 0, text)

    def verweigert(self, grund, *argumente):
        code, text = self.firma(*argumente)
        self.assertEqual(code, 1, text)
        self.assertTrue(text.startswith(f"REFUSED {grund}"), text)

    def im_weg(self, handlung, funktion):
        """`funktion` im Kontext, den der Weg der Vollmacht für `handlung` liefert."""
        def aufruf():
            kern.einstieg("cli")
            antwort = dauerauftrag.als_architekt(handlung, vollmacht=True, grund="Warum", ruecknahme=RUECKNAHME)
            self.assertEqual(antwort["status"], "DECIDED", antwort)
            kern.kontext_wechseln(antwort["daten"]["kontext"])
            return funktion()
        with self.sitzung():
            return contextvars.copy_context().run(aufruf)

    def meldungen(self):
        with kern.lesen() as db:
            return [z["inhalt"] for z in db.execute("SELECT inhalt FROM nachrichten WHERE code = ? ORDER BY rowid", (bus.ENTSCHEIDUNG,))]

    def ziele(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM eintraege WHERE ebene = 'ziel'").fetchone()[0]

    def widerrufen(self):
        sid = self._sitzung("stabs-agent")
        with self.drin("stabs-agent", sid):
            return self.ok(vollmacht.widerrufen_mensch("gruender"))


class OhneWirksameZeile(WegTest):
    def test_ausserhalb_der_wirksamen_zeilen_gebunden(self):
        with self.wirksam():
            self.verweigert("nur_gruender_terminal", *ZIEL)
        self.assertFalse(vollmacht.WIRKSAM & {"E16-03", "E16-12", "E16-14", "E16-15a", "E16-15b"})

    def test_platzhalter_als_grund(self):
        with self.wirksam("E16-05"), self.sitzung():
            self.nein(contextvars.copy_context().run(lambda: (kern.einstieg("cli"), dauerauftrag.als_architekt("ziel.anlegen", vollmacht=True, grund="TODO"))[1]),
                      "pflichtfeld_platzhalter:wozu")

    def test_andere_zeile_bleibt_gebunden(self):
        with self.wirksam("E16-05"):
            self.verweigert("nur_gruender_terminal", "planung", "starten")


class WirkungUndWiderruf(WegTest):
    def test_handlung_gelingt_mit_grundlage_und_einer_nachricht_dann_widerruf(self):
        with self.wirksam("E16-05"):
            vorher = len(kern.nachweise_lesen())
            self.gelingt(*ZIEL)
            neu = [e for e in kern.nachweise_lesen()[vorher:] if e["ergebnis"] == "DECIDED" and e["agent"] == "unternehmensarchitekt"]
            self.assertTrue(neu)
            for eintrag in neu:
                self.assertEqual((eintrag["auftrag"]["art"], eintrag["auftrag"]["fassung"], eintrag["wie"]["weg"]), ("vollmacht", block()["fassung"], "vollmacht"))
            self.assertEqual(len(self.meldungen()), 1)
            for feld in ("Handlung:", "Gegenstand:", "Ziel:", "Wozu: Warum", "Danach:", "Rücknahme:"):
                self.assertIn(feld, self.meldungen()[0])
            self.assertTrue(kern.kette_pruefen()["ok"])
            self.widerrufen()
            self.verweigert("nur_gruender_terminal", *ZIEL)
            self.assertEqual((self.ziele(), len(self.meldungen())), (1, 1))

    def test_widerruf_vor_dem_schreiben_gilt_sofort(self):
        """Die zweite Prüfung unmittelbar vor dem Schreiben: Der Widerruf kommt zwischen Weg und Handlung."""
        with self.wirksam("E16-05"):
            def handeln():
                with mock.patch.object(vollmacht, "widerrufen_seit", return_value="jetzt"):
                    with self.assertRaises(kern.Verweigert) as fehler:
                        with kern.transaktion() as db:
                            kern.nachweis("probe.handlung", {"id": "X-1"}, db=db)
                    self.assertEqual(fehler.exception.grund, "nur_gruender_terminal")
            self.im_weg("ziel.anlegen", handeln)
        self.assertEqual(self.meldungen(), [])
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_nachricht_nicht_schreibbar_keine_zustandsaenderung(self):
        with self.wirksam("E16-05"), mock.patch.object(bus, "plattform_senden", side_effect=kern.Verweigert("bus_nicht_schreibbar")):
            self.verweigert("bus_nicht_schreibbar", *ZIEL)
        self.assertEqual((self.ziele(), self.meldungen()), (0, []))
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_korrektur_an_nachweis_unter_vollmacht(self):
        with self.wirksam("E16-05"):
            self.gelingt(*ZIEL)
        unter = [e["seq"] for e in kern.nachweise_lesen() if (e.get("auftrag") or {}) and e["ergebnis"] == "DECIDED" and e["auftrag"].get("art") == "vollmacht"]
        self.assertTrue(unter)
        for seq in unter:
            with self.subTest(seq=seq), self.als(None):
                punkte = [{"seq": seq, "klasse": next(iter(nachweis.KORREKTUR_KLASSEN))}]
                with self.assertRaises(kern.Verweigert) as fehler:
                    kern.mensch_pruefen("gruender")  # auch der Gründer im eigenen Terminal ändert solche Zeilen nicht
                    nachweis.korrektur_anhaengen(punkte, "Probe")
                self.assertEqual(fehler.exception.grund, "vollmacht_nachweis_unveraenderlich")


class Ausnahmen(WegTest):
    def test_a_vollmacht_selbst(self):
        for befehl in (("vollmacht", "setzen", "--mensch", "gruender"), ("vollmacht", "widerrufen", "--mensch", "gruender")):
            with self.subTest(befehl=befehl[1]), self.wirksam("E16-15a", "E16-15b"):
                self.verweigert("vollmacht_ausnahme:a", *befehl)
        self.assertIsNone(vollmacht.widerrufen_seit())

    def _freigabe(self, kennung, art, gegenstand, was):
        with kern.transaktion() as db:
            db.execute("INSERT INTO freigaben (id, art, gegenstand, was, warum, risiko, rollback, nachweis, von, status, erstellt) "
                       "VALUES (?, ?, ?, ?, 'w', 'r', 'r', 'n', 'stabs-agent', 'offen', ?)", (kennung, art, json.dumps(gegenstand), was, kern.jetzt_iso()))

    def test_a_und_b_freigaben_die_vollmacht_oder_unumstoessliches_nennen(self):
        self._freigabe("F-1", "organisation", {}, "Das Mandat in mandates/unternehmensarchitekt.md erweitern")
        self._freigabe("F-2", "regel", {}, "Regel X2 ändern")
        with self.wirksam("E16-02"):
            self.verweigert("vollmacht_ausnahme:a", "freigabe", "erteilen", "F-1", "--mensch", "gruender")
            self.verweigert("vollmacht_ausnahme:b", "freigabe", "erteilen", "F-2", "--mensch", "gruender")

    def test_c_go_vorab(self):
        with self.wirksam("E16-12"):
            self.verweigert("vollmacht_ausnahme:c", "planung", "go-vorab", "PL-0", "--mensch", "gruender")

    def _aussen(self, schritt):
        def pruefen():
            with self.assertRaises(kern.Verweigert) as fehler:
                aussen._architekt_weg("aussen.beginnen")[3](None, schritt)
            return fehler.exception.grund
        with self.wirksam("E16-12"):
            return self.im_weg("aussen.beginnen.go", pruefen)

    def test_c_go_schritt(self):
        self.assertEqual(self._aussen({"art": "go", "wirkung": "veroeffentlichung"}), "vollmacht_ausnahme:c")

    def test_d_cashout_und_kundenkontakt(self):
        for wirkung in ("zahlung", "kundenkontakt"):
            with self.subTest(wirkung=wirkung):
                self.assertEqual(self._aussen({"art": "sonstiges", "wirkung": wirkung}), "vollmacht_ausnahme:d")

    def _gruender(self, funktion, *argumente):
        with self.als(None):
            self.ok(funktion("gruender", *argumente))

    def test_e_budget_an_der_obergrenze_darueber_und_zwei_erhoehungen(self):
        self._gruender(controlling.plan_setzen_mensch, "einheit", "A", "betrieb", 100)
        plan = lambda betrag: ("plan", "einheit", "A", "betrieb", str(betrag), "--mensch", "gruender")
        with self.wirksam("E16-04"):
            self.verweigert("vollmacht_ausnahme:e", *plan(201))
            self.gelingt(*plan(160))
            self.verweigert("vollmacht_ausnahme:e", *plan(220))  # 100 + 60 + 60 liegt über 200: Der Wert unter Vollmacht ist kein neuer Deckel
            self.gelingt(*plan(200))  # genau an der Obergrenze
        meldungen = self.meldungen()
        self.assertEqual(len(meldungen), 2)
        for meldung, betrag in zip(meldungen, (160, 200)):
            self.assertIn("Erhöhung:", meldung)
            self.assertIn(f"auf {betrag}", meldung)

    def test_e_kosten(self):
        self._gruender(controlling.kosten_setzen_mensch, "posten", "fix", 100)
        kosten = lambda wert: ("kosten", "posten", "fix", str(wert), "--mensch", "gruender")
        with self.wirksam("E16-04"):
            self.gelingt(*kosten(160))
            self.verweigert("vollmacht_ausnahme:e", *kosten(220))  # zwei Erhöhungen um je 60 liegen zusammen über 200
            self.gelingt(*kosten(200))  # genau an der Obergrenze
            self.verweigert("vollmacht_ausnahme:e", *kosten(201))
        self.assertEqual(len(self.meldungen()), 2)


class EinspielGeruest(WegTest):
    """BF-310: gegen ein echtes Git-Repo mit den echten Dateien des Produkts, für `einspielen` und `update`. Nur Helfer, keine Tests (S-709: gemeinsam für
    `Einspielstand` und `GeschuetzteSchluessel`, damit kein Test zweimal läuft)."""
    PLATFORMS = "vollmacht_architekt: {aktiv: true}\nsteuer_deckel: 1\nanderes: 1\n"
    # Die Bindungen und Deckel des Produkts: jede Datei der Plattform, die die Vollmacht ruft oder einen Deckel trägt, dazu die Regeldatei.
    TRAEGER = re.compile(r"vollmacht\.[a-z_A-Z]+\(|DECKEL_[A-Z]|_deckel_(usd|laeufe)")

    def setUp(self):
        super().setUp()
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.repo = Path(ordner.name).resolve()
        self.traeger = sorted(f"plattformen/{p.name}" for p in (WURZEL / "plattformen").glob("*.py") if self.TRAEGER.search(p.read_text(encoding="utf-8")))
        self.git("init", "-q")
        for pfad in [*self.traeger, "plattformen/handlung_weg.py", "plattformen/dauerauftrag.py", "plattformen/nachweis.py", "model/policies/unumstoesslich.yaml"]:
            self.schreiben(pfad, (WURZEL / pfad).read_text(encoding="utf-8"))
        self.schreiben("model/platforms.yaml", self.PLATFORMS)
        self.alt = self.commit()

    def git(self, *argumente):
        return sicherung.git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *argumente, ordner=self.repo).stdout.strip()

    def schreiben(self, pfad, text):
        ziel = self.repo / pfad
        ziel.parent.mkdir(parents=True, exist_ok=True)
        ziel.write_text(text, encoding="utf-8")

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "stand")
        return self.git("rev-parse", "HEAD")

    def neuer_stand(self, aenderungen=None):
        """Commit des neuen Stands mit `aenderungen` {Pfad: Inhalt oder None (gelöscht)} auf dem alten; danach steht HEAD wieder auf dem alten."""
        self.git("checkout", "-q", "--detach", self.alt)
        for pfad, text in (aenderungen or {}).items():
            if text is None:
                (self.repo / pfad).unlink()
            else:
                self.schreiben(pfad, text)
        neu = self.commit()
        self.git("checkout", "-q", "--detach", self.alt)
        return neu

    def grund(self, aenderungen=None, daten=None):
        """Der Grund beider Prüfstellen für einen neuen Stand mit `aenderungen` {Pfad: Inhalt oder None (gelöscht)}; "" heißt erlaubt. Ist `daten` eine
        Liste, kommen die Angaben jeder Weigerung (`Verweigert.daten`) dazu, je Prüfstelle eine."""
        neu = self.neuer_stand(aenderungen)

        def pruefen():
            gruende = []
            with mock.patch.object(kern, "geruest", return_value=self.repo):
                for stelle in (lambda: einspielen.vollmacht_stand_pruefen(neu), lambda: sicherung._vollmacht_pruefen(self.alt, neu)):
                    try:
                        stelle()
                        gruende.append("")
                    except kern.Verweigert as fehler:
                        gruende.append(fehler.grund)
                        if daten is not None:
                            daten.append(fehler.daten)
            return gruende
        with self.wirksam("E16-09"):
            einspielen_grund, update_grund = self.im_weg("einspielen", pruefen)
        self.assertEqual(einspielen_grund, update_grund)
        return einspielen_grund

    def echt(self, pfad, alt, neu):
        """{Pfad: Inhalt} mit genau einer ersetzten Stelle der echten Datei."""
        text = (WURZEL / pfad).read_text(encoding="utf-8")
        self.assertIn(alt, text)
        return {pfad: text.replace(alt, neu, 1)}


class Einspielstand(EinspielGeruest):
    """BF-310: gegen ein echtes Git-Repo mit den echten Dateien des Produkts, für `einspielen` und `update`."""

    def test_grenzen(self):
        self.assertEqual(self.grund(), "")
        self.assertEqual(self.grund({"model/platforms.yaml": self.PLATFORMS.replace("anderes: 1", "anderes: 2")}), "")
        self.assertEqual(self.grund({"model/platforms.yaml": self.PLATFORMS.replace("aktiv: true", "aktiv: false")}), "vollmacht_ausnahme:a")
        self.assertEqual(self.grund({"model/platforms.yaml": self.PLATFORMS.replace("steuer_deckel: 1", "steuer_deckel: 2")}), "vollmacht_ausnahme:e")
        self.assertEqual(self.grund({"model/policies/unumstoesslich.yaml": "y\n"}), "vollmacht_ausnahme:b")
        self.assertEqual(self.grund({"plattformen/handlung_weg.py": "# anders\n"}), "vollmacht_ausnahme:a")

    def test_ausnahme_aendern_ausweiten_entfernen_am_echten_block(self):
        """BF-309 (2): der echte Block aus `model/platforms.yaml`; eine Ausnahme ändert nur ein neuer Stand."""
        pfad = "model/platforms.yaml"
        echt = (WURZEL / pfad).read_text(encoding="utf-8")
        self.git("checkout", "-q", "--detach", self.alt)
        self.schreiben(pfad, echt)
        self.alt = self.commit()
        zeile_c = next(z for z in echt.splitlines() if z.strip().startswith("- {id: c,"))
        for fall, neu in (("entfernt", echt.replace(zeile_c + "\n", "", 1)),
                          ("geaendert", echt.replace("ziel: E16-12", "ziel: E16-13", 1)),
                          ("ausgeweitet", echt.replace("dem Doppelten", "dem Zehnfachen", 1))):
            with self.subTest(fall=fall):
                self.assertNotEqual(neu, echt)
                self.assertEqual(self.grund({pfad: neu}), "vollmacht_ausnahme:a")

    def test_echte_budgetdeckel_im_code(self):
        for pfad, alt, neu in (("plattformen/backlog.py", "DECKEL_USD = 20.0", "DECKEL_USD = 200.0"),
                               ("plattformen/backlog.py", "DECKEL_LAEUFE = 24", "DECKEL_LAEUFE = 240"),
                               ("plattformen/kern.py", '"lauf_deckel_usd": 2,', '"lauf_deckel_usd": 200,'),
                               ("plattformen/kern.py", '"steuerung_deckel_usd_tag": 5,', '"steuerung_deckel_usd_tag": 500,'),
                               ("plattformen/controlling.py", 'vollmacht.deckel(("kosten", posten), jahreswert)', "pass")):
            with self.subTest(pfad=pfad, alt=alt):
                self.assertEqual(self.grund(self.echt(pfad, alt, neu)), "vollmacht_ausnahme:e")

    def test_jede_datei_mit_deckel_oder_aufruf_der_vollmacht_ist_geschuetzt(self):
        self.assertLessEqual({"plattformen/backlog.py", "plattformen/kern.py", "plattformen/controlling.py", "plattformen/freigabe.py"}, set(self.traeger))
        for pfad in [*self.traeger, "plattformen/dauerauftrag.py", "plattformen/nachweis.py"]:
            for text in ((WURZEL / pfad).read_text(encoding="utf-8") + "\n# geändert\n", None):
                with self.subTest(pfad=pfad, geloescht=text is None):
                    self.assertRegex(self.grund({pfad: text}), r"^vollmacht_ausnahme:[ae]$")

    def test_nur_doku_ist_frei_alles_andere_gesperrt(self):
        self.assertEqual(self.grund({"docs/a.md": "x", "decisions/b.md": "x", "CHANGELOG.md": "x"}), "")
        for pfad in ("plattformen/neu.py", "bootstrap/erzeugen.py", "mandates/unternehmensarchitekt.md", "model/units/O.yaml", "docs.py",
                     "plattformen/docs/a.py"):
            with self.subTest(pfad=pfad):
                self.assertEqual(self.grund({pfad: "x\n"}), "vollmacht_ausnahme:a")
        # Eine Umbenennung in die Doku zählt mit beiden Seiten.
        self.assertRegex(self.grund({"plattformen/kern.py": None, "docs/kern.py": (WURZEL / "plattformen/kern.py").read_text(encoding="utf-8")}),
                         r"^vollmacht_ausnahme:e$")

    def test_aenderungen_unbestimmbar_verweigern(self):
        self.assertIsNone(vollmacht.stand_pfade(mock.Mock(returncode=128, stdout="")))

        def pruefen():
            try:
                vollmacht.einspielen_pruefen(lambda p: "", lambda p: "", None)
            except kern.Verweigert as fehler:
                return fehler.grund
            return ""
        with self.wirksam("E16-09"):
            self.assertEqual(self.im_weg("einspielen", pruefen), "vollmacht_ausnahme:a")

    def test_unlesbare_form_und_alias_verweigern(self):
        for text in ("{vollmacht_architekt: {aktiv: true}}\n", self.PLATFORMS + "vollmacht_architekt: {aktiv: false}\n"):
            with self.subTest(text=text):
                self.assertEqual(self.grund({"model/platforms.yaml": text}), "vollmacht_ausnahme:a")
        self.assertEqual(self.grund({"model/platforms.yaml": self.PLATFORMS + "# nur ein Kommentar\n"}), "")
        self.assertEqual(vollmacht.oberste_bloecke((WURZEL / "model" / "platforms.yaml").read_text(encoding="utf-8")).keys() >= {"vollmacht_architekt"}, True)


def ohne_block(text, schluessel):
    """`text` ohne den Block des obersten Schlüssels `schluessel` (seine Zeile und alle eingerückten Zeilen danach)."""
    zeilen, drin = [], False
    for zeile in text.splitlines(keepends=True):
        if zeile.startswith(f"{schluessel}:"):
            drin = True
            continue
        if drin and (zeile.startswith((" ", "- ")) or not zeile.strip()):
            continue
        drin = False
        zeilen.append(zeile)
    return "".join(zeilen)


class GeschuetzteSchluessel(EinspielGeruest):
    """S-709 (Entscheidung des Gründers zu A-264 / FR-248 Hinweis 2): Unter Vollmacht schützen `einspielen` und `update` in model/platforms.yaml auch die
    obersten Schlüssel fachreviews, pruefungen, produkt_pruefungen, subagenten und platforms (`vollmacht_schluessel_geschuetzt`)."""
    DATEI = "model/platforms.yaml"
    CODE = "vollmacht_schluessel_geschuetzt"
    # Je Schlüssel eine Stelle in seinem Block der echten Datei und ihr Ersatz.
    ANKER = {"fachreviews": ('"plattformen/sicherung.py", ', ""),  # ein Pfad von security-org fällt weg
             "pruefungen": ("befehl: [python3, -m, unittest, discover, -s, tests]", "befehl: [python3, -m, unittest, discover, -s, tests, -k, nichts]"),
             "produkt_pruefungen": ("pruefungen: [org-modell]", "pruefungen: []"),
             "subagenten": ("typ: Explore", "typ: general-purpose"),
             "platforms": ("owner: Q1", "owner: Q3")}

    def alter_stand(self, text):
        """Setzt den alten Stand auf `text` als model/platforms.yaml; liefert `text`."""
        self.git("checkout", "-q", "--detach", self.alt)
        self.schreiben(self.DATEI, text)
        self.alt = self.commit()
        return text

    def echte_datei(self):
        return (WURZEL / self.DATEI).read_text(encoding="utf-8")

    def schluessel_pruefen(self, schluessel):
        """k1 (a) und (b) für einen Schlüssel: Ändern, Entfernen, neu Hinzufügen, Alias und `<<:` verweigern bei beiden Prüfstellen."""
        self.assertIn(schluessel, vollmacht.STAND_SCHLUESSEL)
        echt = self.alter_stand(self.echte_datei())
        alt, neu = self.ANKER[schluessel]
        bloecke = vollmacht.oberste_bloecke(echt)
        self.assertIn(alt, bloecke[schluessel])
        geaendert = echt.replace(alt, neu, 1)
        neue_bloecke = vollmacht.oberste_bloecke(geaendert)
        self.assertEqual({k for k in set(bloecke) | set(neue_bloecke) if bloecke.get(k) != neue_bloecke.get(k)}, {schluessel})  # nur dieser Block
        daten = []
        self.assertEqual(self.grund({self.DATEI: geaendert}, daten), self.CODE)
        self.assertEqual(daten, [{"datei": self.DATEI, "schluessel": schluessel, "bleibt_beim": "gruender"}] * 2)
        with self.subTest(fall="entfernt"):
            ohne = ohne_block(echt, schluessel)
            self.assertNotIn(schluessel, vollmacht.oberste_bloecke(ohne))
            self.assertEqual(self.grund({self.DATEI: ohne}), self.CODE)
        with self.subTest(fall="neu"):
            self.alter_stand(ohne_block(echt, schluessel))
            self.assertEqual(self.grund({self.DATEI: echt}), self.CODE)
        for fall, zeile in (("alias", "  - *anker\n"), ("merge", "  <<: {typ: Plan}\n")):
            with self.subTest(fall=fall):
                stand = self.alter_stand(self.PLATFORMS + f"{schluessel}:\n{zeile}")  # derselbe Block alt und neu, nur ein freier Schlüssel ändert sich
                daten = []
                self.assertEqual(self.grund({self.DATEI: stand.replace("anderes: 1", "anderes: 2")}, daten), self.CODE)
                self.assertEqual(daten, [{"datei": self.DATEI, "schluessel": schluessel, "bleibt_beim": "gruender"}] * 2)

    def test_s709_k1a_schluessel_fachreviews(self):
        self.schluessel_pruefen("fachreviews")

    def test_s709_k1a_schluessel_pruefungen(self):
        self.schluessel_pruefen("pruefungen")

    def test_s709_k1a_schluessel_produkt_pruefungen(self):
        self.schluessel_pruefen("produkt_pruefungen")

    def test_s709_k1a_schluessel_subagenten(self):
        self.schluessel_pruefen("subagenten")

    def test_s709_k1a_schluessel_platforms(self):
        self.schluessel_pruefen("platforms")

    def test_s709_k1c_genau_fuenf_schluessel(self):
        # S-665 (Entscheidung des Gründers 03.12.): dazu `vollmacht_weitreichend`; die fünf aus S-709 bleiben in ihrer Reihenfolge
        self.assertEqual(vollmacht.STAND_SCHLUESSEL, ("fachreviews", "pruefungen", "produkt_pruefungen", "subagenten", "platforms", "vollmacht_weitreichend"))

    def test_s709_k1c_gegenprobe_unveraendert_und_freier_schluessel(self):
        """Die echte model/platforms.yaml als alter Stand: unverändert erlaubt, eine Änderung nur an einem nicht geschützten Schlüssel auch."""
        self.assertEqual(len(vollmacht.STAND_SCHLUESSEL), 6)  # S-665: mit `vollmacht_weitreichend`
        echt = self.alter_stand(self.echte_datei())
        self.assertEqual(self.grund({self.DATEI: echt}), "")
        self.assertEqual(self.grund(self.echt(self.DATEI, "story_max_teilkriterien: 5", "story_max_teilkriterien: 6")), "")

    def test_s709_k1c_a_und_e_gehen_vor_und_bleiben(self):
        """Die Kennungen (a), (b) und (e) bleiben, wie sie waren, und gehen dem neuen Code vor; allein ergibt ein geschützter Schlüssel den neuen Code."""
        dazu = "fachreviews: []\n"
        daten = []
        self.assertEqual(self.grund({self.DATEI: self.PLATFORMS.replace("aktiv: true", "aktiv: false") + dazu}, daten), "vollmacht_ausnahme:a")
        self.assertEqual(daten[0]["schluessel"], "vollmacht_architekt")
        daten = []
        self.assertEqual(self.grund({self.DATEI: self.PLATFORMS.replace("steuer_deckel: 1", "steuer_deckel: 2") + dazu}, daten), "vollmacht_ausnahme:e")
        self.assertEqual(daten[0]["schluessel"], "steuer_deckel")
        self.assertEqual(self.grund({self.DATEI: self.PLATFORMS + dazu, "model/policies/unumstoesslich.yaml": "y\n"}), "vollmacht_ausnahme:b")
        daten = []
        self.assertEqual(self.grund({self.DATEI: self.PLATFORMS + dazu, "plattformen/handlung_weg.py": "# anders\n"}, daten), "vollmacht_ausnahme:a")
        self.assertEqual(daten[0]["datei"], "plattformen/handlung_weg.py")
        self.assertEqual(self.grund({self.DATEI: self.PLATFORMS + dazu}), self.CODE)

    def test_s709_k1c_ohne_vollmacht_wird_nichts_verweigert(self):
        """Ohne Vollmacht tun beide Prüfstellen nichts, auch bei einer Änderung an jedem geschützten Schlüssel."""
        self.assertEqual(len(vollmacht.STAND_SCHLUESSEL), 6)  # S-665: mit `vollmacht_weitreichend` (eigener Test in test_vollmacht_klasse.py)
        echt = self.alter_stand(self.echte_datei())
        neu_text = echt
        for alt, neu in self.ANKER.values():
            neu_text = neu_text.replace(alt, neu, 1)
        neu = self.neuer_stand({self.DATEI: neu_text})
        self.assertIsNone(vollmacht.auftrag())
        with mock.patch.object(kern, "geruest", return_value=self.repo):
            self.assertIsNone(einspielen.vollmacht_stand_pruefen(neu))
            self.assertIsNone(sicherung._vollmacht_pruefen(self.alt, neu))
        self.assertIsNone(vollmacht.einspielen_pruefen(lambda p: echt, lambda p: neu_text, [self.DATEI]))

    def test_s709_befund_mehrzeiliges_anfuehrungszeichen_schluckt_keinen_block(self):
        """Nachbesserung, Befund 2: Ein offenes einfaches Anführungszeichen in einem freien Schlüssel direkt vor `fachreviews:` und ein schließendes in einem
        neuen freien Schlüssel danach. Je Block ist der Text gleich, PyYAML (bootstrap/erzeugen.py) schluckt aber den Block fachreviews in den Skalar. Die
        Form lässt sich nicht sicher trennen, beide Prüfstellen verweigern deshalb fail-closed mit (a), wie jede andere untrennbare Form."""
        echt = self.alter_stand(self.echte_datei())
        anfang = echt.index("\nfachreviews:\n") + 1
        ende = echt.index("\n# Eintrag 049") + 1
        neu = echt[:anfang] + "notiz: 'x\n" + echt[anfang:ende] + "ende: y'\n" + echt[ende:]
        self.assertNotIn("'", echt[anfang:ende])  # der Block fachreviews schließt das Anführungszeichen nicht
        try:
            import yaml  # nur zur Bestätigung des Befunds, wenn PyYAML da ist; die Plattform selbst braucht es nicht
        except ImportError:
            yaml = None
        if yaml is not None:
            self.assertNotIn("fachreviews", yaml.safe_load(neu))
        daten = []
        self.assertEqual(self.grund({self.DATEI: neu}, daten), "vollmacht_ausnahme:a")
        self.assertEqual(daten, [{"datei": self.DATEI, "bleibt_beim": "gruender"}] * 2)
        # Dieselbe Lücke in anderer Form: geschachtelt in einem freien Block, nach Tag oder Anker, doppelte Anführungszeichen, offene Flow-Klammer.
        frei = "vollmacht_architekt: {aktiv: true}\nanderes: 1\n"
        for kopf, schluss in (("frei:\n  a: 'x\n", "ende: y'\n"), ("notiz: !!str 'x\n", "ende: y'\n"), ("notiz: &n 'x\n", "ende: y'\n"),
                              ('notiz: "x\n', 'ende: y"\n'), ("notiz: [x,\n", "ende: y]\n"), ("- 'x\n", "ende: y'\n")):
            with self.subTest(kopf=kopf):
                self.assertIsNone(vollmacht.oberste_bloecke(frei + kopf + "subagenten:\n- {typ: Plan}\n" + schluss))
        # Gegenprobe: Was sich sicher trennen lässt, bleibt trennbar, auch mit Apostroph als Text, eingerückter Fortsetzung oder Blockskalar.
        for text, schluessel in ((frei + "notiz: Gruender's Wert\nsubagenten: []\n", {"notiz", "subagenten"}),
                                 (frei + "notiz: 'x\n  y'\nsubagenten: []\n", {"notiz", "subagenten"}),
                                 (frei + "notiz: 'it''s'\nsubagenten: []\n", {"notiz", "subagenten"}),
                                 (frei + "notiz: |\n  it's \"offen\n\n  [x\nsubagenten: []\n", {"notiz", "subagenten"}),
                                 (frei + "liste:\n  - >-\n    it's\nsubagenten: [] # it's\n", {"liste", "subagenten"})):
            with self.subTest(text=text):
                self.assertEqual(set(vollmacht.oberste_bloecke(text)), {"vollmacht_architekt", "anderes", *schluessel})
        self.assertIsNotNone(vollmacht.oberste_bloecke(echt))

    def test_s709_befund_flow_doppelpunkt_ohne_leerzeichen_schluckt_keinen_block(self):
        """Nachbesserung 2, Befund 2: In Flow ist für PyYAML jedes `:` und `?` am Tokenanfang ein Anzeiger, auch ohne Leerzeichen danach (nach einem
        geschlossenen Skalar in Anführungszeichen, nach `,` oder `[`), und ein einfacher Skalar endet an `:` vor `[`. Das folgende `'` öffnet dann einen
        Skalar, der über die Zeile ohne Einzug den Block subagenten schluckt. Schließt die Flow-Klammer auf derselben Zeile, sah die Prüfung vorher nur Text."""
        frei = "vollmacht_architekt: {aktiv: true}\nanderes: 1\n"
        mitte = "subagenten:\n- {typ: Plan}\n"
        try:
            import yaml  # nur zur Bestätigung, wenn PyYAML da ist; die Plattform selbst braucht es nicht
        except ImportError:
            yaml = None
        # Dritter Wert: PyYAML lädt den Text und schluckt dabei subagenten (sonst bricht PyYAML laut ab oder baut kein dict; die Prüfung bleibt fail-closed).
        for kopf, schluss, laedt in (("notiz: {\"a\" :'x}\n", "ende: y'}\n", True), ('notiz: {"a" :"x}\n', 'ende: y"}\n', True),
                                     ("notiz: [\"a\" :'x]\n", "ende: y']\n", True), ("notiz: [a, ?'x]\n", "ende: y']\n", True),
                                     ("notiz: {a:['x]}\n", "ende: y']}\n", True), ("notiz: {[a] :'x}\n", "ende: y'}\n", False),
                                     ("notiz: [a, :'x]\n", "ende: y']\n", False)):
            text = frei + kopf + mitte + schluss
            with self.subTest(kopf=kopf):
                if yaml is not None and laedt:
                    self.assertNotIn("subagenten", yaml.safe_load(text))
                self.assertIsNone(vollmacht.oberste_bloecke(text))
        # Am echten Stand an beiden Prüfstellen: fail-closed mit (a) wie jede andere nicht trennbare Form.
        echt = self.alter_stand(self.echte_datei())
        anfang = echt.index("\nsubagenten:\n") + 1
        zeilen = echt[anfang:].splitlines(keepends=True)
        ende = anfang + len(zeilen[0]) + sum(len(z) for z in itertools.takewhile(lambda z: z.startswith((" ", "- ")), zeilen[1:]))
        neu = echt[:anfang] + "notiz: {\"a\" :'x}\n" + echt[anfang:ende] + "ende: y'}\n" + echt[ende:]
        self.assertNotIn("'", echt[anfang:ende])
        daten = []
        self.assertEqual(self.grund({self.DATEI: neu}, daten), "vollmacht_ausnahme:a")
        self.assertEqual(daten, [{"datei": self.DATEI, "bleibt_beim": "gruender"}] * 2)
        # Gegenprobe: Flow, das sich sicher trennen lässt, bleibt trennbar, auch mit Apostroph, Doppelpunkt oder Fragezeichen im einfachen Skalar.
        for zeile in ("notiz: {a: it's, b: [x, y's]}\n", "notiz: {url: http://x, zeit: 08:30, c: a:'b}\n", "notiz: ['it''s', \"a\": b, {x: y}]\n",
                      "notiz: [a 'b, c]\n", "notiz: {a: !!str 'x', b: &n y}\n"):
            with self.subTest(zeile=zeile):
                if yaml is not None:
                    self.assertIn("subagenten", yaml.safe_load(frei + zeile + "subagenten: []\n"))
                self.assertEqual(set(vollmacht.oberste_bloecke(frei + zeile + "subagenten: []\n")), {"vollmacht_architekt", "anderes", "notiz", "subagenten"})


class Dauerauftraege(WegTest):
    def test_nie_nur_terminal_und_erloschen_nach_widerruf(self):
        with self.als(None):
            eigener = self.ok(dauerauftrag.erteilen_mensch("gruender", ["story.fortsetzen"]))["id"]
        with self.wirksam("E16-13"):
            for umfang in (["freigabe.erteilen"], ["planung.starten"], ["story.fortsetzen", "einspielen"]):
                with self.subTest(umfang=umfang):
                    self.nein(self.im_weg("dauerauftrag.erteilen", lambda: dauerauftrag.erteilen_mensch("gruender", umfang)), "vollmacht_dauerauftrag_nur_terminal")
            kennung = self.ok(self.im_weg("dauerauftrag.erteilen", lambda: dauerauftrag.erteilen_mensch("gruender", ["story.fortsetzen"])))["id"]
        self.assertEqual(self.widerrufen()["dauerauftraege"], [kennung])
        with kern.lesen() as db:
            stand = {z["id"]: bool(z["widerrufen"]) for z in db.execute("SELECT id, widerrufen FROM dauerauftraege")}
        self.assertEqual(stand, {eigener: False, kennung: True})


class DokuAbschnitt(WegTest):
    def test_abschnitt_in_vier_dokumenten(self):
        for pfad in ("plattformen/SCHNITTSTELLEN.md", "mandates/unternehmensarchitekt.md", "bootstrap/vorlagen/CLAUDE.md"):
            with self.subTest(pfad=pfad):
                text = (WURZEL / pfad).read_text(encoding="utf-8")
                self.assertRegex(text, r"(?m)^#{2,3} .*Vollmacht des Architekten")
