"""RS-61a (OPL-75, Neuschnitt T-101): offene Nachrichten an den Architekten in `./firma architekt lage` (`architekt_lage.daten`, `text`, `--json`).

k1: Block `eingang_architekt` mit den offenen Nachrichten an `unternehmensarchitekt` (nur mit Journal), je Nachricht id, von, code, vorgang, alter_min, die
älteste zuerst, höchstens 20, dazu die Gesamtzahl; `signale` mit `eingang_architekt_offen` und `eingang_architekt_neueste`; Abschnitt 7 im Text.
k2: Negativtests: anderer Empfänger, erledigte Nachricht und Nachricht ohne Journal erscheinen nicht; kein Feld der JSON-Ausgabe trägt den Inhalt;
`dashboard.beim_architekten` bleibt für dieselbe Fixture unverändert.
k3 (Regression, ohne neuen Test): test_c_k14_eskalation.Frist.test_t45_nachricht_an_den_architekten_wird_verweigert und
test_eskalation_ende.Ziele.test_s460_nz11_architekt_nie_eskalationsziel."""
import contextlib
import io
import json
from datetime import timedelta
from unittest import mock

from hilfe import FirmaTest

import architekt_lage
import bus
import cli
import dashboard
import kern

ARCHITEKT = "unternehmensarchitekt"
GEHEIM = "GEHEIMER-INHALT-RS61A"


