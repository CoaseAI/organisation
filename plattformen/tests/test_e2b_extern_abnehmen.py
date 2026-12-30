"""E2b (Startvorlage 0.19.0, Entscheidung des Gründers 04.12.), Nachbesserung Befund 1: eine von außen gebaute Story als abgenommen buchen.

Befund 1 der unabhängigen Prüfung: Es gab keinen Weg, eine außerhalb gebaute Story als erledigt zu buchen; der erste Takt nach 0.19.0 hätte gebaute Stories
neu vergeben. Gebaut ist `./firma story extern-abnehmen <S-n> --ref <commit> --grund "…" --mensch gruender` (`backlog.extern_abnehmen_mensch`), dazu der
Sammelaufruf mit `--liste`. Der Übergang ist ereignisgebunden (Nachtrag des Auftraggebers): Die Zeilen in uebergaenge.json tragen `nur_ereignis` und gelten
nur mit dem Ereignis `extern_abnehmen`; ohne Ereignis oder mit einem anderen bleibt die alte Antwort.

Jeder Test ist am Stand vor der Nachbesserung rot: Dort fehlen das Verb, die Zeilen, das Ereignis in `uebergaenge.erlaubt`, die Registerzeile im Statuslint
und die Aktion der CLI. Dateiname in test_[a-j]*.py (Suite org-plattform)."""
import ast
import contextlib
import copy
import io
import json
import os
import unittest
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest
import test_stab_sitzung  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal

import backlog
import cli
import dauerauftrag
import handlung_weg
import kern
import launcher
import profile
import statuslint
import uebergaenge
import verblint

REF = "0123abcd4567"
GRUND = "außerhalb gebaut, im Commit geprüft"
EREIGNIS = "extern_abnehmen"
VON = ("bereit", "zurueck", "wartet_mensch", "in_arbeit")


def gebundene_zeilen():
    return [z for z in uebergaenge.zeilen("story", alle=True) if z.get("nur_ereignis")]


class Grundlage(FirmaTest):
    def buchen(self, story, mensch="gruender", ref=REF, grund=GRUND):
        with self.als(None):
            return backlog.extern_abnehmen_mensch(mensch, story, ref, grund)

    def status(self, kennung, wert=None):
        with kern.transaktion() as db:
            if wert is not None:
                db.execute("UPDATE eintraege SET status = ? WHERE id = ?", (wert, kennung))
            return db.execute("SELECT status FROM eintraege WHERE id = ?", (kennung,)).fetchone()["status"]

    def nachweise(self):
        return [e for e in self.kette() if e["art"] == backlog.EXTERN_NACHWEIS]

    def ergebnisse(self, kennung):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM kriterium_ergebnisse WHERE eintrag = ?", (kennung,)).fetchone()[0]


