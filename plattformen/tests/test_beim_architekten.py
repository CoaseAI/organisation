"""S-664 (E7-e2, F-190): die Liste „Beim Architekten“ in `firma lage` und in der Datenquelle des Dashboards (`dashboard.export_json`).

Dort steht, was der Architekt ohne Wort des Gründers bedienen darf: offene Außenschritte unter einem gültigen Dauerauftrag (nach dem Mandat) oder unter der
aktiven Vollmacht, soweit E-16 sie für das Verb wirksam macht, und offene Anträge auf Freigabe unter der aktiven Vollmacht ohne Ausnahme. Was dort steht, steht
nicht unter „Bei dir“. Kennung, Art und Alter in Stunden, die Älteste zuerst. Dieselben Regeln wie beim Bedienen (`aussen.architekt_darf`,
`vollmacht.freigabe_ausnahme`); die Ausnahme (c) an einem Antrag verweigert darum auch das Erteilen unter Vollmacht (Klasse S664ErteilenUnterVollmacht)."""
import contextlib
import io
import json
import re
import unittest
from datetime import timedelta
from unittest import mock

from hilfe import FirmaTest

import cli
import aussen
import controlling
import dashboard
import dauerauftrag
import kern
import planpruefung
import vollmacht
import test_vollmacht_weg  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal
from test_vollmacht import block

UMFANG = ["aussen.beginnen", "aussen.abschliessen", "aussen.ablehnen"]
KENNUNG = re.compile(r"(?<![\w-])(?:AS|A)-[0-9]+(?![\w-])")


def abschnitt(text, titel):
    """Der Abschnitt „## <titel>“ bis zur nächsten Überschrift zweiter Ebene."""
    teile = text.split(f"## {titel}", 1)
    if len(teile) != 2:
        raise AssertionError(f"Abschnitt „{titel}“ fehlt in der Lage")
    return teile[1].split("\n## ", 1)[0]


def tabelle(text):
    """Die Tabelle eines Abschnitts als Liste von {Spalte: Zelle}; ohne Tabelle („keine“) leer."""
    zeilen = [[z.strip() for z in zeile.strip("|").split("|")] for zeile in text.splitlines() if zeile.startswith("|")]
    return [dict(zip(zeilen[0], z)) for z in zeilen[2:]] if zeilen else []


class Basis(FirmaTest):
    def vollmacht_setzen(self, aktiv=True):
        modell = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        modell["platforms"] = {**(modell.get("platforms") or {}), "vollmacht_architekt": block(aktiv=aktiv)}
        kern.modell_pfad().write_text(json.dumps(modell), encoding="utf-8")

    def dauerauftrag_erteilen(self, umfang=UMFANG):
        with self.als(None):
            return self.ok(dauerauftrag.erteilen_mensch("gruender", list(umfang)))["id"]

    def schritt(self, art="messung", tage=0, wirkung="keine", status="anfrage"):
        """Ein offener Außenschritt mit Bediener Gruender, angelegt `tage` Tage vor jetzt."""
        erstellt = (kern.jetzt() - timedelta(days=tage)).isoformat(timespec="seconds")
        with kern.transaktion() as db:
            kennung = kern.neue_id(db, "AS")
            db.execute("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt, wirkung) "
                       "VALUES (?, ?, 'S-1', 'Zweck', 'Ergebnis', 'gruender', '', '[]', '', ?, 'stabs-agent', ?, ?)", (kennung, art, status, erstellt, wirkung))
        return kennung

    def antrag(self, art, gegenstand=None, was="Was", von="stabs-agent", tage=0):
        """Ein offener Antrag auf Freigabe, angelegt `tage` Tage vor jetzt."""
        erstellt = (kern.jetzt() - timedelta(days=tage)).isoformat(timespec="seconds")
        with kern.transaktion() as db:
            kennung = kern.neue_id(db, "A")
            db.execute("INSERT INTO freigaben (id, art, gegenstand, was, warum, risiko, rollback, nachweis, von, status, erstellt) "
                       "VALUES (?, ?, ?, ?, 'Warum', 'r', 'r', 'n', ?, 'offen', ?)", (kennung, art, json.dumps(gegenstand or {}), was, von, erstellt))
        return kennung

    def lage(self):
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus):
            self.assertEqual(cli.lage(None), 0)
        return aus.getvalue()

    def zeilen(self, text=None):
        """Die Zeilen der Liste „Beim Architekten“ aus `firma lage`."""
        return tabelle(abschnitt(text if text is not None else self.lage(), "Beim Architekten"))

    def beim(self, text=None):
        return [z["Kennung"] for z in self.zeilen(text)]

    def bei_dir(self, text=None):
        """Die Kennungen im Abschnitt „Bei dir“ von `firma lage`."""
        return set(KENNUNG.findall(abschnitt(text if text is not None else self.lage(), "Bei dir")))

    def quelle(self):
        return json.loads(dashboard.export_json())["beim_architekten"]

    def punkte_bei_dir(self):
        """Alle Kennungen „Bei dir“ (`dashboard.bei_dir`); die Lage zeigt davon höchstens fünf, den Rest als „und n weitere“."""
        with kern.lesen() as db:
            return {p["kennung"] for p in dashboard.bei_dir(db)}


