"""VZ-1a (S-382): Tabelle E-16 „Handlung mal Weg“, Sperre des Architektenwegs, Weg in der Kette. Testkatalog: plattformen/TESTKATALOG.md (T-02, T-03, T-08)."""
import json

from hilfe import FirmaTest

import freigabe
import handlung_weg
import kern
import partner_nachweis
import partner_schalter

TEXTE = dict(was="Was", warum="Warum", risiko="R1", rollback="Zurück", nachweis="Beleg")


def architekt(art="chat"):
    return {"agent": "unternehmensarchitekt", "art_akteur": "agent", "fuer": "mensch:gruender", "herkunft": "chat" if art == "chat" else "dauerauftrag:DA-1",
            "beleg": "umgebung", "prozess": "cli", "lauf": "", "sitzung": "", "mensch": "", "auftrag": {"art": art}, "architekt_weg": "x"}


def handlungen(zeile):
    """Je Zeile die Handlungen, mit denen die Tabelle sie anspricht: (handlung, art)."""
    n = [(h, "") for h in zeile["cli"] + zeile["intern"]]
    n += [(h, a) for a in zeile["arten"] for h in zeile.get("nur", handlung_weg.FREIGABE_HANDLUNGEN)]
    return [(h, a) for h, a in n if handlung_weg.zeile_fuer(h, a) is zeile or not a]  # OPL-205: E16-01a nimmt E16-01 das Ablehnen der Art planung


class Tabelle(FirmaTest):
    def test_t02_sollwert_je_zeile(self):
        """T-02: Spalte Stab-Sitzung je Zeile; seit S-640 ja für alle, auch einspielen/update und E16-14 (Außenschritte, seit S-641 auch Architektenweg); kosten steht in der Zeile von budget."""
        for z in handlung_weg.E16:
            self.assertIs(z["stab_sitzung"], z["id"] not in ("E16-15b", "E16-21"), z["id"])  # S-696: `vollmacht setzen`, S-1745: Bündel nur ohne Stab-Sitzung
        self.assertEqual(handlung_weg.ZEILEN["E16-04"]["arten"], ("budget", "kosten"))
        self.assertEqual(handlung_weg.ZEILEN["E16-09"]["cli"], ("einspielen", "update"))
        self.assertEqual((handlung_weg.ZEILEN["E16-14"]["bindung"], handlung_weg.ZEILEN["E16-14"]["cli"]),
                         (handlung_weg.ARCHITEKTENWEG, ("aussen.beginnen", "aussen.abschliessen", "aussen.ablehnen", "aussen.widerrufen", "aussen.ablegen")))
        self.assertEqual(handlung_weg.STAB_SITZUNG_JA, frozenset(z["id"] for z in handlung_weg.E16) - {"E16-15b", "E16-21"})
        ids = [z["id"] for z in handlung_weg.E16]
        self.assertEqual(len(ids), len(set(ids)))

    def test_jede_art_hat_eine_zeile(self):
        for art in freigabe.ARTEN:
            self.assertIsNotNone(handlung_weg.zeile_fuer("freigabe.erteilen", art), art)

    def test_t02_rollentest_je_zeile_und_weg(self):
        """Je Zeile und Weg: Terminal und Stab-Sitzung gehen durch; Architekt (Chat, Dauerauftrag) wird bei „nur Terminal“ verweigert, sonst nicht."""
        for z in handlung_weg.E16:
            for handlung, art in handlungen(z):
                with self.subTest(zeile=z["id"], handlung=handlung, art=art):
                    with self.als(None):
                        handlung_weg.architektenweg_pruefen(handlung, art)
                    with kern.im_kontext(kern.plattform_kontext("cli", herkunft="sitzung:S-1")):
                        handlung_weg.architektenweg_pruefen(handlung, art)
                    for weg in ("chat", "dauerauftrag"):
                        with kern.im_kontext(architekt(weg)):
                            if z["bindung"] == handlung_weg.NUR_TERMINAL:
                                with self.assertRaises(kern.Verweigert) as r:
                                    handlung_weg.architektenweg_pruefen(handlung, art)
                                self.assertEqual((r.exception.grund, r.exception.daten["zeile"]), ("nur_gruender_terminal", z["id"]))
                            elif z["id"] in handlung_weg.CHAT_NUR and weg != "chat":  # OPL-205: E16-01a nur mit Chat-Klausel
                                with self.assertRaises(kern.Verweigert) as r:
                                    handlung_weg.architektenweg_pruefen(handlung, art)
                                self.assertEqual((r.exception.grund, r.exception.daten["zeile"]), ("nur_gruender_terminal", z["id"]))
                            else:
                                handlung_weg.architektenweg_pruefen(handlung, art)

    def test_t02_cli_nur_terminal_enthaelt_die_zeilen(self):
        for h in ("plan", "wochenbudget.setzen", "ziel.anlegen", "ziel.abnehmen", "planung.starten", "team.einstellen", "nachweis.korrektur",
                  "planung.go-vorab", "dauerauftrag.erteilen", "dauerauftrag.widerrufen", "einspielen", "update"):
            self.assertIn(h, handlung_weg.CLI_NUR_TERMINAL, h)
        for h in handlung_weg.ZEILEN["E16-14"]["cli"]:  # S-641: Die Außenschritte sind nicht mehr nur Terminal
            self.assertNotIn(h, handlung_weg.CLI_NUR_TERMINAL, h)


