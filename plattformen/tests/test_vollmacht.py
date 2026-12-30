"""S-696 (S-646a): das Fundament der Vollmacht des Architekten. Der Block `vollmacht_architekt` als Daten (fail-closed), die Spalte in E-16, Widerruf und Setzen,
die Deckelregel, die Pflichtnachricht und ihre Anzeige. Dazu der Nachweis, dass die Vollmacht auf keiner Zeile wirkt und sich nicht freischalten lässt."""
import contextlib
import contextvars
import hashlib
import inspect
import io
import json
import os
import re
import shlex
from datetime import timedelta
from pathlib import Path
from unittest import mock

import yaml

from hilfe import FirmaTest

import bus
import cli
import controlling
import dashboard
import dauerauftrag
import freigabe
import handlung_weg
import kern
import vollmacht
import test_stab_sitzung  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal
from test_handlung_weg import architekt, handlungen


def block(**anders):
    b = {"aktiv": True, "seit": "2026-11-26T00:00:00+00:00", "grundlage": "Satz",
         "ausnahmen": [{"id": i, "art": "regel", "ziel": "X8", "probe": "Probe"} for i in vollmacht.AUSNAHME_IDS]}
    b.update(anders)
    b.setdefault("fassung", vollmacht.fassung_von(b))
    return b


class Block(FirmaTest):
    def grund(self, wert):
        with self.assertRaises(kern.Verweigert) as fehler:
            vollmacht.aktive_fassung(wert)
        return fehler.exception.grund

    def test_gueltig_und_aktiv(self):
        b = block()
        self.assertEqual(vollmacht.aktive_fassung(b), b["fassung"])

    def test_inaktiv_oder_fehlend(self):
        self.assertEqual(self.grund(None), "vollmacht_inaktiv")
        self.assertEqual(self.grund(block(aktiv=False)), "vollmacht_inaktiv")

    def test_aktiv_nur_als_wahrheitswert(self):
        for wert in ("true", 1, None):
            with self.subTest(wert=wert):
                self.assertEqual(self.grund(block(aktiv=wert)), "vollmacht_ungueltig")

    def test_geaenderter_block_passt_nicht_zur_fassung(self):
        b = block()
        b["ausnahmen"] = b["ausnahmen"][1:]
        self.assertEqual(self.grund(b), "vollmacht_ungueltig")

    def test_einzeln_entfernte_ausnahme_mit_neuer_fassung(self):
        b = block(ausnahmen=block()["ausnahmen"][1:])
        self.assertEqual(vollmacht.aktive_fassung(b), b["fassung"])

    def test_falsche_form(self):
        gut = block()["ausnahmen"][0]
        faelle = {"doppelt": [gut, gut], "id": [{**gut, "id": "f"}], "art": [{**gut, "art": "x"}], "ziel_leer": [{**gut, "ziel": []}],
                  "probe_leer": [{**gut, "probe": " "}], "zusatzfeld": [{**gut, "mehr": 1}], "keine_liste": {}}
        for name, ausnahmen in faelle.items():
            with self.subTest(fall=name):
                self.assertEqual(self.grund(block(ausnahmen=ausnahmen)), "vollmacht_ungueltig")
        self.assertEqual(self.grund(block(grundlage="")), "vollmacht_ungueltig")
        self.assertEqual(self.grund(block(mehr=1)), "vollmacht_ungueltig")
        self.assertEqual(self.grund([]), "vollmacht_ungueltig")

    def test_gueltiger_block_hebt_keine_bindung_auf(self):
        """Auch mit gültigem, aktivem Block bleibt die Bindung `nur_terminal` auf dem Architektenweg."""
        vollmacht.aktive_fassung(block())
        with kern.im_kontext(architekt()):
            with self.assertRaises(kern.Verweigert) as fehler:
                handlung_weg.architektenweg_pruefen("ziel.anlegen")
        self.assertEqual(fehler.exception.grund, "nur_gruender_terminal")


PLATFORMS = Path(__file__).resolve().parents[2] / "model" / "platforms.yaml"


def block_im_release():
    return yaml.safe_load(PLATFORMS.read_text(encoding="utf-8"))["vollmacht_architekt"]


class Daten(FirmaTest):
    """k1 (a): der Block im Release."""

    def test_block_im_release(self):
        echt = block_im_release()
        self.assertEqual(echt["fassung"], vollmacht.fassung_von(echt))
        self.assertEqual(vollmacht.aktive_fassung(echt), echt["fassung"])
        self.assertIs(echt["aktiv"], True)
        # Annahme: „der erste Satz der Vorgabe“ ist der erste Satz des Wortlauts des Gründers darin.
        self.assertEqual(echt["grundlage"], "bitte plane ein, dass Du alle Terminalbefehle selbst ausführen kannst.")

    def test_ausnahmen_im_release_sind_a_bis_e_mit_probe(self):
        """Als Menge gleich (a) bis (e) aus Inhalt 4 der Vorgabe: (a) die Vollmacht selbst, (b) X1 bis X8, (c) Go (E16-12), (d) X4 und X5, (e) X3."""
        ausnahmen = block_im_release()["ausnahmen"]
        ist = sorted((a["id"], a["art"], tuple(a["ziel"]) if isinstance(a["ziel"], list) else a["ziel"]) for a in ausnahmen)
        self.assertEqual(ist, [("a", "regel", "vollmacht_architekt"), ("b", "regel", "model/policies/unumstoesslich.yaml"), ("c", "zeile", "E16-12"),
                               ("d", "regel", ("X4", "X5")), ("e", "schwelle", "X3")])
        for a in ausnahmen:
            with self.subTest(ausnahme=a["id"]):
                self.assertTrue(a["probe"].strip())


# k1 (e): der festgehaltene Stand als Git-Blob-ID, nachrechenbar mit `git rev-parse HEAD:<pfad>`.
REGELDATEIEN = {
    "model/policies/unumstoesslich.yaml": "7c589867d80f9a006c314ccb8eaf37d6046e4646",  # X1 bis X8, darin der Budgetdeckel X3
    "model/policies/unvereinbarkeiten.yaml": "bc40f1c115f1d2b61dcac11cf2fa936f566e86c0",  # S-1298: Wortlaut, Paare und Rechte gleich
    "model/rahmen-stabs-agent.yaml": "9251927fa5b639dd44f2ec44756126df7f0fde0c",  # Rahmenregeln; S-1298: Wortlaut, Kennungen und Zahlen gleich
}
# S-1486, D-5988: am gebauten Stand (ohne Zuordnungstabelle) nennen die Regeldateien den Gründer statt des Vornamens; feste Werte des
# veröffentlichten Texts, nie im Testlauf aus den geprüften Dateien gerechnet. Ändert sich eine Regeldatei, sind beide Stände nachzuziehen.
if not (Path(__file__).resolve().parents[2] / "oeffentlich" / "zuordnung.tsv").is_file():
    REGELDATEIEN = {
        "model/policies/unumstoesslich.yaml": "7c589867d80f9a006c314ccb8eaf37d6046e4646",  # S-1460: private Verweise in den Kommentaren ersetzt
        "model/policies/unvereinbarkeiten.yaml": "bc40f1c115f1d2b61dcac11cf2fa936f566e86c0",
        "model/rahmen-stabs-agent.yaml": "9251927fa5b639dd44f2ec44756126df7f0fde0c",
    }