class S664Aussenschritte(Basis):
    """k1 (a): Außenschritte nach Dauerauftrag oder Vollmacht für die Art."""

    def test_s664_a_dauerauftrag_messung_beim_architekten_nicht_bei_dir(self):
        messung = self.schritt("messung")
        self.dauerauftrag_erteilen()  # nach dem Schritt: der Zeitpunkt der Entstehung spielt keine Rolle
        text = self.lage()
        self.assertIn(messung, self.beim(text))
        self.assertNotIn(messung, self.bei_dir(text))
        self.assertEqual(self.zeilen(text)[0]["Art"], "aussenschritt:messung")
        self.assertEqual([(e["kennung"], e["grundlage"]) for e in self.quelle()], [(messung, "dauerauftrag")])

    def test_s664_a_dauerauftrag_messung_in_arbeit(self):
        """In Arbeit zählt das nächste Verb, abschließen; der Dauerauftrag deckt es."""
        messung = self.schritt("messung", status="in_arbeit")
        self.dauerauftrag_erteilen()
        text = self.lage()
        self.assertEqual((self.beim(text), messung in self.bei_dir(text)), ([messung], False))

    def test_s664_a_go_bei_dir_nicht_beim_architekten(self):
        go = self.schritt("go")
        messung = self.schritt("messung")
        self.dauerauftrag_erteilen()
        text = self.lage()
        self.assertIn(go, self.bei_dir(text))
        self.assertNotIn(go, self.beim(text))
        self.assertEqual(self.beim(text), [messung])
        self.vollmacht_setzen(True)
        with mock.patch.object(vollmacht, "zeile_wirksam", return_value=True):  # auch wenn die Vollmacht die Zeile wirksam machte: Ausnahme (c)
            text = self.lage()
        self.assertIn(go, self.bei_dir(text))
        self.assertNotIn(go, self.beim(text))

    def test_s664_a_ohne_dauerauftrag_und_ohne_vollmacht_bei_dir(self):
        messung = self.schritt("messung")
        text = self.lage()
        self.assertEqual(self.beim(text), [])
        self.assertIn(messung, self.bei_dir(text))
        self.assertIn("## Beim Architekten (0)", text)
        self.vollmacht_setzen(False)
        self.assertEqual(self.beim(), [], "inaktive Vollmacht")
        self.vollmacht_setzen(True)
        with mock.patch.object(vollmacht, "zeile_wirksam", return_value=False):  # aktiv, aber ohne Vollmacht für die Art (E-16)
            text = self.lage()
        self.assertEqual(self.beim(text), [])
        self.assertIn(messung, self.bei_dir(text))
        self.assertEqual(self.quelle(), [])

    def test_s664_a_widerrufener_dauerauftrag_zaehlt_nicht(self):
        messung = self.schritt("messung")
        kennung = self.dauerauftrag_erteilen()
        self.assertEqual(self.beim(), [messung])
        with self.als(None):
            self.ok(dauerauftrag.widerrufen_mensch("gruender", kennung, grund="Ende"))
        text = self.lage()
        self.assertEqual(self.beim(text), [])
        self.assertIn(messung, self.bei_dir(text))

    def test_s664_a_dauerauftrag_ohne_aussenschritte_zaehlt_nicht(self):
        messung = self.schritt("messung")
        self.dauerauftrag_erteilen(["story.fortsetzen"])
        text = self.lage()
        self.assertEqual(self.beim(text), [])
        self.assertIn(messung, self.bei_dir(text))

    def test_s664_a_mandat_gilt_unter_dem_dauerauftrag(self):
        """Wie beim Bedienen (`aussen._mandat_pruefen`): sonstiges und eine Wirkung nach außen bleiben beim Gründer."""
        sonstiges = self.schritt("sonstiges")
        nach_aussen = self.schritt("messung", wirkung="veroeffentlichung")
        probe = self.schritt("probe")
        self.dauerauftrag_erteilen()
        text = self.lage()
        self.assertEqual(self.beim(text), [probe])
        self.assertLessEqual({sonstiges, nach_aussen}, self.bei_dir(text))

    def test_s664_a_vollmacht_fuer_die_art(self):
        """Ohne Dauerauftrag: Die aktive Vollmacht zählt, wenn ihr Weg das Verb an der Zeile von E-16 durchließe, ohne Ausnahme und nach dem Mandat."""
        messung = self.schritt("messung")
        zahlung = self.schritt("messung", wirkung="zahlung")
        sonstiges = self.schritt("sonstiges")
        self.vollmacht_setzen(True)
        with mock.patch.object(vollmacht, "zeile_wirksam", return_value=True):
            text = self.lage()
            quelle = self.quelle()
        self.assertEqual(self.beim(text), [messung])
        self.assertEqual([(e["kennung"], e["grundlage"]) for e in quelle], [(messung, "vollmacht")])
        self.assertLessEqual({zahlung, sonstiges}, self.bei_dir(text))
        self.vollmacht_setzen(False)
        with mock.patch.object(vollmacht, "zeile_wirksam", return_value=True):
            self.assertEqual(self.beim(), [], "inaktive Vollmacht")

    def test_s664_a_zeile_wirksam_folgt_dem_weg_der_vollmacht(self):
        """Dieselbe Regel wie `vollmacht.weg`: `zeile_wirksam` ist wahr genau dann, wenn der Weg der Vollmacht die Handlung an ihrer Zeile von E-16 durchließe."""
        self.vollmacht_setzen(True)
        for verb in ("aussen.beginnen", "aussen.abschliessen", "aussen.ablehnen", "ziel.anlegen", "planung.starten"):
            with self.subTest(verb=verb):
                try:
                    vollmacht.weg(verb, "Warum", test_vollmacht_weg.RUECKNAHME)
                    durch = True
                except kern.Verweigert as fehler:
                    self.assertEqual(fehler.grund, "nur_gruender_terminal", fehler.daten)
                    durch = False
                self.assertEqual(vollmacht.zeile_wirksam(verb), durch)
        self.assertTrue(vollmacht.zeile_wirksam("ziel.anlegen"))
        self.assertTrue(vollmacht.zeile_wirksam("freigabe.erteilen", "kriterium"), "E16-03: Bindung architektenweg, unter Vollmacht durch")
        self.assertTrue(vollmacht.zeile_wirksam("freigabe.erteilen", "budget"))
        with mock.patch.object(vollmacht, "WIRKSAM", frozenset()):
            self.assertFalse(vollmacht.zeile_wirksam("freigabe.erteilen", "kriterium"), "ohne wirksame Zeile mit Art lässt `weg` keine Freigabe durch")
            self.assertFalse(vollmacht.zeile_wirksam("ziel.anlegen"))