class WegInDerKette(FirmaTest):
    def test_t03_zuordnung_herkunft_weg(self):
        self.assertEqual(kern.weg_aus_kontext(architekt("chat")), "chat")
        self.assertEqual(kern.weg_aus_kontext(architekt("dauerauftrag")), "dauerauftrag")
        self.assertEqual(kern.weg_aus_kontext(kern.plattform_kontext("cli", herkunft="sitzung:S-1")), "stab_sitzung")
        self.assertEqual(kern.weg_aus_kontext(kern.plattform_kontext("cli", herkunft="terminal")), "terminal")
        self.assertEqual(kern.weg_aus_kontext(kern.plattform_kontext("cli", herkunft="lauf:L-1")), "lauf")
        self.assertEqual(kern.weg_aus_kontext(kern.plattform_kontext("takt", herkunft="takt")), "plattform")
        self.assertEqual(kern.weg_aus_kontext(None), "plattform")

    def test_t03_jede_handlung_traegt_weg_auch_ohne_freigabe(self):
        for kontext, erwartet in ((architekt("chat"), "chat"), (architekt("dauerauftrag"), "dauerauftrag"),
                                  (kern.plattform_kontext("cli", herkunft="sitzung:S-1"), "stab_sitzung")):
            with kern.im_kontext(kontext):
                kern.nachweis("test.ohne_freigabe", {"x": 1})
            self.assertEqual(self.letzter("test.ohne_freigabe")["wie"]["weg"], erwartet)


class PartnerHandlungen(FirmaTest):
    """S-1630: Die Handlungen zum Partner-Austausch stehen mit eigenem Kettentyp in der Kette. Zugleich beobachtet die Suite org-plattform hier ihre
    Aufrufstellen von `kern.nachweis` (abdeckung_zuordnung.json: "Rest"); die Weigerungen prüft test_partner_schalter.py."""

    def test_s1630_schalten_vertrag_und_nachricht_in_der_kette(self):
        with self.als(None):
            self.ok(partner_schalter.einschalten_mensch("gruender", "P-901", "Probe"))
            self.ok(partner_schalter.ausschalten_mensch("gruender", "P-901", "Probe"))
            self.ok(partner_nachweis.vertrag_mensch("gruender", "P-901", ["a" * 64], "2026-01-02"))
            self.ok(partner_nachweis.nachricht("P-901", "gesendet", "a" * 64, "2026-01-02T10:00:00+00:00", "2026-01-02T10:00:05+00:00"))
        for art in ("partner.einschalten", "partner.ausschalten", "partner.vertrag", "partner.nachricht"):
            self.assertEqual(self.letzter(art)["daten"]["kennung"], "P-901", art)


class BindungVorZustand(FirmaTest):
    def _entschieden(self, art, status="erteilt"):
        with kern.transaktion() as db:
            db.execute("INSERT INTO freigaben (id, art, gegenstand, was, warum, risiko, rollback, nachweis, von, status, mensch, grund, vorher, erstellt, entschieden) "
                       "VALUES ('F-T8', ?, ?, 'w', 'w', 'r', 'r', 'n', 'stabs-agent', ?, 'gruender', '', '{}', ?, ?)",
                       (art, json.dumps({}), status, kern.jetzt_iso(), kern.jetzt_iso()))

    def test_t08_bindung_vor_bereits_entschieden(self):
        """T-08 (kd): Eine schon entschiedene Freigabe der Art ziel auf dem Architektenweg ergibt nur_gruender_terminal, nicht bereits_entschieden."""
        self._entschieden("ziel")
        for weg in ("chat", "dauerauftrag"):
            with self.subTest(weg=weg), kern.im_kontext(architekt(weg)):
                self.nein(freigabe.erteilen("F-T8", "gruender"), "nur_gruender_terminal")
                self.nein(freigabe.ablehnen("F-T8", "gruender", "nein"), "nur_gruender_terminal")

    def test_t08_kosten_wie_budget(self):
        self._entschieden("kosten")
        with kern.im_kontext(architekt("chat")):
            self.nein(freigabe.erteilen("F-T8", "gruender"), "nur_gruender_terminal")

    def test_t08_art_aktion_bleibt_auf_dem_architektenweg(self):
        self._entschieden("aktion")
        with kern.im_kontext(architekt("chat")):
            self.nein(freigabe.erteilen("F-T8", "gruender"), "bereits_entschieden")