PLATFORMS_SCHLUESSEL_VORHER = {"model_families_pinned", "modelle_gepinnt",
                               "modell_nachfolger",  # mit Absicht dazugekommen (abgelöste Modelle und ihr Nachfolger). Entscheidung 123
                               "entscheidungspflicht", "story_max_teilkriterien", "fsck_zeit_s", "merge_queue",
                               "arbeit", "wecken", "modellwahl", "subagenten", "rueckgabe_ursachen", "pruefungen", "produkt_pruefungen", "fachreviews",
                               "review_faehigkeiten", "platforms", "technische_plattformen",
                               "lastnachweis_schwelle_last1", "ziel_ausgang_frist_min", "feature_ausgang_frist_min",  # S-869: Werte des Schaltstands Z-44
                               "messakteure",  # S-445: mit Absicht dazugekommen (Messakteur und Messwerkzeug als Daten)
                               "messregeln",  # S-527: mit Absicht dazugekommen (Schalter der Messregeln; das Kriterium verlangt ihn in platforms.yaml). Entscheidung 085
                               # S-780 (Entscheidung 095): macos_tests, messimage und messrechner stehen je in model/abschnitte/, nicht mehr hier.
                               "messpacht",  # S-743: mit Absicht dazugekommen (Herzschlag-Intervall der Pacht, F-215:k4). Entscheidung 093
                               "prozesse_max",  # U14c: mit Absicht dazugekommen (Obergrenze des Standards os.cpu_count, Antwort des Architekten 11.12., 3). Eintrag 108
                               "linux_pruefort",  # U3bb: mit Absicht dazugekommen (Linux-Testinstanz, Festlegung 2 des Auftrags, zusammen mit org-linux). Eintrag 112
                               "agentensandbox",  # U7bb: mit Absicht dazugekommen (Eintrag je Rechner und Claude-Version, Festlegung 3, ausgeliefert leer)
                               "vollmacht_weitreichend"}  # S-665: Entscheidung des Gründers 03.12., die Liste steht neben dem Block, nicht darin


class Unveraendert(FirmaTest):
    """k1 (e) gegen einen festen Stand. Der Export des Prüflaufs hat kein `.git` (`git archive`), ein `git diff` läuft dort nicht. Der Test hält deshalb nur fest,
    was sich selten ändert. Er sieht nicht: Werte der übrigen Schlüssel in platforms.yaml und den Code der Plattformen außer dem Format der Prüfsumme der Kette.
    Dafür bleibt `git diff` gegen den Merge-Base der Beleg. Ändert eine spätere Story eine dieser Stellen mit Absicht, zieht sie den Stand hier nach."""

    def test_regeldateien_wie_vor_der_story(self):
        wurzel = PLATFORMS.parents[1]
        self.assertEqual(sorted(p.relative_to(wurzel).as_posix() for p in (wurzel / "model" / "policies").iterdir()),
                         sorted(p for p in REGELDATEIEN if p.startswith("model/policies/")))
        for pfad, soll in REGELDATEIEN.items():
            with self.subTest(datei=pfad):
                inhalt = (wurzel / pfad).read_bytes()
                self.assertEqual(hashlib.sha1(b"blob %d\0" % len(inhalt) + inhalt).hexdigest(), soll)

    def test_platforms_neu_ist_nur_der_schluessel_vollmacht_architekt(self):
        schluessel = set(yaml.safe_load(PLATFORMS.read_text(encoding="utf-8")))
        self.assertEqual(schluessel, PLATFORMS_SCHLUESSEL_VORHER | {"vollmacht_architekt"})

    def test_pruefsumme_der_nachweiskette(self):
        """Format der Prüfsumme je Zeile: sha256 über kanonisches JSON (Schlüssel sortiert, ohne Leerraum, UTF-8); Beginn der Kette 64 Nullen."""
        kanonisch = '{"a":"ä","b":[1,2]}'
        self.assertEqual(kern._hash_von({"b": [1, 2], "a": "ä"}), hashlib.sha256(kanonisch.encode("utf-8")).hexdigest())
        self.assertEqual(kern.GENESIS, "0" * 64)


class Spalte(FirmaTest):
    """k1 (a): in E-16 die Spalte „Vollmacht ja/nein“ und die Zeilen E16-15a und E16-15b."""

    def test_sollwert_je_zeile(self):
        for z in handlung_weg.E16:
            with self.subTest(zeile=z["id"]):
                self.assertIs(z["vollmacht"], z["id"] not in ("E16-01a", "E16-12", "E16-14", "E16-15a", "E16-15b"))  # OPL-205: E16-01a erfasst die Vollmacht nicht

    def test_zeilen_e16_15a_und_e16_15b(self):
        soll = {"E16-15a": (True, ("vollmacht.widerrufen",)), "E16-15b": (False, ("vollmacht.setzen",))}
        for kennung, (stab, befehle) in soll.items():
            z = handlung_weg.ZEILEN[kennung]
            with self.subTest(zeile=kennung):
                self.assertEqual((z["bindung"], z["stab_sitzung"], z["cli"]), (handlung_weg.NUR_TERMINAL, stab, befehle))

    def test_nein_bei_nur_terminal_ist_genau_die_zeilen_ausnahme_im_release(self):
        ausgenommen = {a["ziel"] for a in block_im_release()["ausnahmen"] if a["art"] == "zeile"}
        nein = {z["id"] for z in handlung_weg.E16 if z["bindung"] == handlung_weg.NUR_TERMINAL and not z["vollmacht"]}
        self.assertEqual(nein, ausgenommen | {"E16-15a", "E16-15b"})  # Widerruf und Setzen sind keine Ausnahmen des Blocks: Die Vorgabe (Inhalt 5) nimmt sie selbst aus

    def test_bestehende_bindungen_unveraendert(self):
        architektenweg = {z["id"] for z in handlung_weg.E16 if z["bindung"] == handlung_weg.ARCHITEKTENWEG}
        self.assertEqual(architektenweg, {"E16-01a", "E16-03", "E16-14", "E16-16"})  # OPL-205: E16-01a (nur ablehnen der Art planung, nur Chat); U17g (F1): E16-16 `story fortsetzen` mit der Bindung von S-641
        self.assertEqual({z["id"] for z in handlung_weg.E16 if z["bindung"] == handlung_weg.NUR_TERMINAL},
                         ({f"E16-{n:02d}" for n in range(1, 15)} | {"E16-15a", "E16-15b", "E16-21"}) - architektenweg)  # S-1745: E16-21

    def test_spalte_hebt_keine_bindung_auf(self):
        for z in handlung_weg.E16:
            if z["bindung"] != handlung_weg.NUR_TERMINAL or not z["vollmacht"]:
                continue
            for handlung, art in handlungen(z):
                with self.subTest(zeile=z["id"], handlung=handlung, art=art), kern.im_kontext(architekt()):
                    with self.assertRaises(kern.Verweigert) as fehler:
                        handlung_weg.architektenweg_pruefen(handlung, art)
                    self.assertEqual(fehler.exception.grund, "nur_gruender_terminal")


def ohne_wirksame_zeile(test):
    """Seit S-647 sind die Zeilen im Produkt wirksam (tests/test_vollmacht_zeilen.py). Diese Tests prüfen den Weg für eine nicht wirksame Zeile."""
    patch = mock.patch.object(vollmacht, "WIRKSAM", frozenset())
    patch.start()
    test.addCleanup(patch.stop)


def grund_ohne_zeile(handlung):
    """Ohne wirksame Zeile: Eine Handlung der CLI mit eigener Ausnahme nennt diese, jede andere `nur_gruender_terminal`."""
    if handlung in vollmacht.AUSNAHME_HANDLUNGEN:
        return f"vollmacht_ausnahme:{vollmacht.AUSNAHME_HANDLUNGEN[handlung]}"
    return "nur_gruender_terminal"