class S664Alter(Basis):
    """k1 (b): Alter in Stunden, die Älteste zuerst."""

    def test_s664_b_alter_48_h_vor_schritt_von_heute(self):
        self.dauerauftrag_erteilen()
        heute = self.schritt("messung")
        alt = self.schritt("probe", tage=2)  # später angelegt, aber älter
        zeilen = self.zeilen()
        self.assertEqual([(z["Kennung"], z["Alter"]) for z in zeilen], [(alt, "48 h"), (heute, "0 h")])
        self.assertEqual([(e["kennung"], e["alter_h"]) for e in self.quelle()], [(alt, 48), (heute, 0)])


class S664Antraege(Basis):
    """k1 (c): Anträge unter der aktiven Vollmacht ohne Ausnahme."""

    def test_s664_c_kriterium_in_der_liste_antrag_unter_ausnahme_c_nicht(self):
        self.vollmacht_setzen(True)
        kriterium = self.antrag("kriterium", {"story": "S-1", "antrag": "KA-1"})
        go = self.antrag("aktion", {"frei": True, "wirkung": "veroeffentlichung"})
        text = self.lage()
        self.assertIn(kriterium, self.beim(text))
        self.assertNotIn(kriterium, self.bei_dir(text))
        self.assertNotIn(go, self.beim(text))
        self.assertIn(go, self.bei_dir(text))
        self.assertEqual(next(z for z in self.zeilen(text) if z["Kennung"] == kriterium)["Art"], "freigabe:kriterium")
        self.assertEqual([(e["kennung"], e["grundlage"]) for e in self.quelle()], [(kriterium, "vollmacht")])

    def test_s664_c_inaktive_vollmacht_kein_antrag(self):
        self.dauerauftrag_erteilen()  # ein Dauerauftrag bringt keinen Antrag in die Liste
        antraege = [self.antrag("kriterium", {"story": "S-1"}), self.antrag("regel", {"regel": "kurz", "gilt_fuer": "alle"}, was="Neue Regel")]
        for zustand in ("ohne Block", "inaktiv"):
            if zustand == "inaktiv":
                self.vollmacht_setzen(False)
            with self.subTest(zustand=zustand):
                text = self.lage()
                self.assertEqual(self.beim(text), [])
                self.assertLessEqual(set(antraege), self.bei_dir(text))
                self.assertEqual(self.quelle(), [])

    def test_s664_c_widerrufene_vollmacht_kein_antrag(self):
        self.vollmacht_setzen(True)
        kriterium = self.antrag("kriterium", {"story": "S-1"})
        self.assertEqual(self.beim(), [kriterium])
        with self.als(None):
            self.ok(vollmacht.widerrufen_mensch("gruender"))
        text = self.lage()
        self.assertEqual(self.beim(text), [])
        self.assertIn(kriterium, self.bei_dir(text))

    def test_s664_c_uebrige_ausnahmen_und_selbsterteilung(self):
        self.vollmacht_setzen(True)
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "betrieb", 100))
        budget = {"ebene": "einheit", "id": "A", "topf": "betrieb"}
        drin = [self.antrag("regel", {"regel": "kurz", "gilt_fuer": "alle"}, was="Berichte sind kurz"),
                self.antrag("organisation", {"zustimmung": "ZU-1"}, was="Version 0.0.2"),
                self.antrag("budget", {**budget, "betrag": 200})]  # genau am Deckel des Gründers
        draussen = {"a": self.antrag("organisation", {}, was="Das Mandat in mandates/unternehmensarchitekt.md erweitern"),
                    "b": self.antrag("regel", {"regel": "x", "gilt_fuer": "alle"}, was="Regel X2 ändern"),
                    "d": self.antrag("aktion", {"frei": True, "wirkung": "zahlung"}),
                    "e": self.antrag("budget", {**budget, "betrag": 201}),
                    "e ohne Wert des Gründers": self.antrag("kosten", {"posten": "neu", "art": "fix", "jahreswert": 10}),
                    "Selbsterteilung": self.antrag("organisation", {"zustimmung": "ZU-2"}, was="Version 0.0.3", von="unternehmensarchitekt")}
        text = self.lage()
        self.assertEqual(sorted(self.beim(text)), sorted(drin))
        self.assertIn(f"## Bei dir ({len(draussen)})", text)
        bei_dir = self.punkte_bei_dir()
        self.assertEqual(bei_dir, set(draussen.values()))
        for fall, kennung in draussen.items():
            with self.subTest(fall=fall):
                self.assertNotIn(kennung, self.beim(text))
                self.assertIn(kennung, bei_dir)
        for fall in ("a", "b", "d", "e"):
            with self.subTest(regel=fall), kern.lesen() as db:
                zeile = db.execute("SELECT art, gegenstand, was, warum FROM freigaben WHERE id = ?", (draussen[fall],)).fetchone()
                self.assertEqual(vollmacht.freigabe_ausnahme(zeile["art"], [zeile["was"], zeile["warum"]], json.loads(zeile["gegenstand"])), fall)

    def test_s664_c_unlesbarer_gegenstand_bleibt_bei_dir(self):
        self.vollmacht_setzen(True)
        kennung = self.antrag("kriterium")
        with kern.transaktion() as db:
            db.execute("UPDATE freigaben SET gegenstand = 'kein json' WHERE id = ?", (kennung,))
        with kern.lesen() as db:
            self.assertEqual(dashboard.beim_architekten(db), [])