class Tabelle(FirmaTest):
    """Nachtrag: die Zeile gilt mit dem Ereignis, nicht ohne, nicht mit einem anderen Ereignis; bestehende Antworten bleiben."""

    def test_e2b_befund_zeilen_sind_ereignisgebunden(self):
        self.assertEqual({z["ereignis"] for z in gebundene_zeilen()}, {EREIGNIS, "buendel_schliessen"}, "S-1728: die zweite ereignisgebundene Abnahme")
        zeilen = [z for z in gebundene_zeilen() if z["ereignis"] == EREIGNIS]
        self.assertEqual({(z["von"], z["nach"], z["ereignis"]) for z in zeilen}, {(v, "abgenommen", EREIGNIS) for v in VON})
        for z in zeilen:
            self.assertIs(z["nur_ereignis"], True)
            self.assertIn("extern_abnehmen_mensch", z["quelle"])
        self.assertEqual([z for z in uebergaenge.zeilen("story") if z.get("nur_ereignis")], [], "zeilen() ohne alle bleibt beim alten Stand")

    def test_e2b_befund_gilt_mit_ereignis_nicht_ohne_nicht_mit_anderem(self):
        for von in VON:
            with self.subTest(von=von):
                self.assertTrue(uebergaenge.erlaubt("story", von, "abgenommen", EREIGNIS))
                uebergaenge.pruefen("story", von, "abgenommen", EREIGNIS)
                self.assertFalse(uebergaenge.erlaubt("story", von, "abgenommen"))
                for anderes in ("abnehmen", "verwerfen", "", "extern_abnehmen_x"):
                    self.assertFalse(uebergaenge.erlaubt("story", von, "abgenommen", anderes), anderes)
                with self.assertRaises(kern.Verweigert) as r:
                    uebergaenge.pruefen("story", von, "abgenommen")
                self.assertEqual(r.exception.grund, "uebergang_nicht_erlaubt")
                with self.assertRaises(kern.Verweigert):
                    uebergaenge.pruefen("story", von, "abgenommen", "abnehmen")

    def test_e2b_befund_kein_anderer_ausgangszustand(self):
        for von in ("entwurf", "gezogen", "geprueft_team", "blockiert", "onhold", "verworfen", "abgenommen", None):
            with self.subTest(von=von):
                self.assertFalse(uebergaenge.erlaubt("story", von, "abgenommen", EREIGNIS))
        self.assertTrue(uebergaenge.erlaubt("story", "geprueft_aussen", "abgenommen"), "die normale Abnahme bleibt")
        for ebene in ("ziel", "planung"):
            self.assertFalse(any(z.get("nur_ereignis") for z in uebergaenge.zeilen(ebene, alle=True)))

    def test_e2b_befund_negativ_ohne_bindung_oeffnete_die_zeile_jeden_weg(self):
        """Gegenprobe: Fehlt das Feld nur_ereignis, gilt die Zeile ohne Ereignis, wie im ersten Lauf befürchtet."""
        daten = copy.deepcopy(uebergaenge.laden())
        for z in daten["story"]["uebergaenge"]:
            z.pop("nur_ereignis", None)
        with mock.patch.object(uebergaenge, "laden", return_value=daten):
            self.assertTrue(uebergaenge.erlaubt("story", "bereit", "abgenommen"))
        self.assertFalse(uebergaenge.erlaubt("story", "bereit", "abgenommen"))

    def test_e2b_befund_nur_extern_abnehmen_nennt_das_ereignis(self):
        """Nur story.extern_abnehmen ruft erlaubt oder pruefen mit dem Ereignis; kein anderer Code nennt es."""
        rufer = set()
        for datei in sorted(PLATTFORMEN_ORDNER.glob("*.py")):
            baum = ast.parse(datei.read_text(encoding="utf-8"))
            for funktion in (k for k in ast.walk(baum) if isinstance(k, ast.FunctionDef)):
                for ruf in (k for k in ast.walk(funktion) if isinstance(k, ast.Call)):
                    if isinstance(ruf.func, ast.Attribute) and ruf.func.attr in ("erlaubt", "pruefen") and getattr(ruf.func.value, "id", "") == "uebergaenge":
                        if len(ruf.args) > 3 or any(w.arg == "ereignis" for w in ruf.keywords):
                            rufer.add(f"{datei.stem}:{funktion.name}")
        self.assertEqual(rufer, {"backlog:extern_abnehmen_mensch", "statuslint:_wege_pruefen"})


class Statuslint(FirmaTest):
    """Der Statuslint kennt den neuen Schreibweg nach Muster der anderen; ohne das Ereignis liegt er außerhalb der Tabelle."""

    def test_e2b_befund_statuslint_kennt_den_weg(self):
        register = statuslint.laden()
        (stelle,) = [s for s in register["stellen"] if s["funktion"] == "extern_abnehmen_mensch"]
        self.assertEqual(stelle["wege"], [{"ebene": "story", "von": list(VON), "nach": "abgenommen", "ereignis": EREIGNIS}])
        self.assertEqual(statuslint.statuswechsel(), [])

    def test_e2b_befund_negativ_ohne_ereignis_ausserhalb_der_tabelle(self):
        register = copy.deepcopy(statuslint.laden())
        next(s for s in register["stellen"] if s["funktion"] == "extern_abnehmen_mensch")["wege"][0].pop("ereignis")
        befunde = statuslint.statuswechsel(register=register)
        self.assertEqual({(b["art"], b["von"], b["nach"]) for b in befunde}, {("ausserhalb_tabelle", v, "abgenommen") for v in VON})

    def test_e2b_befund_negativ_ohne_registerzeile(self):
        register = copy.deepcopy(statuslint.laden())
        register["stellen"] = [s for s in register["stellen"] if s["funktion"] != "extern_abnehmen_mensch"]
        self.assertEqual([b["art"] for b in statuslint.statuswechsel(register=register)], ["nicht_im_register"])