class Weg(FirmaTest):
    """Eine nicht wirksame Zeile: `--als architekt --vollmacht` endet auf jedem Weg in einer Weigerung."""

    def setUp(self):
        super().setUp()
        ohne_wirksame_zeile(self)
        self.block_setzen(block())

    def block_setzen(self, wert):
        modell = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        modell["platforms"] = {**(modell.get("platforms") or {}), "vollmacht_architekt": wert}
        kern.modell_pfad().write_text(json.dumps(modell), encoding="utf-8")

    @contextlib.contextmanager
    def sitzung(self, **dazu):
        """Die Session des Architekten: Claude Code außerhalb der Firma."""
        werte = {k: v for k, v in os.environ.items() if k not in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ", "COASE_SITZUNG")}
        with mock.patch.dict(os.environ, {**werte, "CLAUDECODE": "1", **dazu}, clear=True), kern.im_kontext(None):
            yield

    def zustand(self):
        """Der Inhalt aller Tabellen außer der Nachweiskette: Dort steht jede Weigerung."""
        with kern.lesen() as db:
            namen = [z[0] for z in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
            return {n: sorted(repr(tuple(z)) for z in db.execute(f'SELECT * FROM "{n}"')) for n in namen if "nachweis" not in n}

    def firma(self, *argumente):
        ausgabe = io.StringIO()
        with contextlib.redirect_stdout(ausgabe):
            code = contextvars.copy_context().run(cli.main, list(argumente))
        return code, ausgabe.getvalue()

    def antwort(self, handlung="ziel.anlegen", **mehr):
        """Wie an der CLI: erst der Einstieg als `cli`, dann der Weg, in einer eigenen Kopie des Kontexts."""
        def aufruf():
            kern.einstieg("cli")
            return dauerauftrag.als_architekt(handlung, vollmacht=True, **{"grund": "Warum", **mehr})
        return contextvars.copy_context().run(aufruf)

    def paare(self):
        """Maschinell aus E-16: je Zeile mit Bindung `nur_terminal` jedes Paar (Zeile, Handlung, Art)."""
        return [(z["id"], h, art) for z in handlung_weg.E16 if z["bindung"] == handlung_weg.NUR_TERMINAL for h, art in handlungen(z)]

    def test_keine_zeile_wirksam_je_paar_aus_e16(self):
        paare = self.paare()
        self.assertTrue(paare)
        with self.sitzung():
            self.antwort()  # Die erste Weigerung legt Verwaltungszeilen der Kette an; sie gehören nicht zum Vergleich
        vorher = self.zustand()
        for zeile, handlung, art in paare:
            with self.subTest(zeile=zeile, handlung=handlung, art=art), self.sitzung():
                self.nein(self.antwort(handlung), grund_ohne_zeile(handlung))
        self.assertEqual(self.zustand(), vorher)

    def test_keine_zeile_wirksam_an_der_cli_je_zeile(self):
        proben = handlung_weg.PROBEN
        self.assertEqual({p["zeile"] for p in proben}, {z["id"] for z in handlung_weg.E16 if z["bindung"] == handlung_weg.NUR_TERMINAL})
        with self.sitzung():
            self.antwort()
        vorher = self.zustand()
        for probe in proben:
            befehl = shlex.split(probe["befehl"].replace("<F-n>", "F-1"))
            with self.subTest(zeile=probe["zeile"]), self.sitzung():
                code, text = self.firma(*befehl, "--als", "architekt", "--vollmacht", "--grund", "Warum")
                self.assertEqual(code, 1, text)
                self.assertTrue(text.startswith(f"REFUSED {grund_ohne_zeile('.'.join(befehl[:2]))}"), text)
        self.assertEqual(self.zustand(), vorher)

    # Je Handlung der Zeilen `nur_terminal` der Befehl, wie ihn die CLI nimmt. Eine neue Handlung in E-16 ohne Eintrag hier macht den Test rot.
    CLI_BEFEHLE = {
        "plan": "plan ziel Z-1 betrieb 1",
        "wochenbudget.setzen": "wochenbudget setzen O 1",
        "kosten": "kosten posten fix 1",
        "ziel.anlegen": "ziel anlegen",
        "ziel.abnehmen": "ziel abnehmen Z-0",
        "verwerfen.ziel_freigegeben": "verwerfen Z-1",
        "verwerfen.story": "verwerfen S-1",  # U17g (OPL-145): E16-07 führt Story und Feature für die Stab-Sitzung; die Vollmacht bleibt beim freigegebenen Ziel
        "verwerfen.feature": "verwerfen F-1",
        "planung.starten": "planung starten",
        "einspielen": "einspielen --ref x",
        "update": "update",
        "team.einstellen": "team einstellen x-1",
        "nachweis.korrektur": "nachweis korrektur --datei gibt-es-nicht.csv --mensch gruender",
        "planung.go-vorab": "planung go-vorab PL-0",
        "aussen.beginnen.go": "aussen beginnen AS-1",
        "dauerauftrag.erteilen": "dauerauftrag erteilen",
        "dauerauftrag.widerrufen": "dauerauftrag widerrufen DA-1",
        "vollmacht.widerrufen": "vollmacht widerrufen",
        "vollmacht.setzen": "vollmacht setzen",
        "buendel.uebernehmen": "buendel uebernehmen x.bundle 0",  # S-1745
    }

    def test_keine_zeile_wirksam_an_der_cli_je_paar(self):
        """k1 (b) an der CLI: je Paar aus E-16. Je Art liegt eine offene Freigabe vor, die unverändert offen bleiben muss."""
        paare = self.paare()
        self.assertEqual({h for _, h, art in paare if not art}, set(self.CLI_BEFEHLE))
        arten = sorted({art for _, _, art in paare if art})
        self.assertTrue(arten)
        with kern.transaktion() as db:
            for art in arten:
                db.execute("INSERT INTO freigaben (id, art, gegenstand, was, warum, risiko, rollback, nachweis, von, status, erstellt) "
                           "VALUES (?, ?, '{}', 'w', 'w', 'r', 'r', 'n', 'stabs-agent', 'offen', ?)", (f"F-{art}", art, kern.jetzt_iso()))
        with self.sitzung():
            self.antwort()
        vorher = self.zustand()
        for zeile, handlung, art in paare:
            befehl = f"freigabe {handlung.split('.')[1]} F-{art} --mensch gruender" if art else self.CLI_BEFEHLE[handlung]
            with self.subTest(zeile=zeile, handlung=handlung, art=art), self.sitzung():
                code, text = self.firma(*befehl.split(), "--als", "architekt", "--vollmacht", "--grund", "Warum")
                self.assertEqual(code, 1, text)
                # `aussen beginnen` nennt die Ausnahme (c) nur an einem vorhandenen go-Schritt (test_vollmacht_zeilen.NegativEcht); AS-1 gibt es hier nicht
                erwartet = grund_ohne_zeile("" if art or handlung == "aussen.beginnen.go" else handlung)
                self.assertTrue(text.startswith(f"REFUSED {erwartet}"), text)
                if erwartet == "nur_gruender_terminal":
                    self.assertIn("auf_keiner_zeile_wirksam", text)
        self.assertEqual(self.zustand(), vorher)

    def test_gueltige_eingaben_aendern_nichts(self):
        with self.sitzung():
            self.antwort()
        vorher = self.zustand()
        with self.sitzung():
            code, text = self.firma("ziel", "anlegen", "--was", "Neues Ziel", "--fuer-wen", "Kunden", "--wozu", "Nutzen", "--konsequenz", "kein Umsatz",
                                    "--qualitaet", "hoch", "--kriterium", "k1|Es ist messbar|urteil", "--als", "architekt", "--vollmacht", "--grund", "Warum")
        self.assertEqual(code, 1, text)
        self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
        self.assertEqual(self.zustand(), vorher)

    def test_kein_parameter_schaltet_frei(self):
        self.assertEqual(list(inspect.signature(dauerauftrag.als_architekt).parameters),
                         ["handlung", "als", "dauerauftrag", "chat_klausel", "chat_zeit", "chat_sitzung", "fuer", "vollmacht", "grund", "ruecknahme"])
        self.assertEqual(list(inspect.signature(vollmacht.weg).parameters), ["handlung", "grund", "ruecknahme"])  # S-668: die Rücknahme verschärft nur
        # S-668, Nachbesserung Befund 1: mit gültiger Rücknahme und genauem Grund. Ohne Rücknahme endete jeder Aufruf in `pflichtfeld_leer:ruecknahme`,
        # auch an einer wirksamen Zeile, und die Schleife erkannte keine Freischaltung mehr.
        for handlung in sorted({h for _, h, _ in self.paare()} | set(handlung_weg.ZEILEN["E16-14"]["cli"])):
            with self.subTest(handlung=handlung):
                with self.assertRaises(kern.Verweigert) as fehler:
                    vollmacht.weg(handlung, "Warum", vollmacht.RUECKNAHME_NICHT)
                self.assertEqual(fehler.exception.grund, grund_ohne_zeile(handlung))

    def test_s668_befund_kein_parameter_schaltet_frei_erkennt_eine_wirksame_zeile(self):
        """S-668, Nachbesserung Befund 1: `test_kein_parameter_schaltet_frei` ist trennscharf. Wird eine Zeile wirksam (hier E16-05 `ziel.anlegen`),
        schlägt er fehl, weil `weg` ein Ergebnis liefert. Am Stand vor der Nachbesserung blieb er grün: Jeder Aufruf ohne Rücknahme warf
        `pflichtfeld_leer:ruecknahme`, und der Grund wurde nicht geprüft."""
        # Eine eigene Instanz ohne Testergebnis: Dort leitet `subTest` einen Fehlschlag weiter, statt ihn für diesen Test zu verbuchen.
        pruefer = Weg("test_kein_parameter_schaltet_frei")
        with mock.patch.object(vollmacht, "WIRKSAM", frozenset({"E16-05"})):
            # Gegenprobe: Mit gültiger Rücknahme liefert der Weg an der wirksamen Zeile ein Ergebnis, ohne Rücknahme verweigert er nur wegen ihr.
            self.assertEqual(vollmacht.weg("ziel.anlegen", "Warum", vollmacht.RUECKNAHME_NICHT)["meldung"], {"ruecknahme": vollmacht.RUECKNAHME_NICHT})
            with self.assertRaises(kern.Verweigert) as ohne:
                vollmacht.weg("ziel.anlegen", "Warum")
            self.assertEqual(ohne.exception.grund, "pflichtfeld_leer:ruecknahme")
            with self.assertRaises(AssertionError) as fehler:
                pruefer.test_kein_parameter_schaltet_frei()
        self.assertIn("not raised", str(fehler.exception))
        pruefer.test_kein_parameter_schaltet_frei()  # ohne wirksame Zeile (setUp) grün

    def test_keine_umgebungsvariable_schaltet_frei(self):
        werte = {"COASE_VOLLMACHT": "1", "VOLLMACHT": "1", "COASE_VOLLMACHT_ZEILEN": "E16-05", "WIRKSAME_ZEILEN": "E16-05"}
        with self.sitzung(**werte):
            self.nein(self.antwort(), "nur_gruender_terminal")

    def test_kein_datenwert_schaltet_frei(self):
        """Ein zusätzliches Feld macht den Block ungültig. Auch ohne jede Ausnahme, mit passender Fassung, wirkt er auf keiner Handlung."""
        self.block_setzen(block(wirksame_zeilen=["E16-05"]))
        with self.sitzung():
            self.nein(self.antwort(), "vollmacht_ungueltig")
        self.block_setzen(block(ausnahmen=[]))
        for zeile, handlung, art in self.paare():
            with self.subTest(zeile=zeile, handlung=handlung, art=art), self.sitzung():
                self.nein(self.antwort(handlung), "nur_gruender_terminal")  # ohne Ausnahmen im Block nennt auch keine Handlung eine

    def test_auf_zeilen_mit_architektenweg_oeffnet_die_vollmacht_nichts(self):
        with self.sitzung():
            for handlung in handlung_weg.ZEILEN["E16-14"]["cli"]:
                with self.subTest(handlung=handlung):
                    self.nein(self.antwort(handlung), "nur_gruender_terminal")

    def test_ohne_grund(self):
        with self.sitzung():
            for grund in ("", "  "):
                self.nein(self.antwort(grund=grund), "pflichtfeld_leer:grund")
            code, text = self.firma("ziel", "anlegen", "--als", "architekt", "--vollmacht")
        self.assertTrue(text.startswith("REFUSED pflichtfeld_leer:grund"), text)

    def test_ungueltiger_block_wird_verweigert(self):
        veraendert = block()
        veraendert["ausnahmen"] = veraendert["ausnahmen"][1:]
        self.block_setzen(veraendert)
        with self.sitzung():
            self.nein(self.antwort(), "vollmacht_ungueltig")

    def test_inaktiver_oder_fehlender_block_wird_verweigert(self):
        for wert in (block(aktiv=False), None):
            self.block_setzen(wert)
            with self.subTest(block=bool(wert)), self.sitzung():
                self.nein(self.antwort(), "vollmacht_inaktiv")

    def test_block_wird_bei_jedem_aufruf_neu_gelesen(self):
        with self.sitzung():
            self.nein(self.antwort(), "nur_gruender_terminal")
            self.block_setzen(block(aktiv=False))
            self.nein(self.antwort(), "vollmacht_inaktiv")

    def test_zweite_grundlage(self):
        with self.sitzung():
            for mehr in ({"dauerauftrag": "DA-1"}, {"chat_klausel": "Satz"}):
                self.nein(self.antwort(**mehr), "grundlage_doppelt")

    def test_aus_einem_lauf_mit_coase_run(self):
        with self.sitzung(COASE_RUN="L-1"):
            self.nein(self.antwort(), "architekt_nur_ausserhalb_der_firma")

    def test_aus_einem_prozess_von_firma_lauf_ohne_coase_run(self):
        marke = self.home / "laufzeit" / "laeufe" / "L-7" / "prozess.json"
        marke.parent.mkdir(parents=True, exist_ok=True)
        kette = [(os.getpid(), ()), (4242, ()), (1, ())]
        for inhalt in (json.dumps({"run": "L-7", "launcher_pid": 99, "kind_pid": 4242}), "kein json"):  # unlesbare Marke: fail-closed
            marke.write_text(inhalt, encoding="utf-8")
            with self.subTest(inhalt=inhalt), self.sitzung(), mock.patch.object(kern, "elternkette", return_value=kette):
                self.nein(self.antwort(), "architekt_nur_ausserhalb_der_firma")

    def test_unlesbare_elternkette_sperrt(self):
        for ersatz in ({"return_value": []}, {"side_effect": OSError("unlesbar")}):
            with self.subTest(ersatz=list(ersatz)), self.sitzung(), mock.patch.object(kern, "elternkette", **ersatz):
                self.nein(self.antwort(), "architekt_nur_ausserhalb_der_firma")

    def pruefe_aus_einem_lauf_ueber_den_notweg(self):
        """Jeder `einspielen`-Befehl aus internes Dokument, den ein Lauf mit `--als architekt --vollmacht --grund` aufruft, wird verweigert, mit und ohne COASE_RUN;
        der Zustand bleibt unverändert."""
        text = (Path(__file__).resolve().parents[1] / "NOTWEG.md").read_text(encoding="utf-8")
        befehle = sorted(set(re.findall(r"`(?:\./firma )?(einspielen --[^`]+)`", text)))
        # Der Rückweg (Zurückspielen, Schritt 3) und die Probe der Zeile E16-09 stehen in internes Dokument; fehlt einer, prüft der Test zu wenig.
        self.assertIn("einspielen --ref org-v0.18.0 --mensch gruender", befehle)
        self.assertIn("einspielen --ref=--detach --mensch gruender", befehle)
        marke = self.home / "laufzeit" / "laeufe" / "L-7" / "prozess.json"
        marke.parent.mkdir(parents=True, exist_ok=True)
        marke.write_text(json.dumps({"run": "L-7", "launcher_pid": 99, "kind_pid": 4242}), encoding="utf-8")
        kette = [(os.getpid(), ()), (4242, ()), (1, ())]
        with self.sitzung():
            self.antwort()  # wie oben: Verwaltungszeilen der ersten Weigerung gehören nicht zum Vergleich
        vorher = self.zustand()
        laeufe = (("mit COASE_RUN", {"COASE_RUN": "L-7"}, contextlib.nullcontext),
                  ("ohne COASE_RUN", {}, lambda: mock.patch.object(kern, "elternkette", return_value=kette)))
        for befehl in befehle:
            for name, umgebung, prozess in laeufe:
                with self.subTest(befehl=befehl, lauf=name), self.sitzung(**umgebung), prozess():
                    code, ausgabe = self.firma(*shlex.split(befehl), "--als", "architekt", "--vollmacht", "--grund", "Warum")
                    self.assertEqual(code, 1, ausgabe)
                    self.assertTrue(ausgabe.startswith("REFUSED architekt_nur_ausserhalb_der_firma"), ausgabe)
        self.assertEqual(self.zustand(), vorher)


class Deckel(FirmaTest):
    """k1 (d): die Deckelregel der Ausnahme (e) als reine Regel. An den Handlungen für Budget und Kosten ist sie nicht eingehängt (S-646b)."""

    def abgelehnt(self, gruender_wert, neu):
        with self.assertRaises(kern.Verweigert) as fehler:
            vollmacht.deckel_pruefen(gruender_wert, neu)
        self.assertEqual(fehler.exception.grund, "vollmacht_ausnahme:e")

    def test_genau_das_doppelte_ist_erlaubt(self):
        for gruender_wert, neu in ((100, 200), (12.5, 25.0), (100, 0), (0, 0)):
            with self.subTest(gruender_wert=gruender_wert, neu=neu):
                self.assertIsNone(vollmacht.deckel_pruefen(gruender_wert, neu))

    def test_obergrenze_plus_eins_verweigert(self):
        self.abgelehnt(100, 201)
        self.abgelehnt(0, 1)

    def test_zweite_erhoehung_ueber_der_obergrenze_verweigert(self):
        """Maßstab bleibt der Wert des Gründers (100), nicht der unter der Vollmacht gesetzte (150)."""
        vollmacht.deckel_pruefen(100, 150)
        self.abgelehnt(100, 250)

    def test_ohne_wert_des_gruenders_verweigert(self):
        self.abgelehnt(None, 0)
        self.abgelehnt(None, 1)

    def test_kein_betrag_verweigert(self):
        for wert in (True, "100", -1, float("nan"), float("inf"), None):
            with self.subTest(wert=wert):
                self.abgelehnt(100, wert)
                self.abgelehnt(wert, 1)


class Gruenderwert(FirmaTest):
    """k1 (d): Maßstab ist der letzte Wert, den der Gründer selbst und ohne Vollmacht für dieselbe Größe gesetzt hat."""

    PLAN = ("plan", "einheit", "A", "betrieb")

    def plan(self, betrag, mensch="gruender"):
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch(mensch, "einheit", "A", "betrieb", betrag))

    def anfrage(self, art, gegenstand):
        with self.als("stabs-agent"):
            return self.ok(freigabe.freigabe_anfragen(art, "w", "w", "r", "r", "n", gegenstand))["id"]

    def eintrag(self, betrag, **anders):
        """Eine Kettenzeile des Gründers, in einzelnen Feldern verändert."""
        return {"art": "controlling.plan_setzen_mensch", "ergebnis": "DECIDED", "agent": "mensch:gruender", "art_akteur": "mensch", "wie": {"weg": "terminal"},
                "auftrag": "", "daten": {"ebene": "einheit", "id": "A", "topf": "betrieb", "betrag": betrag}, **anders}

    def test_ohne_wert_none(self):
        self.assertIsNone(vollmacht.gruender_wert(self.PLAN))

    def test_der_letzte_wert_je_groesse(self):
        """Die drei Größen: Plan, Wochenbudget je Einheit, Kosten."""
        self.plan(100)
        self.plan(40)
        with self.als(None):
            self.ok(controlling.kosten_setzen_mensch("gruender", "server", "fix", 300))
            self.ok(controlling.wochenbudget_setzen_mensch("gruender", "A", 50))
            self.ok(controlling.wochenbudget_setzen_mensch("gruender", "A", 80, diese_woche=True))
        for groesse, wert in ((self.PLAN, 40), (("kosten", "server"), 300), (("wochenbudget", "A"), 50)):
            with self.subTest(groesse=groesse):
                self.assertEqual(vollmacht.gruender_wert(groesse), wert)
        for fremd in (("plan", "einheit", "A", "weiterentwicklung"), ("plan", "einheit", "Q", "betrieb"), ("kosten", "anderes"), ("wochenbudget", "Q")):
            with self.subTest(fremd=fremd):
                self.assertIsNone(vollmacht.gruender_wert(fremd))

    def test_wert_des_sparrings_zaehlt_nicht(self):
        self.plan(100)
        self.plan(500, mensch="sparring")
        self.assertEqual(vollmacht.gruender_wert(self.PLAN), 100)

    def test_erteilte_freigabe_zaehlt_und_bleibt(self):
        """Eine von Gruender erteilte Freigabe nimmt niemand zurück, ihr Wert bleibt deshalb sein letzter."""
        self.plan(100)
        kennung = self.anfrage("budget", {"ebene": "einheit", "id": "A", "topf": "betrieb", "betrag": 10})
        self.assertEqual(vollmacht.gruender_wert(self.PLAN), 100)  # offen setzt nichts
        with self.als(None):
            self.ok(freigabe.erteilen(kennung, "gruender"))
        self.assertEqual(vollmacht.gruender_wert(self.PLAN), 10)
        with self.als(None):
            self.nein(freigabe.ablehnen(kennung, "gruender", "zurück"), "bereits_entschieden")
        self.assertEqual(vollmacht.gruender_wert(self.PLAN), 10)

    def test_freigabe_des_sparrings_zaehlt_auch_nach_ruecknahme_nicht(self):
        self.plan(100)
        kennung = self.anfrage("budget", {"ebene": "einheit", "id": "A", "topf": "betrieb", "betrag": 10})
        with self.als(None):
            self.ok(freigabe.erteilen(kennung, "sparring"))
        self.assertEqual(vollmacht.gruender_wert(self.PLAN), 100)
        with self.als(None):
            self.ok(freigabe.ablehnen(kennung, "gruender", "zurück"))
        self.assertEqual(vollmacht.gruender_wert(self.PLAN), 100)

    def test_erteilte_freigabe_der_art_kosten(self):
        kennung = self.anfrage("kosten", {"posten": "server", "art": "fix", "jahreswert": 70})
        with self.als(None):
            self.ok(freigabe.erteilen(kennung, "gruender"))
        self.assertEqual(vollmacht.gruender_wert(("kosten", "server")), 70)

    def test_nur_die_eigene_handlung_des_gruenders_zaehlt(self):
        """Weder ein Weg des Architekten (auch ein künftiger der Vollmacht) noch ein Lauf, ein Agent oder eine Weigerung setzt einen Deckel."""
        eigen = self.eintrag(100)
        self.assertEqual(vollmacht.gruender_wert(self.PLAN, [self.eintrag(100, wie={"weg": "stab_sitzung"})]), 100)
        for anders in ({"wie": {"weg": "chat"}}, {"wie": {"weg": "dauerauftrag"}}, {"wie": {"weg": "vollmacht"}}, {"wie": {"weg": "lauf"}}, {"wie": {}},
                       {"auftrag": {"art": "vollmacht"}}, {"agent": "mensch:sparring"}, {"agent": "stabs-agent"}, {"art_akteur": "agent"}, {"ergebnis": "REFUSED"}):
            with self.subTest(anders=anders):
                self.assertEqual(vollmacht.gruender_wert(self.PLAN, [eigen, self.eintrag(900, **anders)]), 100)
                self.assertIsNone(vollmacht.gruender_wert(self.PLAN, [self.eintrag(900, **anders)]))

    def test_zwei_erhoehungen_schaukeln_sich_nicht_hoch(self):
        kette = [self.eintrag(100), self.eintrag(150, wie={"weg": "chat"}, auftrag={"art": "vollmacht"})]
        with self.assertRaises(kern.Verweigert) as fehler:
            vollmacht.deckel_pruefen(vollmacht.gruender_wert(self.PLAN, kette), 250)
        self.assertEqual(fehler.exception.grund, "vollmacht_ausnahme:e")


FELDER = {"handlung": "ziel.anlegen", "gegenstand": "Ziel Z-1", "ziel": "Messzeit senken", "wozu": "Läufe sollen weniger Zeit kosten.",
          "danach": "Die Planung kann starten.", "ruecknahme": "./firma verwerfen Z-1 --grund x --mensch gruender",
          "klasse": "routine"}  # S-665: Pflichtfeld am Ende


class Nachricht(FirmaTest):
    """k1 (d): die Funktion für info.gruender.entscheidung."""

    def stand(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT * FROM nachrichten ORDER BY rowid")]

    def melden(self, felder, fassung="f" * 64):
        """Wie ein Aufrufer: erst die Zustandsänderung (hier eine Nachricht als Stellvertreter), dann in derselben Transaktion die Meldung."""
        with self.als(None), kern.transaktion() as db:
            bus.systemnachricht(db, "takt", "gruender", "info.system.notice", "zustandsaenderung")
            return vollmacht.entscheidung_melden(db, fassung, "Z-1", felder)

    def abgelehnt(self, grund, felder, **anders):
        with self.assertRaises(kern.Verweigert) as fehler:
            self.melden(felder, **anders)
        self.assertEqual(fehler.exception.grund, grund)
        self.assertEqual(self.stand(), [], "Auch die Zustandsänderung ist zurückgerollt")

    def test_genau_eine_nachricht_mit_allen_feldern_und_grundlage(self):
        kennung = self.melden(FELDER)
        meldungen = [n for n in self.stand() if n["code"] == bus.ENTSCHEIDUNG]
        self.assertEqual([(n["id"], n["von"], n["an"], n["frist"], n["status"]) for n in meldungen], [(kennung, "plattform", "gruender", "", "offen")])
        zeilen = meldungen[0]["inhalt"].split("\n")
        self.assertEqual([z.split(":")[0] for z in zeilen], ["Handlung", "Gegenstand", "Ziel", "Wozu", "Danach", "Rücknahme", "klasse"])  # S-665: klasse
        eintrag = self.letzter("vollmacht.entscheidung")["daten"]
        self.assertEqual((eintrag["nachricht"], eintrag["grundlage"], eintrag["fassung"]), (kennung, "vollmacht", "f" * 64))

    def test_nachricht_weckt_niemanden(self):
        kennung = self.melden(FELDER)
        with kern.lesen() as db:
            self.assertEqual(bus.weckende(db, [kennung]), [])

    def test_fehlendes_leeres_oder_platzhalter_feld_aendert_nichts(self):
        faelle = [({k: v for k, v in FELDER.items() if k != "ziel"}, "pflichtfeld_leer:ziel"), ({**FELDER, "wozu": "  "}, "pflichtfeld_leer:wozu"),
                  ({**FELDER, "danach": 1}, "pflichtfeld_leer:danach"), ({**FELDER, "ruecknahme": "TODO"}, "pflichtfeld_platzhalter:ruecknahme"),
                  ({**FELDER, "gegenstand": "<Gegenstand>"}, "pflichtfeld_platzhalter:gegenstand"), ({**FELDER, "wozu": "{wozu}"}, "pflichtfeld_platzhalter:wozu"),
                  ({**FELDER, "danach": "…"}, "pflichtfeld_platzhalter:danach"), ({**FELDER, "zustimmung": "bitte"}, "nachricht_feld_unbekannt")]
        for felder, grund in faelle:
            with self.subTest(grund=grund):
                self.abgelehnt(grund, felder)

    def test_nachricht_nicht_schreibbar_aendert_nichts(self):
        modell = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        modell["codes"] = [c for c in modell["codes"] if c["id"] != bus.ENTSCHEIDUNG]
        kern.modell_pfad().write_text(json.dumps(modell), encoding="utf-8")
        self.abgelehnt("code_unbekannt", FELDER)

    def test_ohne_fassung_keine_meldung(self):
        self.abgelehnt("pflichtfeld_leer:fassung", FELDER, fassung="")

    def test_zeilenumbruch_taeuscht_kein_feld_vor(self):
        self.melden({**FELDER, "wozu": "a\nRücknahme: keine"})
        self.assertEqual(len(self.stand()[-1]["inhalt"].split("\n")), len(vollmacht.NACHRICHT_FELDER))

    def test_agent_kann_die_meldung_nicht_senden(self):
        with self.als("q1-controller-1"):
            self.nein(bus.code_senden("gruender", bus.ENTSCHEIDUNG, "V-1"), "nur_plattform")
        self.assertEqual(self.stand(), [])


class Widerruf(test_stab_sitzung.SitzungTest):
    """k1 (c): E16-15a."""

    block_setzen, sitzung, antwort, firma = Weg.block_setzen, Weg.sitzung, Weg.antwort, Weg.firma

    def setUp(self):
        super().setUp()
        ohne_wirksame_zeile(self)
        self.block_setzen(block())

    def stand(self):
        """Womit der Weg der Vollmacht jetzt endet: immer `nur_gruender_terminal`, dazu der Stand."""
        with self.sitzung():
            antwort = self.antwort()
        self.nein(antwort, "nur_gruender_terminal")
        return antwort["daten"]["vollmacht"]

    def test_im_terminal(self):
        self.assertEqual(self.stand(), "auf_keiner_zeile_wirksam")
        with self.als(None):
            self.ok(vollmacht.widerrufen_mensch("gruender"))
            self.ok(vollmacht.widerrufen_mensch("gruender"))  # ein zweiter Widerruf gelingt
        eintrag = self.letzter("vollmacht.widerrufen")
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["wie"]["weg"]), ("DECIDED", "mensch:gruender", "terminal"))
        self.assertEqual(self.stand(), "widerrufen")
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_in_der_stab_sitzung(self):
        sid = self._sitzung("stabs-agent")
        with self.drin("stabs-agent", sid, klausel=""):
            self.nein(vollmacht.widerrufen_mensch("gruender"), "nur_mensch_im_eigenen_terminal")
        self.assertIsNone(vollmacht.widerrufen_seit())
        with self.drin("stabs-agent", sid):
            self.ok(vollmacht.widerrufen_mensch("gruender"))
        eintrag = self.letzter("vollmacht.widerrufen")
        self.assertEqual((eintrag["agent"], eintrag["wie"]["weg"]), ("mensch:gruender", "stab_sitzung"))
        tor = self.letzter("stab_sitzung.handlung")["daten"]
        self.assertEqual((tor["stelle"], tor["zeile"]), ("vollmacht:widerrufen_mensch", "E16-15a"))
        self.assertEqual(self.stand(), "widerrufen")

    def test_architektenweg_verweigert(self):
        for weg in ("chat", "dauerauftrag"):
            with self.subTest(weg=weg), kern.im_kontext(architekt(weg)):
                self.nein(vollmacht.widerrufen_mensch("gruender"), "nur_gruender_terminal")
        grundlagen = (("--vollmacht", "--grund", "Warum"), ("--chat-klausel", "Widerrufe.", "--chat-zeit", kern.jetzt_iso(), "--chat-sitzung", "s"),
                      ("--dauerauftrag", "DA-1"))
        for grundlage in grundlagen:
            with self.subTest(grundlage=grundlage[0]), self.sitzung():
                code, text = self.firma("vollmacht", "widerrufen", "--mensch", "gruender", "--als", "architekt", *grundlage)
                self.assertEqual(code, 1, text)
                erwartet = grund_ohne_zeile("vollmacht.widerrufen") if grundlage[0] == "--vollmacht" else "nur_gruender_terminal"
                self.assertTrue(text.startswith(f"REFUSED {erwartet}"), text)
        with self.als("unternehmensarchitekt"):
            self.nein(vollmacht.widerrufen_mensch("gruender"), "nur_mensch_im_eigenen_terminal")
        self.assertIsNone(vollmacht.widerrufen_seit())

    def test_gilt_auch_fuer_neuen_und_ungueltigen_block(self):
        veraendert = block()
        veraendert["ausnahmen"] = veraendert["ausnahmen"][1:]
        for wert in (veraendert, None):
            self.block_setzen(wert)
            with self.subTest(block=bool(wert)), self.als(None):
                self.ok(vollmacht.widerrufen_mensch("gruender"))
        self.block_setzen(block(seit="2027-01-01T00:00:00+00:00"))
        self.assertEqual(self.stand(), "widerrufen")

    def test_nur_gruender_und_fassung(self):
        with self.als(None):
            self.nein(vollmacht.widerrufen_mensch("sparring"), "nur_gruender")
            self.nein(vollmacht.widerrufen_mensch("gruender", fassung="0"), "vollmacht_fassung_abweichend")
        self.assertIsNone(vollmacht.widerrufen_seit())
        with self.als(None):
            self.ok(vollmacht.widerrufen_mensch("gruender", fassung=block()["fassung"], grund="Zurück"))
        self.assertIsNotNone(vollmacht.widerrufen_seit())

    def test_nur_ein_decided_eintrag_zaehlt(self):
        self.assertIsNone(vollmacht.widerrufen_seit([{"art": "vollmacht.widerrufen", "ergebnis": "REFUSED", "ts": "t"}, {"art": "x", "ergebnis": "DECIDED"}]))
        self.assertEqual(vollmacht.widerrufen_seit([{"art": "vollmacht.widerrufen", "ergebnis": "DECIDED", "ts": "t"}]), "t")