class S664Datenquelle(Basis):
    """k1 (d): Die Datenquelle des Dashboards liefert dieselben Einträge in derselben Reihenfolge."""

    def test_s664_d_dieselben_eintraege_in_derselben_reihenfolge(self):
        self.vollmacht_setzen(True)
        self.dauerauftrag_erteilen()
        heute = self.schritt("messung")
        antrag = self.antrag("kriterium", {"story": "S-1"}, tage=1)
        alt = self.schritt("review", tage=2)
        lage = [(z["Kennung"], z["Art"], z["Alter"]) for z in self.zeilen()]
        quelle = [(e["kennung"], e["art"], f"{e['alter_h']} h") for e in self.quelle()]
        self.assertEqual([k for k, _, _ in lage], [alt, antrag, heute])
        self.assertEqual(quelle, lage)
        self.assertEqual([a for _, a, _ in lage], ["aussenschritt:review", "freigabe:kriterium", "aussenschritt:messung"])
        schema = json.loads(dashboard.SCHEMA_PFAD.read_text(encoding="utf-8"))
        self.assertEqual(dashboard.schema_fehler(json.loads(dashboard.export_json()), schema), [])

    def test_s664_d_bericht_an_die_grundstruktur_nur_kennungen(self):
        """Ohne `lokal` (Bericht an die Grundstruktur) steht die Liste mit Kennung, Art und Alter da, ohne Zweck oder Warum."""
        self.dauerauftrag_erteilen()
        messung = self.schritt("messung")
        text = dashboard.unternehmen()
        teil = abschnitt(text, "Beim Architekten")
        self.assertEqual([z["Kennung"] for z in tabelle(teil)], [messung])
        self.assertNotIn("Zweck", teil)
        self.assertNotIn(messung, abschnitt(text, "Bei dir"))