class Buchen(Grundlage):
    def test_e2b_befund_bereit_nach_abgenommen_mit_nachweis_und_eltern(self):
        story = self.story_bereit()
        with kern.lesen() as db:
            feature = db.execute("SELECT parent FROM eintraege WHERE id = ?", (story,)).fetchone()["parent"]
            with self.assertRaises(kern.Verweigert) as r:
                backlog._kinder_abgenommen(db, feature)
            self.assertEqual(r.exception.grund, "kinder_offen")
        vorher = self.ergebnisse(story)
        daten = self.ok(self.buchen(story))
        self.assertEqual((daten["id"], daten["status"], daten["vorher"], daten["ref"]), (story, "abgenommen", "bereit", REF))
        self.assertEqual(self.status(story), "abgenommen")
        (e,) = self.nachweise()
        self.assertEqual(e["daten"], {"id": story, "ref": REF, "grund": GRUND, "vorher": "bereit"})
        self.assertEqual((e["agent"], e["art_akteur"], e["ergebnis"]), ("mensch:gruender", "mensch", "DECIDED"))
        self.assertTrue(e["ts"] and e["wie"])
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT abgenommen_von FROM eintraege WHERE id = ?", (story,)).fetchone()[0], "mensch:gruender")
            backlog._kinder_abgenommen(db, feature)  # das Feature ist jetzt abnehmbar
        self.assertEqual(self.ergebnisse(story), vorher, "keine Buchung erfüllt")
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_e2b_befund_zurueck_wartet_mensch_und_in_arbeit_ohne_claim(self):
        for von in ("zurueck", "wartet_mensch"):
            with self.subTest(von=von):
                story = self.story_bereit()
                self.status(story, von)
                self.assertEqual(self.ok(self.buchen(story))["vorher"], von)
                self.assertEqual(self.status(story), "abgenommen")
        story = self.story_berichtet()
        self.assertEqual(self.status(story), "in_arbeit")
        self.nein(self.buchen(story), "laeuft")
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET claim_ablauf = ? WHERE id = ?", ("2000-01-01T00:00:00+00:00", story))
        self.assertEqual(self.ok(self.buchen(story))["vorher"], "in_arbeit")

    def test_e2b_befund_idempotent(self):
        story = self.story_bereit()
        self.ok(self.buchen(story))
        anzahl = len(self.kette())
        daten = self.ok(self.buchen(story, ref="fedcba9"))
        self.assertEqual(daten, {"id": story, "status": "abgenommen", "unveraendert": True})
        self.assertEqual(len(self.nachweise()), 1, "kein zweiter Nachweis")
        self.assertEqual([e["art"] for e in self.kette()[anzahl:] if e["art"] == backlog.EXTERN_NACHWEIS], [])

    def test_e2b_befund_negativ_status_unbekannt_und_ebene(self):
        story = self.story_bereit()
        for status in ("verworfen", "gezogen", "geprueft_team", "geprueft_aussen", "blockiert", "onhold", "entwurf"):
            with self.subTest(status=status):
                self.status(story, status)
                self.nein(self.buchen(story), "status_falsch")
                self.assertEqual(self.status(story), status)
        self.nein(self.buchen("S-999"), "eintrag_unbekannt")
        with kern.lesen() as db:
            ziel = db.execute("SELECT id FROM eintraege WHERE ebene = 'ziel' ORDER BY id").fetchone()["id"]
        self.nein(self.buchen(ziel), "nur_stories")
        self.assertEqual(self.nachweise(), [])

    def test_e2b_befund_negativ_laufender_lauf(self):
        story = self.story_bereit()
        with kern.transaktion() as db:
            spalten = db.execute("PRAGMA table_info(sperren)").fetchall()
            werte = {"gegenstand": story, "agent": "a1-autor-1", "run": "run-x", "ablauf": "2999-01-01T00:00:00+00:00"}
            namen = [s["name"] for s in spalten]
            db.execute(f"INSERT INTO sperren ({', '.join(namen)}) VALUES ({', '.join('?' * len(namen))})",
                       [werte.get(n, 0 if "INT" in (s["type"] or "").upper() else "x") for n, s in zip(namen, spalten)])
        antwort = self.nein(self.buchen(story), "laeuft")
        self.assertEqual((antwort["daten"]["agent"], antwort["daten"]["run"]), ("a1-autor-1", "run-x"))
        self.assertEqual(self.status(story), "bereit")

    def test_e2b_befund_negativ_ref_und_grund(self):
        story = self.story_bereit()
        self.nein(self.buchen(story, ref=""), "pflichtfeld_leer:ref")
        for ref in ("abc", "XYZ1234", "--detach", "0123abcd " * 2, "a" * 41):
            with self.subTest(ref=ref):
                self.nein(self.buchen(story, ref=ref), "ref_ungueltig")
        self.nein(self.buchen(story, grund=""), "pflichtfeld_leer:grund")
        self.assertEqual(self.status(story), "bereit")

    def test_e2b_befund_takt_gestoppt_verweigert_nicht(self):
        story = self.story_bereit()
        with self.als(None):
            self.ok(launcher.stoppen())
        self.ok(self.buchen(story))
        self.assertEqual(self.status(story), "abgenommen")