class Setzen(test_stab_sitzung.SitzungTest):
    """k1 (c): E16-15b, `vollmacht setzen` geht nur im eigenen Terminal des Gründers und hebt den Widerruf nur für die laufende Fassung auf."""

    block_setzen, sitzung, antwort, firma, stand = Weg.block_setzen, Weg.sitzung, Weg.antwort, Weg.firma, Widerruf.stand

    def setUp(self):
        super().setUp()
        ohne_wirksame_zeile(self)
        self.block_setzen(block())
        with self.als(None):
            self.ok(vollmacht.widerrufen_mensch("gruender"))

    def setzen(self, mensch="gruender", fassung=None):
        return vollmacht.setzen_mensch(mensch, block()["fassung"] if fassung is None else fassung)

    def unveraendert_widerrufen(self):
        self.assertIsNotNone(vollmacht.widerrufen_seit())
        self.assertEqual([e for e in self.kette() if e["art"] == "vollmacht.setzen" and e["ergebnis"] == "DECIDED"], [])

    def test_im_terminal_hebt_den_widerruf_auf_und_oeffnet_kein_tor(self):
        self.assertEqual(self.stand(), "widerrufen")
        with self.als(None):
            self.ok(self.setzen())
        eintrag = self.letzter("vollmacht.setzen")
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["wie"]["weg"]), ("DECIDED", "mensch:gruender", "terminal"))
        self.assertIsNone(vollmacht.widerrufen_seit())
        self.assertEqual(self.stand(), "auf_keiner_zeile_wirksam")
        with self.als(None):
            self.ok(vollmacht.widerrufen_mensch("gruender"))  # ein neuer Widerruf gilt wieder
        self.assertEqual(self.stand(), "widerrufen")
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_aus_der_stab_sitzung_und_der_sitzung_des_architekten_verweigert(self):
        for agent in ("stabs-agent", "unternehmensarchitekt"):
            sid = self._sitzung(agent)
            with self.subTest(agent=agent), self.drin(agent, sid):
                self.assertEqual(kern.stab_sitzung_beleg(), "")  # die Sitzung selbst ist gültig, es liegt nicht an einer kaputten Marke oder Kette
                antwort = self.setzen()
                self.nein(antwort, "nur_mensch_im_eigenen_terminal")
                # Den Grund nennt `kern` nur dem Stab; die Sitzung des Architekten bekommt die Antwort ohne ihn.
                self.assertEqual(antwort["daten"].get("stab_sitzung"), "handlung_nicht_in_liste" if agent == kern.STAB_AGENT else None)
        self.unveraendert_widerrufen()

    def test_architektenweg_verweigert(self):
        for weg in ("chat", "dauerauftrag"):
            with self.subTest(weg=weg), kern.im_kontext(architekt(weg)):
                self.nein(self.setzen(), "nur_gruender_terminal")
        grundlagen = (("--vollmacht", "--grund", "Warum"), ("--chat-klausel", "Setze.", "--chat-zeit", kern.jetzt_iso(), "--chat-sitzung", "s"),
                      ("--dauerauftrag", "DA-1"))
        for grundlage in grundlagen:
            with self.subTest(grundlage=grundlage[0]), self.sitzung():
                code, text = self.firma("vollmacht", "setzen", "--fassung", block()["fassung"], "--mensch", "gruender", "--als", "architekt", *grundlage)
                self.assertEqual(code, 1, text)
                self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
        with self.sitzung():  # ohne --als, mit --mensch gruender: Das Merkmal der Sitzung zählt, nicht der Parameter
            code, text = self.firma("vollmacht", "setzen", "--fassung", block()["fassung"], "--mensch", "gruender")
            self.assertEqual(code, 1, text)
            self.assertTrue(text.startswith("REFUSED nur_mensch_im_eigenen_terminal"), text)
        self.unveraendert_widerrufen()

    def test_nur_gruender_mit_laufender_fassung_und_gueltigem_block(self):
        with self.als(None):
            self.nein(self.setzen("sparring"), "nur_gruender")
            self.nein(self.setzen(fassung=""), "pflichtfeld_leer:fassung")
            self.nein(self.setzen(fassung="0"), "vollmacht_fassung_abweichend")
        self.block_setzen(block(aktiv=False))
        with self.als(None):
            self.nein(self.setzen(fassung=block(aktiv=False)["fassung"]), "vollmacht_inaktiv")
        self.block_setzen({**block(), "seit": "2027-01-01T00:00:00+00:00"})  # Inhalt passt nicht zur Fassung
        with self.als(None):
            self.nein(self.setzen(), "vollmacht_ungueltig")
        self.unveraendert_widerrufen()

    def test_gilt_nur_fuer_die_genannte_fassung(self):
        with self.als(None):
            self.ok(self.setzen())
        self.block_setzen(block(seit="2027-01-01T00:00:00+00:00"))
        self.assertEqual(self.stand(), "widerrufen")
        self.block_setzen(block())
        self.assertEqual(self.stand(), "auf_keiner_zeile_wirksam")

    def test_nur_die_eigene_handlung_im_terminal_hebt_auf(self):
        widerruf = {"art": "vollmacht.widerrufen", "ergebnis": "DECIDED", "ts": "t"}
        gut = {"art": "vollmacht.setzen", "ergebnis": "DECIDED", "agent": "mensch:gruender", "art_akteur": "mensch", "wie": {"weg": "terminal"},
               "daten": {"fassung": block()["fassung"]}}
        self.assertIsNone(vollmacht.widerrufen_seit([widerruf, gut]))
        self.assertEqual(vollmacht.widerrufen_seit([gut, widerruf]), "t")  # Die Reihenfolge zählt: Der spätere Widerruf gilt
        for anders in ({"wie": {"weg": "stab_sitzung"}}, {"wie": {"weg": "chat"}}, {"wie": {}}, {"auftrag": {"art": "vollmacht"}}, {"agent": "mensch:sparring"},
                       {"art_akteur": "agent"}, {"ergebnis": "REFUSED"}, {"daten": {}}, {"daten": {"fassung": "0"}}):
            with self.subTest(anders=anders):
                self.assertEqual(vollmacht.widerrufen_seit([widerruf, {**gut, **anders}]), "t")