class S664Befunde(Basis):
    """Nachbesserung zu S-664 (Prüfung 04.12.): dieselben Regeln wie beim Bedienen, ohne zweite Deckungslogik."""

    def test_s664_befund_1_von_gruender_begonnener_schritt_bleibt_bei_dir(self):
        """Befund 1: Ein Schritt, den Gruender begonnen hat (in_arbeit, `bedient_von` gruender), wartet auf Gruender (`aussen.bediener_wirksam`), auch wenn ein Dauerauftrag
        das Abschließen deckt. Ein Schritt, den der Architekt begonnen hat, bleibt beim Architekten."""
        self.dauerauftrag_erteilen()
        gruender = self.schritt("messung", status="in_arbeit")
        architekt = self.schritt("probe", status="in_arbeit")
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET bedient_von = 'gruender' WHERE id = ?", (gruender,))
            db.execute("UPDATE aussenschritte SET bedient_von = 'unternehmensarchitekt' WHERE id = ?", (architekt,))
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM aussenschritte WHERE id = ?", (gruender,)).fetchone()
            self.assertEqual(aussen.bediener_wirksam(db, zeile), "gruender")
            self.assertEqual(aussen.architekt_darf(db, zeile), "dauerauftrag", "das Verb wäre gedeckt; der Schritt wartet trotzdem auf Gruender")
        text = self.lage()
        self.assertEqual(self.beim(text), [architekt])
        self.assertIn(gruender, self.bei_dir(text))
        self.assertNotIn(architekt, self.bei_dir(text))
        self.assertEqual([e["kennung"] for e in self.quelle()], [architekt])
        self.vollmacht_setzen(True)
        with mock.patch.object(vollmacht, "zeile_wirksam", return_value=True):  # auch unter der Vollmacht
            text = self.lage()
        self.assertEqual(self.beim(text), [architekt])
        self.assertIn(gruender, self.bei_dir(text))

    def test_s664_befund_2_planfreigabe_ohne_bedingungen_des_planpruefers_bleibt_bei_dir(self):
        """Befund 2: Unter der Vollmacht verlangt `freigabe.erteilen` an einer Planfreigabe, für die der Planprüfer gilt, `planpruefung.bedingungen_pruefen`.
        Sind sie nicht erfüllt, steht der Antrag bei Gruender. Gegenfälle: Bedingungen erfüllt, Planprüfer gilt nicht."""
        self.vollmacht_setzen(True)
        plan = self.antrag("planung", {"planung": "PL-1"})
        with mock.patch.object(vollmacht, "zeile_wirksam", return_value=True), \
                mock.patch.object(planpruefung, "gilt", return_value=True), \
                mock.patch.object(planpruefung, "bedingungen_pruefen", side_effect=kern.Verweigert("pruefung_fehlt")) as bedingungen:
            text = self.lage()
            quelle = self.quelle()
        self.assertNotIn(plan, self.beim(text))
        self.assertIn(plan, self.bei_dir(text))
        self.assertEqual(quelle, [])
        self.assertEqual(bedingungen.call_args.args[1:], ("PL-1",))
        with mock.patch.object(vollmacht, "zeile_wirksam", return_value=True), \
                mock.patch.object(planpruefung, "gilt", return_value=True), \
                mock.patch.object(planpruefung, "bedingungen_pruefen", return_value={}):
            text = self.lage()
        self.assertEqual(self.beim(text), [plan], "Bedingungen erfüllt")
        self.assertNotIn(plan, self.bei_dir(text))
        with mock.patch.object(vollmacht, "zeile_wirksam", return_value=True), \
                mock.patch.object(planpruefung, "gilt", return_value=False), \
                mock.patch.object(planpruefung, "bedingungen_pruefen", side_effect=kern.Verweigert("planpruefer_ausgeschaltet")):
            self.assertEqual(self.beim(), [plan], "ohne Planprüfer verlangt auch das Erteilen keine Bedingung")