class Wege(Grundlage):
    """Nur der Gründer im eigenen Terminal: nie das Sparring, ein Agent, ein Werkzeug, der Weg des Architekten (Dauerauftrag, Vollmacht) oder ohne Terminal."""

    def test_e2b_befund_negativ_sparring_agent_architekt(self):
        story = self.story_bereit()
        self.assertEqual(self.nein(self.buchen(story, mensch="sparring"), "nur_gruender_terminal")["daten"]["weg"], "nur_gruender")
        for agent in ("a1-po", "stabs-agent", "unternehmensarchitekt"):
            with self.subTest(agent=agent), self.als(agent):
                self.assertEqual(self.nein(backlog.extern_abnehmen_mensch("gruender", story, REF, GRUND), "nur_gruender_terminal")["daten"]["weg"], "agent")
        for art in ("dauerauftrag", "vollmacht", "chat"):
            with self.subTest(art=art), mock.patch.object(kern, "architekt_auftrag", return_value={"art": art, "id": "DA-1"}):
                self.assertEqual(self.nein(self.buchen(story), "nur_gruender_terminal")["daten"]["weg"], "architektenweg")
        self.assertEqual((self.status(story), self.nachweise()), ("bereit", []))

    def test_e2b_befund_kein_werkzeug_keine_positivliste_kein_dauerauftrag(self):
        import importlib
        for name in profile.PLATTFORMEN:
            for f in importlib.import_module(name).WERKZEUGE:
                self.assertNotIn("extern", f.werkzeug["name"])
        positiv = (PLATTFORMEN_ORDNER.parent / "model" / "werkzeug_positivliste.json").read_text(encoding="utf-8")
        self.assertNotIn("extern_abnehmen", positiv)
        self.assertNotIn(backlog.EXTERN_HANDLUNG, dauerauftrag.HANDLUNGEN)
        self.assertIsNone(handlung_weg.AUFRUFSTELLEN["backlog:extern_abnehmen_mensch"])
        self.assertIsNone(handlung_weg.zeile_fuer("story.extern-abnehmen"), "keine Zeile in E-16, also auch kein Vollmacht-Block")
        self.assertIn("story.extern-abnehmen", handlung_weg.CLI_NUR_GRUENDER)

    def test_e2b_befund_verblint_kennt_das_ereignis(self):
        zeile = {z["handlung"]: z for z in verblint.laden()["handlungen"]}["ereignis:extern_abnehmen"]
        self.assertEqual((zeile["verb"], zeile["verb_art"], zeile["einstieg"]), ("story.extern-abnehmen", "cli", "cli:_extern_abnehmen"))
        self.assertEqual(verblint.pruefen(), [])


class StabSitzung(test_stab_sitzung.SitzungTest):
    def test_e2b_befund_negativ_stab_sitzung(self):
        story = self.story_bereit()
        for agent in test_stab_sitzung.AGENTEN:
            with self.subTest(agent=agent):
                sid = self._sitzung(agent)
                with self.drin(agent, sid):
                    antwort = backlog.extern_abnehmen_mensch("gruender", story, REF, GRUND)
                self.nein(antwort, "nur_gruender_terminal")
                self.assertEqual(antwort["daten"]["weg"], "sitzung")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT status FROM eintraege WHERE id = ?", (story,)).fetchone()[0], "bereit")