class Doku(FirmaTest):
    """In plattformen/: je Dokument der Abschnitt zur Vollmacht mit dem Stand seit der Freischaltung (S-647)."""

    def abschnitt(self, name, titel):
        zeilen = (Path(__file__).resolve().parents[1] / name).read_text(encoding="utf-8").split("\n")
        anfaenge = [n for n, zeile in enumerate(zeilen) if zeile == titel]
        self.assertEqual(len(anfaenge), 1, f"{name}: genau ein Abschnitt „{titel}“")
        rest = zeilen[anfaenge[0] + 1:]
        ende = next((n for n, zeile in enumerate(rest) if zeile.startswith("## ")), len(rest))
        return " ".join(" ".join(rest[:ende]).split())

    def test_schnittstellen(self):
        text = self.abschnitt("SCHNITTSTELLEN.md", "## Vollmacht des Architekten (S-696, Fundament)")
        for teil in ("Seit S-647 sind Zeilen von E-16 wirksam", "Wirksame Zeilen (S-647)", "vollmacht_architekt", "--als architekt --vollmacht"):
            self.assertIn(teil, text)
        self.assertNotIn("wirkt auf keiner Zeile von E-16", text)

    def pruefe_notweg(self):
        text = self.abschnitt("NOTWEG.md", "## Vollmacht des Architekten")
        for teil in ("Die Vollmacht wirkt auf den Zeilen E16-01, E16-02, E16-04 bis E16-11 und E16-13", "--als architekt --vollmacht",
                     "vollmacht widerrufen --mensch gruender"):
            self.assertIn(teil, text)
        self.assertNotIn("wirkt auf keiner Zeile von E-16", text)