class BetriebKetteEinmal(Basis):
    """Betrieb 06.12. (Auftrag des Architekten, Punkt 1): `dashboard.bei_dir` liest die Nachweiskette höchstens einmal, auch bei vielen offenen Außenschritten
    (vorher je Schritt über `aussen.architekt_darf` → `vollmacht.aktiv` → `widerrufen_seit`). Kein Zwischenspeicher über Aufrufe: Ein Widerruf zwischen zwei
    Aufrufen wirkt im zweiten."""

    N = 6

    def punkte(self):
        with kern.lesen() as db:
            return dashboard.bei_dir(db)

    def test_bei_dir_liest_die_kette_hoechstens_einmal(self):
        self.vollmacht_setzen(True)
        schritte = [self.schritt("messung") for _ in range(self.N)]
        with mock.patch.object(vollmacht, "zeile_wirksam", return_value=True), \
                mock.patch.object(kern, "nachweise_lesen", wraps=kern.nachweise_lesen) as lesen:
            punkte = self.punkte()
        self.assertLessEqual(lesen.call_count, 1, f"{self.N} offene Außenschritte")
        self.assertEqual({p["kennung"] for p in punkte} & set(schritte), set(), "alle stehen beim Architekten (Vollmacht aktiv), nicht bei dir")
        with mock.patch.object(vollmacht, "zeile_wirksam", return_value=True), kern.lesen() as db:
            self.assertEqual([e["kennung"] for e in dashboard.beim_architekten(db)], schritte)

    def test_widerruf_zwischen_zwei_aufrufen_wirkt_im_zweiten(self):
        self.vollmacht_setzen(True)
        schritte = [self.schritt("messung") for _ in range(self.N)]
        with mock.patch.object(vollmacht, "zeile_wirksam", return_value=True):
            self.assertEqual({p["kennung"] for p in self.punkte()} & set(schritte), set())
            with self.als(None):
                self.ok(vollmacht.widerrufen_mensch("gruender"))
            self.assertEqual({p["kennung"] for p in self.punkte()} & set(schritte), set(schritte), "nach dem Widerruf wieder bei dir")


