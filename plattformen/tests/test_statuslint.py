"""S-650 (Z-38 A-k21): Lint über Tabellen und Code. Der echte Stand hat 0 Befunde; jeder eingebaute Statuswechsel außerhalb der Tabellen macht ihn rot.
Die Negativtests bauen den Fehler in eine Kopie des Codes ein und lassen denselben Lint darüber laufen."""
import ast
import copy
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest  # noqa: F401  (setzt sys.path)

import praedikate
import statuslint
import uebergaenge


class EchterStand(unittest.TestCase):
    def test_kein_statuswechsel_ausserhalb_der_tabellen(self):
        self.assertEqual(statuslint.statuswechsel(), [])

    def test_keine_undefinierten_praedikate(self):
        self.assertEqual(statuslint.praedikat_befunde(), [])

    def test_liest_die_direkten_updates_in_backlog_und_planung(self):
        gefunden, dynamisch, _, _ = statuslint.stellen(statuslint.WURZEL, statuslint.laden())
        direkt = {(d, f) for d, f, was, _ in gefunden if was.startswith("update ")}
        for stelle in (("plattformen/backlog.py", "ziehen"), ("plattformen/backlog.py", "bericht_abgeben"), ("plattformen/backlog.py", "_abnehmen"),
                       ("plattformen/backlog.py", "ziel_abnehmen_mensch"), ("plattformen/backlog.py", "_verwerfen"), ("plattformen/planung.py", "impuls")):
            self.assertIn(stelle, direkt)
        self.assertEqual(len(dynamisch), len(statuslint.laden()["ausnahmen"]))

    def test_jede_ausnahme_hat_einen_grund(self):
        for ausnahme in statuslint.laden()["ausnahmen"]:
            self.assertTrue(ausnahme["grund"] and ausnahme["waechter"])


class GemerkterBaum(unittest.TestCase):
    """S-1340: Der gemerkte Syntaxbaum ändert keinen Befund und wird nie für einen anderen Stand geliefert."""

    def setUp(self):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.wurzel = Path(ordner.name)
        for name, pfad in statuslint.dateien(statuslint.WURZEL).items():
            ziel = self.wurzel / name
            ziel.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(pfad, ziel)
        for name in statuslint.ORDNER:
            (self.wurzel / name).mkdir(exist_ok=True)

    def bytes_der_befunde(self):
        return json.dumps(statuslint.pruefen(self.wurzel), ensure_ascii=False).encode("utf-8")

    def test_s1340_befunde_byteweise_gleich(self):
        bus = self.wurzel / "plattformen/bus.py"
        for zeile in ("", "def eingebaut(db, k):\n    db.execute(\"UPDATE eintraege SET status = 'bereit'\")\n    praedikate.gilt('gibt_es_nicht', k)"):
            with self.subTest(fehler=bool(zeile)):
                bus.write_text(bus.read_text(encoding="utf-8") + "\n\n" + zeile + "\n", encoding="utf-8")
                with mock.patch.object(statuslint, "_lesen_text", statuslint._lesen_text.__wrapped__):
                    ohne = self.bytes_der_befunde()
                self.assertEqual(self.bytes_der_befunde(), ohne)
                self.assertEqual(self.bytes_der_befunde(), ohne)  # zweiter Durchgang: alles gemerkt
                self.assertEqual(ohne != b"[]", bool(zeile))

    def test_s1340_geaenderte_datei_nach_dem_ersten_lesen_ist_rot(self):
        """Gleicher Pfad, gleiche Länge, gleiche Änderungszeit: Nur der Inhalt entscheidet."""
        pfad = self.wurzel / "plattformen/planung.py"
        self.assertEqual(statuslint.statuswechsel(self.wurzel), [])
        stand, text = pfad.stat(), pfad.read_text(encoding="utf-8")
        alt, neu = "WHERE id = ? AND status = 'bereit'\"", "WHERE id = ? AND status = 'fertig'\""
        self.assertEqual((text.count(alt), len(alt)), (1, len(neu)))
        pfad.write_text(text.replace(alt, neu), encoding="utf-8")
        os.utime(pfad, ns=(stand.st_atime_ns, stand.st_mtime_ns))
        self.assertEqual({b["art"] for b in statuslint.statuswechsel(self.wurzel)}, {"where_passt_nicht"})
        pfad.write_text(text, encoding="utf-8")
        self.assertEqual(statuslint.statuswechsel(self.wurzel), [])

    def test_s1340_je_stand_nur_einmal_geparst(self):
        statuslint._lesen_text.cache_clear()
        staende = {pfad.read_text(encoding="utf-8") for pfad in statuslint.dateien(self.wurzel).values()}
        self.assertLess(len(staende), statuslint.GEMERKT)
        with mock.patch.object(statuslint.ast, "parse", wraps=ast.parse) as parse:
            statuslint.pruefen(self.wurzel)
            statuslint.pruefen(self.wurzel)
        gelesen = [a.args[0] for a in parse.call_args_list if a.args[0] in staende]
        self.assertEqual((len(gelesen), set(gelesen)), (len(staende), staende))