class Anzeige(FirmaTest):
    """k1 (d): „Vom Architekten entschieden“ in der lokalen Lage."""

    def melden(self, **anders):
        with self.als(None), kern.transaktion() as db:
            return vollmacht.entscheidung_melden(db, "f" * 64, "Z-1", {**FELDER, **anders})

    def altern(self, kennung, tage):
        zeit = (kern.jetzt() - timedelta(days=tage)).isoformat(timespec="seconds")
        with kern.transaktion() as db:
            db.execute("UPDATE nachrichten SET erstellt = ? WHERE id = ?", (zeit, kennung))

    def liste(self):
        with kern.lesen() as db:
            return [e["id"] for e in vollmacht.entscheidungen(db)]

    def abschnitt(self, text, kennung):
        teil = text.split("## Vom Architekten entschieden (1)")[1].split("\n## ")[0]
        self.assertIn(kennung, teil)
        for wert in FELDER.values():
            self.assertIn(wert, teil)

    def test_lage_zeigt_die_entscheidung_mit_allen_feldern(self):
        kennung = self.melden()
        ausgabe = io.StringIO()
        with contextlib.redirect_stdout(ausgabe):
            self.assertEqual(cli.lage(None), 0)
        self.abschnitt(ausgabe.getvalue(), kennung)

    def test_datenquelle_des_dashboards_zeigt_die_entscheidung(self):
        kennung = self.melden()
        self.abschnitt(dashboard.unternehmen(lokal=True), kennung)

    def test_ohne_entscheidung_steht_keine(self):
        self.assertIn("## Vom Architekten entschieden (0)\n\nLetzte 7 Tage. Nur zur Kenntnis, niemand wartet auf dich.\n\nkeine\n", dashboard.unternehmen(lokal=True))

    def test_nur_die_letzten_sieben_tage(self):
        alt, jung = self.melden(), self.melden()
        self.altern(alt, 8)
        self.altern(jung, 6)
        self.assertEqual(self.liste(), [jung])

    def test_erledigte_meldung_bleibt_sichtbar(self):
        kennung = self.melden()
        with kern.transaktion() as db:
            db.execute("UPDATE nachrichten SET status = 'erledigt' WHERE id = ?", (kennung,))
        self.assertEqual(self.liste(), [kennung])

    def test_fremder_absender_oder_empfaenger_zaehlt_nicht(self):
        for spalte, wert in (("von", "q1-controller-1"), ("an", "sparring"), ("code", "info.system.notice")):
            with self.subTest(spalte=spalte):
                kennung = self.melden()
                with kern.transaktion() as db:
                    db.execute(f"UPDATE nachrichten SET {spalte} = ? WHERE id = ?", (wert, kennung))
                self.assertNotIn(kennung, self.liste())

    def test_bericht_an_die_grundstruktur_ohne_abschnitt_und_freitext(self):
        self.melden()
        text = dashboard.unternehmen()
        self.assertNotIn("Vom Architekten entschieden", text)
        self.assertNotIn(FELDER["wozu"], text)

    def test_meldung_ist_kein_punkt_bei_dir(self):
        """Informieren, nicht warten: Die Meldung steht nie unter „Bei dir“."""
        self.melden()
        with kern.lesen() as db:
            self.assertEqual(dashboard.bei_dir(db), [])