class U17gTabelle(FirmaTest):
    """U17g (Richtung des Gründers 13.12.: „bitte die Rechtetabelle anpassen“; OPL-145): E16-16 neu, E16-07 erweitert. Am alten Stand fehlen Zeile, Namen
    und Zuordnung (KeyError, AttributeError oder None)."""

    def test_s1_zeile_e16_16(self):
        z = handlung_weg.ZEILEN["E16-16"]
        self.assertEqual((z["bindung"], z["stab_sitzung"], z["vollmacht"], z["cli"], z["arten"], z["intern"]),
                         (handlung_weg.ARCHITEKTENWEG, True, True, ("story.fortsetzen",), (), ()))
        self.assertIs(handlung_weg.zeile_fuer("story.fortsetzen"), z)
        self.assertIn("E16-16", handlung_weg.STAB_SITZUNG_JA)

    def test_s1_aufrufstelle_fortsetzen_mensch(self):
        self.assertEqual(handlung_weg.AUFRUFSTELLEN["backlog:fortsetzen_mensch"], "E16-16")
        self.assertEqual([s for s, zeile in handlung_weg.AUFRUFSTELLEN.items() if zeile == "E16-16"], ["backlog:fortsetzen_mensch"])

    def test_s1_negativ_architektenweg_bleibt_wie_vorher(self):
        """F1 (Muster S-641): Die Bindung `architektenweg` sperrt den Weg des Architekten nicht neu; `story.fortsetzen` steht nicht unter den Befehlen,
        die `dauerauftrag.als_architekt` vor jeder Grundlage verweigert. Die Vollmacht wirkt auf der Zeile nicht."""
        import vollmacht
        self.assertEqual(handlung_weg.ZEILEN["E16-16"]["bindung"], handlung_weg.ARCHITEKTENWEG)
        self.assertNotIn("story.fortsetzen", handlung_weg.CLI_NUR_TERMINAL)
        self.assertNotIn("E16-16", vollmacht.WIRKSAM)
        self.assertFalse(vollmacht.zeile_wirksam("story.fortsetzen"))
        for weg in ("chat", "dauerauftrag"):
            with self.subTest(weg=weg), kern.im_kontext(architekt(weg)):
                handlung_weg.architektenweg_pruefen("story.fortsetzen")

    def test_s2_e16_07_fuehrt_story_und_feature(self):
        self.assertEqual(handlung_weg.VERWERFEN_STAB_SITZUNG, {"story": "verwerfen.story", "feature": "verwerfen.feature"})
        z = handlung_weg.ZEILEN["E16-07"]
        self.assertEqual(z["intern"], ("verwerfen.ziel_freigegeben", "verwerfen.story", "verwerfen.feature"))
        self.assertEqual((z["bindung"], z["stab_sitzung"], z["vollmacht"]), (handlung_weg.NUR_TERMINAL, True, True))
        for name in handlung_weg.VERWERFEN_STAB_SITZUNG.values():
            self.assertIs(handlung_weg.zeile_fuer(name), z)

    def test_s2_negativ_neue_namen_laufen_nicht_ueber_architektenweg_pruefen(self):
        """F4: Kein Modul der Plattform ruft `architektenweg_pruefen` (oder die Vollmacht) mit den neuen Namen; die Vollmacht nennt für `verwerfen` weiter nur
        das freigegebene Ziel."""
        import ast
        from hilfe import PLATTFORMEN_ORDNER
        from pathlib import Path
        import vollmacht
        self.assertEqual(vollmacht.CLI_NAMEN, {"verwerfen": "verwerfen.ziel_freigegeben"})
        funde = []
        for datei in sorted(Path(PLATTFORMEN_ORDNER).glob("*.py")):
            for knoten in ast.walk(ast.parse(datei.read_text(encoding="utf-8"))):
                if isinstance(knoten, ast.Constant) and knoten.value in ("verwerfen.story", "verwerfen.feature"):
                    funde.append(datei.stem)
                if (isinstance(knoten, ast.Attribute) and knoten.attr == "VERWERFEN_STAB_SITZUNG"):
                    funde.append(f"{datei.stem}:VERWERFEN_STAB_SITZUNG")
        self.assertEqual(sorted(set(funde)), ["backlog:VERWERFEN_STAB_SITZUNG", "handlung_weg"])