class Cli(Grundlage):
    def rufe(self, *argumente):
        ausgabe = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(ausgabe):
            code = cli.main(list(argumente))
        return code, ausgabe.getvalue()

    def test_e2b_befund_cli_einzeln_und_hilfe(self):
        story = self.story_bereit()
        code, text = self.rufe("story", "extern-abnehmen", story, "--ref", REF, "--grund", GRUND, "--mensch", "gruender")
        self.assertEqual(code, 0, text)
        self.assertEqual(self.status(story), "abgenommen")
        code, text = self.rufe("story", "extern-abnehmen", "--ref", REF, "--grund", GRUND, "--mensch", "gruender")
        self.assertEqual((code, text.strip()), (2, "REFUSED aufruf_ungueltig"))
        code, text = self.rufe("story", "fortsetzen", "--grund", "g", "--mensch", "gruender")
        self.assertEqual((code, text.strip()), (2, "REFUSED id_noetig"))
        hilfe = io.StringIO()
        with contextlib.redirect_stdout(hilfe), self.assertRaises(SystemExit):
            cli.main(["story", "--help"])
        self.assertIn("extern-abnehmen", hilfe.getvalue())
        self.assertIn("--liste", hilfe.getvalue())

    def test_e2b_befund_liste_mit_abbruch(self):
        a, b, c, d = (self.story_bereit() for _ in range(4))
        self.ok(self.buchen(b))  # schon abgenommen: unveraendert, kein Abbruch
        self.status(c, "verworfen")  # die erste Weigerung
        datei = Path(self.home) / "liste.txt"
        datei.write_text(f"# Stories aus 0.19.0\n{a}\n\n{b}\n{c}\n{d}\n", encoding="utf-8")
        code, text = self.rufe("story", "extern-abnehmen", "--liste", str(datei), "--ref", REF, "--grund", GRUND, "--mensch", "gruender")
        self.assertEqual(code, 1, text)
        self.assertTrue(text.strip().startswith("{"), text)
        zeilen = [json.loads(z) for z in text.strip().splitlines()]
        self.assertEqual([(z["id"], z["status"]) for z in zeilen], [(a, "DECIDED"), (b, "DECIDED"), (c, "REFUSED")])
        self.assertTrue(zeilen[1]["daten"]["unveraendert"])
        self.assertTrue(zeilen[2]["grund"].startswith("status_falsch"))
        self.assertEqual((self.status(a), self.status(d)), ("abgenommen", "bereit"), "nach der Weigerung keine weitere Story")
        datei.write_text(f"{d}\n", encoding="utf-8")
        code, text = self.rufe("story", "extern-abnehmen", "--liste", str(datei), "--ref", REF, "--grund", GRUND, "--mensch", "gruender")
        self.assertEqual(code, 0, text)
        self.assertEqual(self.status(d), "abgenommen")

    def test_e2b_befund_negativ_liste_leer_oder_unlesbar_und_agent(self):
        datei = Path(self.home) / "leer.txt"
        datei.write_text("# nichts\n\n", encoding="utf-8")
        self.assertEqual(self.rufe("story", "extern-abnehmen", "--liste", str(datei), "--ref", REF, "--grund", GRUND)[1].strip(), "REFUSED liste_leer")
        self.assertEqual(self.rufe("story", "extern-abnehmen", "--liste", str(datei) + ".fehlt", "--ref", REF, "--grund", GRUND)[1].strip(),
                         "REFUSED liste_unlesbar")
        story = self.story_bereit()
        ausgabe = io.StringIO()
        with self.als("a1-po"), contextlib.redirect_stdout(ausgabe):
            code = cli.main(["story", "extern-abnehmen", story, "--ref", REF, "--grund", GRUND, "--mensch", "gruender"])
        self.assertEqual(code, 1)
        self.assertIn("REFUSED", ausgabe.getvalue())
        self.assertEqual(self.status(story), "bereit")


if __name__ == "__main__":
    unittest.main()