# --- U17j (k3, zwei Befunde low der blinden Prüfung von U17g): Die Vollmacht bleibt, wie sie vor U17g war -------------------------------------------------
# Am alten Stand (ef299c22) liefert `zeile_wirksam` für `verwerfen.story` und `verwerfen.feature` True (E16-07 steht in WIRKSAM), und `architektenweg_pruefen`
# lässt `story.fortsetzen` unter der Vollmacht ohne Prüfung durch (E16-16 hat die Bindung `architektenweg`); darum ist jeder Fall dort rot.
VOLLMACHT_AUFTRAG = {**architekt("vollmacht"), "auftrag": {"art": "vollmacht", "fassung": "f" * 64, "grund": "Probe U17j"}}


class U17jVollmacht(FirmaTest):
    def verweigert(self, aufruf):
        with kern.im_kontext(VOLLMACHT_AUFTRAG), self.assertRaises(kern.Verweigert) as r:
            aufruf()
        return r.exception

    def test_s3_zeile_wirksam_fuer_story_und_feature_false(self):
        self.assertEqual(handlung_weg.ZEILEN["E16-07"]["intern"], ("verwerfen.ziel_freigegeben", *handlung_weg.VERWERFEN_STAB_SITZUNG.values()))
        for handlung in handlung_weg.VERWERFEN_STAB_SITZUNG.values():
            with self.subTest(handlung=handlung):
                self.assertEqual(handlung_weg.zeile_fuer(handlung)["id"], "E16-07", "die Zeile der Stab-Sitzung bleibt")
                self.assertIsNone(vollmacht._zeile_der_vollmacht(handlung))
                self.assertIs(vollmacht.zeile_wirksam(handlung), False)
        # Gegenprobe: das freigegebene Ziel (S-647) und der Befehl `verwerfen` bleiben wirksam, WIRKSAM ist unverändert
        self.assertIs(vollmacht.zeile_wirksam("verwerfen.ziel_freigegeben"), True)
        self.assertIs(vollmacht.zeile_wirksam("verwerfen"), True)
        self.assertIn("E16-07", vollmacht.WIRKSAM)

    def test_s3_negativ_zeile_pruefen_verweigert_story_und_feature(self):
        """Auch die zweite Prüfung der Vollmacht (`zeile_pruefen`) lässt die Namen der Stab-Sitzung nie durch, vor jedem Lesen von Block und Kette."""
        for handlung in handlung_weg.VERWERFEN_STAB_SITZUNG.values():
            with self.subTest(handlung=handlung), mock.patch.object(vollmacht, "pruefen") as gelesen:
                fehler = self.verweigert(lambda: vollmacht.zeile_pruefen(handlung))
                self.assertEqual((fehler.grund, fehler.daten["vollmacht"], fehler.daten["zeile"]), ("nur_gruender_terminal", "auf_keiner_zeile_wirksam", ""))
                gelesen.assert_not_called()

    def test_s3_architektenweg_prueft_story_fortsetzen_unter_der_vollmacht(self):
        """Wie vor U17g: unter der Vollmacht geht `story.fortsetzen` an `vollmacht.zeile_pruefen` und verweigert `nur_gruender_terminal`, weil keine Zeile wirkt."""
        self.assertEqual(handlung_weg.ZEILEN["E16-16"]["bindung"], handlung_weg.ARCHITEKTENWEG)
        self.assertEqual(handlung_weg.VOLLMACHT_WIE_OHNE_ZEILE, frozenset({"E16-16", "E16-01a"}))  # OPL-205
        with mock.patch.object(vollmacht, "zeile_pruefen", wraps=vollmacht.zeile_pruefen) as pruefung:
            fehler = self.verweigert(lambda: handlung_weg.architektenweg_pruefen("story.fortsetzen"))
        pruefung.assert_called_once_with("story.fortsetzen", "")
        self.assertEqual((fehler.grund, fehler.daten["vollmacht"]), ("nur_gruender_terminal", "auf_keiner_zeile_wirksam"))
        # Gegenprobe: E16-03 und E16-14 (Bindung `architektenweg`) gehen unter der Vollmacht wie bisher nicht an `zeile_pruefen`; ohne Vollmacht (Chat,
        # Dauerauftrag) bindet E16-16 den Architektenweg weiter nicht.
        with mock.patch.object(vollmacht, "zeile_pruefen") as pruefung, kern.im_kontext(VOLLMACHT_AUFTRAG):
            handlung_weg.architektenweg_pruefen("aussen.beginnen")
            handlung_weg.architektenweg_pruefen("freigabe.erteilen", "kriterium")
        pruefung.assert_not_called()
        for weg in ("chat", "dauerauftrag"):
            with self.subTest(weg=weg), kern.im_kontext(architekt(weg)):
                handlung_weg.architektenweg_pruefen("story.fortsetzen")