class EingangArchitekt(FirmaTest):
    def senden(self, an=ARCHITEKT, von="a1-po", code="info.share", vorgang="S-9", vor_min=0, inhalt=None):
        """Eine Nachricht über den Bus (mit Journal), angelegt `vor_min` Minuten vor jetzt."""
        erstellt = (kern.jetzt() - timedelta(minutes=vor_min)).isoformat(timespec="seconds")
        with mock.patch.object(kern, "jetzt_iso", return_value=erstellt), kern.transaktion() as db:
            return bus._einfuegen(db, von, an, code, "auto", vorgang, "", inhalt)

    def ohne_journal(self, kennung="N-900"):
        """Wie test_eingang_journal: eine Nachricht an `bus` vorbei, ohne Journaleintrag."""
        with kern.transaktion() as db:
            db.execute("INSERT INTO nachrichten (id, von, an, code, decke, vorgang, frist, fingerprint, status, erstellt) "
                       "VALUES (?, 'a1-po', ?, 'info.share', 'auto', 'S-9', '', ?, 'offen', ?)",
                       (kennung, ARCHITEKT, bus._fingerprint("a1-po", ARCHITEKT, "info.share", "S-9"), kern.jetzt_iso()))
        return kennung

    def daten(self):
        with self.als(None):
            return architekt_lage.daten()

    def lage(self, *mehr):
        aus = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(aus):
            code = cli.main(["architekt", "lage", *mehr])
        self.assertEqual(code, 0, aus.getvalue())
        return aus.getvalue()

    # --- k1 ------------------------------------------------------------------------------------------------------------------------------------------

    def test_rs61a_k1_block_mit_offenen_nachrichten_aelteste_zuerst(self):
        mitte = self.senden(von="a1-po", vor_min=120, vorgang="S-9")
        alt = self.senden(von=kern.STAB_AGENT, vor_min=300, vorgang="S-8")
        neu = self.senden(von="a1-po", code="info.request.clarification", vor_min=5, vorgang="S-7")
        block = self.daten()["eingang_architekt"]
        self.assertEqual(set(block), {"anzahl", "nachrichten"})
        self.assertEqual(block["anzahl"], 3)
        self.assertEqual([n["id"] for n in block["nachrichten"]], [alt, mitte, neu], "die älteste zuerst")
        for n in block["nachrichten"]:
            self.assertEqual(set(n), {"id", "von", "code", "vorgang", "alter_min"})
        erste = block["nachrichten"][0]
        self.assertEqual((erste["von"], erste["code"], erste["vorgang"]), (kern.STAB_AGENT, "info.share", "S-8"))
        self.assertIn(erste["alter_min"], (300, 301))
        self.assertEqual((block["nachrichten"][2]["code"], block["nachrichten"][2]["vorgang"]), ("info.request.clarification", "S-7"))

    def test_rs61a_k1_hoechstens_zwanzig_dazu_die_gesamtzahl(self):
        kennungen = [self.senden(vor_min=100 - n, vorgang=f"S-{n + 1}") for n in range(23)]
        block = self.daten()["eingang_architekt"]
        self.assertEqual(block["anzahl"], 23)
        self.assertEqual([n["id"] for n in block["nachrichten"]], kennungen[:20], "höchstens 20, die ältesten")

    def test_rs61a_k1_signale_zahl_und_juengste_fuenf(self):
        kennungen = [self.senden(vor_min=60 - n, vorgang=f"S-{n + 1}") for n in range(7)]
        signale = json.loads(self.lage("--json"))["signale"]
        self.assertEqual(signale["eingang_architekt_offen"], 7)
        self.assertEqual(signale["eingang_architekt_neueste"], kennungen[::-1][:5], "die jüngsten fünf, die jüngste zuerst")
        for wert in signale["eingang_architekt_neueste"]:
            self.assertRegex(wert, r"^N-[0-9]+$", "nur Kennungen, kein Freitext")

    def test_rs61a_k1_signale_ohne_nachrichten(self):
        signale = self.daten()["signale"]
        self.assertEqual((signale["eingang_architekt_offen"], signale["eingang_architekt_neueste"]), (0, []))

    def test_rs61a_k1_text_abschnitt_7(self):
        leer = self.lage()
        self.assertIn("\n7. Eingang des Architekten (0)\n  nichts\n", leer)
        kennung = self.senden(vor_min=90, vorgang="S-9")
        text = self.lage()
        self.assertLess(text.index("6. Lage und Budget"), text.index("7. Eingang des Architekten (1)"), "nach Abschnitt 6")
        teil = text.split("7. Eingang des Architekten (1)", 1)[1]
        self.assertRegex(teil, rf"\n  {kennung} \[info\.share\] von a1-po, Vorgang S-9, seit 1 h 3[01] min\n")

    def test_rs61a_k1_text_nennt_weitere_ueber_zwanzig(self):
        for n in range(22):
            self.senden(vor_min=50 - n, vorgang=f"S-{n + 1}")
        text = self.lage()
        self.assertIn("7. Eingang des Architekten (22)", text)
        self.assertIn("  und 2 weitere\n", text)

    # --- k2 ------------------------------------------------------------------------------------------------------------------------------------------

    def test_rs61a_k2_anderer_empfaenger_und_erledigte_erscheinen_nicht(self):
        offen = self.senden(vor_min=30)
        fremd = self.senden(an="a1-po", von="a1-autor-1", vor_min=40)
        erledigt = self.senden(vor_min=50, vorgang="S-8")
        with self.als(ARCHITEKT):
            self.ok(bus.erledigen(erledigt, "info.share"))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT status FROM nachrichten WHERE id = ?", (erledigt,)).fetchone()[0], "erledigt")
        d = self.daten()
        self.assertEqual(([n["id"] for n in d["eingang_architekt"]["nachrichten"]], d["eingang_architekt"]["anzahl"]), ([offen], 1))
        self.assertEqual((d["signale"]["eingang_architekt_offen"], d["signale"]["eingang_architekt_neueste"]), (1, [offen]))
        for kennung in (fremd, erledigt):
            self.assertNotIn(kennung, self.lage().split("7. Eingang des Architekten", 1)[1])

    def test_rs61a_k2_ohne_journal_erscheint_nicht(self):
        offen = self.senden(vor_min=10)
        schlecht = self.ohne_journal()
        d = self.daten()
        self.assertEqual(([n["id"] for n in d["eingang_architekt"]["nachrichten"]], d["signale"]["eingang_architekt_offen"]), ([offen], 1))
        self.assertNotIn(schlecht, d["signale"]["eingang_architekt_neueste"])

    def test_rs61a_k2_kein_feld_traegt_den_inhalt(self):
        kennung = self.senden(vor_min=10, inhalt=GEHEIM)
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT inhalt FROM nachrichten WHERE id = ?", (kennung,)).fetchone()[0], GEHEIM, "Gegenprobe: der Inhalt liegt in der DB")
        roh = self.lage("--json")
        d = json.loads(roh)
        self.assertEqual([n["id"] for n in d["eingang_architekt"]["nachrichten"]], [kennung])
        self.assertNotIn(GEHEIM, roh)
        self.assertNotIn(GEHEIM, self.lage())

        def schluessel(wert):
            if isinstance(wert, dict):
                return set(wert) | set().union(*(schluessel(v) for v in wert.values()))
            if isinstance(wert, list):
                return set().union(*(schluessel(v) for v in wert))
            return set()

        self.assertNotIn("inhalt", schluessel(d["eingang_architekt"]))

    def test_rs61a_k2_beim_architekten_unveraendert(self):
        jetzt = kern.jetzt()
        with self.als(None), kern.lesen() as db:
            vorher = dashboard.beim_architekten(db, jetzt)
        kennungen = [self.senden(vor_min=20), self.senden(von=kern.STAB_AGENT, vor_min=10, vorgang="S-8")]
        with self.als(None), kern.lesen() as db:
            nachher = dashboard.beim_architekten(db, jetzt)
        self.assertEqual(nachher, vorher, "die Liste der Vollmacht bleibt ohne Lesenachrichten")
        self.assertFalse({e["kennung"] for e in nachher} & set(kennungen))
        self.assertEqual([n["id"] for n in self.daten()["eingang_architekt"]["nachrichten"]], kennungen, "Gegenprobe: in der Lage stehen sie")