class EingebauterFehler(unittest.TestCase):
    """Negativtests: je ein Fehler in einer Kopie des Codes."""

    def setUp(self):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.wurzel = Path(ordner.name)
        for name, pfad in statuslint.dateien(statuslint.WURZEL).items():
            ziel = self.wurzel / name
            ziel.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(pfad, ziel)
        for name in statuslint.ORDNER:
            (self.wurzel / name).mkdir(exist_ok=True)

    def anhaengen(self, datei, code):
        pfad = self.wurzel / datei
        pfad.write_text(pfad.read_text(encoding="utf-8") + "\n\n" + code + "\n", encoding="utf-8")

    def ersetzen(self, datei, alt, neu):
        pfad = self.wurzel / datei
        text = pfad.read_text(encoding="utf-8")
        self.assertEqual(text.count(alt), 1, alt)
        pfad.write_text(text.replace(alt, neu), encoding="utf-8")

    def arten(self, register=None):
        return {b["art"] for b in statuslint.statuswechsel(self.wurzel, register)}

    def test_die_unveraenderte_kopie_ist_gruen(self):
        self.assertEqual(statuslint.pruefen(self.wurzel), [])

    def test_direktes_update_ohne_pruefen_in_backlog_und_planung(self):
        for datei, tabelle in (("plattformen/backlog.py", "eintraege"), ("plattformen/planung.py", "eintraege"), ("plattformen/planung.py", "planungen")):
            with self.subTest(datei=datei, tabelle=tabelle):
                self.setUp()
                self.anhaengen(datei, f"def eingebaut(db, k):\n    db.execute(\"UPDATE {tabelle} SET status = 'bereit' WHERE id = ?\", (k,))")
                befunde = statuslint.statuswechsel(self.wurzel)
                self.assertEqual([(b["art"], b["ort"].split(" ")[0]) for b in befunde], [("nicht_im_register", f"{datei}::eingebaut")])

    def test_s1758_negativ_statuswechsel_ueber_prozent_formatierung(self):
        """Am Stand vor S-1758 sah der Lint `%s` an Stelle von Tabelle oder Spalte nicht."""
        faelle = {
            "tabelle": ("db.execute(\"UPDATE %s SET status = 'bereit'\" % k)", "sql_dynamisch"),
            "spalte": ("db.execute(\"UPDATE eintraege SET %s = ?\" % k, (k,))", "sql_dynamisch"),
            "benannt": ("db.execute(\"UPDATE %(t)s SET status = ?\" % k, (k,))", "sql_dynamisch"),
            "vorlage": ("vorlage = \"UPDATE %s SET status = 'bereit'\"\n    db.execute(vorlage % k)", "sql_dynamisch"),
            "anlage": ("db.execute(\"INSERT INTO %s (id, status) VALUES (?, 'bereit')\" % k, (k,))", "sql_dynamisch"),
            "wert": ("db.execute(\"UPDATE eintraege SET status = '%s'\" % k)", "ziel_unlesbar"),
        }
        for name, (zeile, art) in faelle.items():
            with self.subTest(fall=name):
                self.setUp()
                self.anhaengen("plattformen/bus.py", f"def eingebaut(db, k):\n    {zeile}")
                self.assertEqual(self.arten(), {art})

    def test_s1758_negativ_statuswechsel_ueber_getattr(self):
        """Am Stand vor S-1758 war ein Helfer hinter `getattr` weder Aufruf noch Verweis."""
        faelle = {
            "fester_name": "import backlog\n    getattr(backlog, 'ziel_status_setzen')(db, k, 'bereit')",
            "alias": "import backlog as b\n    weg = getattr(b, 'ziel_status_setzen', None)",
            "berechneter_name": "import backlog\n    getattr(backlog, k)(db, k, 'bereit')",
            "f_string": "import backlog\n    getattr(backlog, f'{k}_setzen')(db, k, 'bereit')",
            "ohne_variable": "getattr(__import__('backlog'), 'ziel_status_setzen')(db, k, 'bereit')",
        }
        for name, zeile in faelle.items():
            with self.subTest(fall=name):
                self.setUp()
                self.anhaengen("plattformen/bus.py", f"def eingebaut(db, k):\n    {zeile}")
                self.assertEqual(self.arten(), {"helfer_verweis"})

    def test_s1758_getattr_ohne_helfer_bleibt_gruen(self):
        self.anhaengen("plattformen/bus.py", "def eingebaut(db, k):\n    import kern\n    return getattr(kern, k), getattr(k, 'status', None), getattr(k, k)")
        self.assertEqual(self.arten(), set())

    def test_schreibweisen_die_nicht_durchrutschen(self):
        faelle = {
            "klein_und_alias": "db.execute(\"update or replace eintraege as e set geaendert = ?, status='bereit'\", (k,))",
            "tabelle_in_anfuehrung": "db.execute('UPDATE \"eintraege\" SET status = ? WHERE id = ?', (k, k))",
            "verkettet": "db.execute('UPDATE eintraege '\n               \"SET status = 'abgenommen'\")",
            "fall": "db.execute(\"UPDATE eintraege SET status = CASE WHEN id = ? THEN 'bereit' ELSE status END\", (k,))",
            "spaltenliste": "db.execute(\"UPDATE eintraege SET (status, runde) = ('bereit', 1)\")",
            "spalte_zur_laufzeit": "db.execute(f'UPDATE eintraege SET {k} = ?', (k,))",
            "rest_zur_laufzeit": "db.execute(f'UPDATE eintraege SET geaendert = ?{k}', (k,))",
            "tabelle_zur_laufzeit": "db.execute(f'UPDATE {k} SET status = ?', (k,))",
            "addiert": "db.execute('UPDATE ' + k)",
            "anlage": "db.execute(\"INSERT OR REPLACE INTO planungen (id, status) VALUES (?, 'freigegeben')\", (k,))",
            "anlage_ohne_spalten": "db.execute('INSERT INTO eintraege VALUES (?)', (k,))",
        }
        for name, zeile in faelle.items():
            with self.subTest(fall=name):
                self.setUp()
                self.anhaengen("plattformen/bus.py", f"def eingebaut(db, k):\n    {zeile}")
                befunde = statuslint.statuswechsel(self.wurzel)
                self.assertTrue(befunde, name)
                self.assertTrue(all("plattformen/bus.py::eingebaut" in b["ort"] for b in befunde), befunde)

    def test_andere_spalte_und_where_auf_status_sind_kein_statuswechsel(self):
        self.anhaengen("plattformen/bus.py", "def eingebaut(db, k):\n    db.execute(\"UPDATE eintraege SET geaendert = ? WHERE status = 'bereit'\", (k,))")
        self.assertEqual(self.arten(), set())

    def test_das_wort_update_ist_kein_sql(self):
        self.anhaengen("plattformen/bus.py", "def eingebaut(db, k):\n    return ('update', 'UPDATE', 'sicherung.update', 'erzeugen update', 'nach dem update ', 'insert into')")
        self.assertEqual(self.arten(), set())

    def test_aufruf_eines_helfers(self):
        faelle = (("plattformen/backlog.py", "_status(db, k, 'abgenommen')"), ("plattformen/planung.py", "_status(db, k, 'freigegeben')"),
                  ("plattformen/takt.py", "import backlog as b\n    b.ziel_status_setzen(db, k, 'abgenommen')"),
                  ("plattformen/takt.py", "integration.zurueckgeben(db, k, 'x', codes=[])"))
        for datei, aufruf in faelle:
            with self.subTest(aufruf=aufruf):
                self.setUp()
                self.anhaengen(datei, f"def eingebaut(db, k):\n    {aufruf}")
                self.assertEqual(self.arten(), {"nicht_im_register"})

    def test_helfer_unter_anderem_namen(self):
        for zeile in ("setzen = _status\n    setzen(db, k, 'abgenommen')", "from planung import _status as s\n    s(db, k, 'verworfen')"):
            with self.subTest(zeile=zeile):
                self.setUp()
                self.anhaengen("plattformen/backlog.py", f"def eingebaut(db, k):\n    {zeile}")
                self.assertIn("helfer_verweis", self.arten())

    def test_zweiter_aufruf_in_einer_registrierten_funktion(self):
        self.ersetzen("plattformen/backlog.py", '        _status(db, eintrag_id, "bereit")\n', '        _status(db, eintrag_id, "bereit")\n        _status(db, eintrag_id, "bereit")\n')
        self.assertEqual(self.arten(), {"anzahl_passt_nicht"})

    def test_direktes_update_ziel_geaendert(self):
        """Das Beispiel aus AS-304: planung.impuls setzt Ziele direkt per UPDATE von bereit auf entwurf."""
        self.ersetzen("plattformen/planung.py", "UPDATE eintraege SET status = 'entwurf',", "UPDATE eintraege SET status = 'abgenommen',")
        self.assertEqual(self.arten(), {"nicht_im_register", "register_ohne_stelle"})

    def test_direktes_update_ausgang_im_where_geaendert(self):
        self.ersetzen("plattformen/planung.py", "WHERE id = ? AND status = 'bereit'\"", "WHERE id = ? AND status = 'abgenommen'\"")
        self.assertEqual(self.arten(), {"where_passt_nicht"})

    def test_waechter_entfernt(self):
        self.ersetzen("plattformen/zaehlung.py", 'if rot and jetzt["status"] in ("in_arbeit", "geprueft_team", "geprueft_aussen") and jetzt["bericht_fertig"]:', "if rot:")
        self.assertEqual(self.arten(), {"waechter_fehlt"})

    def test_zielvariable_geaendert(self):
        self.ersetzen("plattformen/planung.py", '            status = "vorlage"\n', '            status = "freigegeben"\n')
        self.assertEqual(self.arten(), {"waechter_fehlt"})

    def test_parameter_nicht_mehr_an_status_gebunden(self):
        self.ersetzen("plattformen/backlog.py", "(status, kern.jetzt_iso(), kennung))", '("abgenommen", kern.jetzt_iso(), kennung))')
        self.assertIn("nicht_im_register", self.arten())

    def test_weg_ausserhalb_der_tabelle_im_register(self):
        register = copy.deepcopy(statuslint.laden())
        stelle = next(s for s in register["stellen"] if s["funktion"] == "bereit_setzen")
        stelle["wege"][0]["von"] = ["abgenommen"]
        befunde = statuslint.statuswechsel(self.wurzel, register)
        self.assertEqual([(b["art"], b["von"], b["nach"]) for b in befunde], [("ausserhalb_tabelle", "abgenommen", "bereit")])

    def test_zeile_fehlt_in_der_tabelle(self):
        """Der Code wechselt den Status, die Tabelle kennt den Wechsel nicht: das direkte UPDATE (AS-304) und der Befund aus S-650."""
        for ebene, von, nach in (("ziel", "bereit", "entwurf"), ("planung", "einheiten", "verworfen"), ("story", "geprueft_aussen", "abgenommen")):
            with self.subTest(ebene=ebene, von=von, nach=nach):
                daten = copy.deepcopy(uebergaenge.laden())
                daten[ebene]["uebergaenge"] = [z for z in daten[ebene]["uebergaenge"] if (z["von"], z["nach"]) != (von, nach)]
                with mock.patch.object(uebergaenge, "laden", return_value=daten):
                    befunde = statuslint.statuswechsel(self.wurzel)
                self.assertEqual({(b["art"], b["ebene"], b["von"], b["nach"]) for b in befunde}, {("ausserhalb_tabelle", ebene, von, nach)})

    def test_onhold_wird_geschrieben(self):
        register = copy.deepcopy(statuslint.laden())
        next(s for s in register["stellen"] if s["funktion"] == "bereit_setzen")["wege"][0]["nach"] = "onhold"
        self.assertIn("nie_geschrieben_wird_geschrieben", self.arten(register))

    def test_blockiert_nur_aus_blockieren(self):
        """S-468-N2: Die Ausnahme für blockiert gilt nur für backlog.blockieren; jede weitere Schreibstelle macht den Lint rot."""
        register = copy.deepcopy(statuslint.laden())
        self.assertEqual(register["nie_geschrieben_ausser"]["blockiert"], ["plattformen/backlog.py::blockieren"])
        next(s for s in register["stellen"] if s["funktion"] == "bereit_setzen")["wege"][0]["nach"] = "blockiert"
        befunde = statuslint.statuswechsel(self.wurzel, register)
        self.assertIn(("nie_geschrieben_wird_geschrieben", "blockiert"), {(b["art"], b.get("zustand")) for b in befunde})

    def test_blockiert_ausserhalb_von_blockieren_wird_geschrieben(self):
        """S-467 ist der einzige Schreibweg nach blockiert (nie_geschrieben_ausser); jede weitere Stelle macht den Lint rot."""
        register = copy.deepcopy(statuslint.laden())
        next(s for s in register["stellen"] if s["funktion"] == "bereit_setzen")["wege"][0]["nach"] = "blockiert"
        self.assertIn("nie_geschrieben_wird_geschrieben", self.arten(register))

    def test_blockiert_von_weiterer_stelle_geschrieben(self):
        """S-467 (backlog.blockieren) ist die einzige erlaubte Stelle nach blockiert; jede weitere macht den Lint rot."""
        register = copy.deepcopy(statuslint.laden())
        self.assertEqual(register["nie_geschrieben_ausser"]["blockiert"], ["plattformen/backlog.py::blockieren"])
        next(s for s in register["stellen"] if s["funktion"] == "bereit_setzen")["wege"][0]["nach"] = "blockiert"
        self.assertIn("nie_geschrieben_wird_geschrieben", self.arten(register))

    def test_ebene_ohne_weg_und_ohne_grund(self):
        register = copy.deepcopy(statuslint.laden())
        del next(s for s in register["stellen"] if s["funktion"] == "ziehen")["nicht"]
        self.assertEqual(self.arten(register), {"ebene_ungeklaert"})

    def test_ausnahme_ohne_grund_und_ohne_eintrag(self):
        register = copy.deepcopy(statuslint.laden())
        register["ausnahmen"][0]["grund"] = ""
        self.assertEqual(self.arten(register), {"ausnahme_ohne_grund"})
        register["ausnahmen"] = register["ausnahmen"][1:]
        self.assertEqual(self.arten(register), {"sql_dynamisch"})

    def test_undefiniertes_praedikat_im_code(self):
        self.anhaengen("plattformen/bus.py", "def eingebaut(f):\n    return praedikate.gilt('gibt_es_nicht', f)")
        befunde = statuslint.praedikat_befunde(self.wurzel)
        self.assertEqual([(b["art"], b["praedikat"]) for b in befunde], [("praedikat_undefiniert", "gibt_es_nicht")])

    def test_undefiniertes_praedikat_in_der_tabelle(self):
        daten = copy.deepcopy(uebergaenge.laden())
        daten["story"]["uebergaenge"][2]["wenn"] = ["gibt_es_nicht"]
        with mock.patch.object(uebergaenge, "laden", return_value=daten):
            befunde = statuslint.praedikat_befunde()
        self.assertEqual({b["praedikat"] for b in befunde}, {"gibt_es_nicht"})
        self.assertTrue(praedikate.laden()["praedikate"])


if __name__ == "__main__":
    unittest.main()