class S664ErteilenUnterVollmacht(test_vollmacht_weg.WegTest):
    """Dieselbe Regel beim Erteilen: Ein Antrag unter Ausnahme (c) bleibt beim Gründer, auch auf dem Weg `--als architekt --vollmacht` (Negativtest der
    Weigerung `vollmacht_ausnahme:c`); ein Antrag ohne Ausnahme geht, und die Liste zeigt genau diesen."""

    def antrag(self, gegenstand):
        with kern.transaktion() as db:
            kennung = kern.neue_id(db, "A")
            db.execute("INSERT INTO freigaben (id, art, gegenstand, was, warum, risiko, rollback, nachweis, von, status, erstellt) "
                       "VALUES (?, 'aktion', ?, 'Probe', 'w', 'r', 'r', 'n', 'stabs-agent', 'offen', ?)", (kennung, json.dumps(gegenstand), kern.jetzt_iso()))
        return kennung

    def status(self, kennung):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM freigaben WHERE id = ?", (kennung,)).fetchone()["status"]

    def test_s664_c_ausnahme_c_verweigert_auch_das_erteilen(self):
        go = self.antrag({"frei": True, "wirkung": "veroeffentlichung"})
        frei = self.antrag({"frei": True})
        with kern.lesen() as db:
            self.assertEqual([e["kennung"] for e in dashboard.beim_architekten(db)], [frei])
        self.verweigert("vollmacht_ausnahme:c", "freigabe", "erteilen", go, "--mensch", "gruender")
        self.assertEqual((self.status(go), self.meldungen()), ("offen", []))
        self.gelingt("freigabe", "erteilen", frei, "--mensch", "gruender")
        self.assertEqual(self.status(frei), "erteilt")
        self.assertEqual(len(self.meldungen()), 1)


if __name__ == "__main__":
    unittest.main()
