# Geprüfte Module: cli und dashboard (BeiDirAlle), bus und takt (MeldungenSchliessen).
"""S-1742 (OPL-539): (a) `./firma lage` und `./firma status` zeigen alle Punkte „Bei dir“, je Punkt Kennung und eine Zeile. (b) Ist der Vorgang am Ende,
schließt die Plattform die Meldung an den Gründer selbst, mit Nachweis; ein offener Vorgang bleibt stehen."""
import contextlib
import io
from datetime import datetime, timedelta, timezone
from unittest import mock

from hilfe import FirmaTest

import aussen
import bus
import cli
import dashboard
import freigabe
import kern
import rahmen
import takt

START = datetime(2026, 11, 14, 8, 0, tzinfo=timezone.utc)
SPAETER = (START + timedelta(hours=1)).isoformat(timespec="seconds")


def um(zeit):
    return mock.patch.object(kern, "jetzt", return_value=zeit)


class BeiDirAlle(FirmaTest):
    def rufe(self, befehl):
        ausgabe = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(ausgabe):
            self.assertEqual(cli.main([befehl]), 0)
        return ausgabe.getvalue()

    def punkte_in(self, befehl):
        """Die Zeilen des Abschnitts „Bei dir“, je Punkt eine."""
        zeilen = self.rufe(befehl).splitlines()
        if befehl == "status":
            beginn = next(i for i, z in enumerate(zeilen) if z.startswith("Bei dir:")) + 1
            ende = next((i for i in range(beginn, len(zeilen)) if not zeilen[i].startswith("  ")), len(zeilen))
            return zeilen[beginn:ende]
        beginn = next(i for i, z in enumerate(zeilen) if z.startswith("## Bei dir")) + 1
        ende = next((i for i in range(beginn, len(zeilen)) if zeilen[i].startswith("## ")), len(zeilen))
        return [z for z in zeilen[beginn:ende] if z.startswith("| ") and not z.startswith("| Ziel |")]

    def eskalationen(self, anzahl, vorgang=None):
        with kern.transaktion() as db:
            return [bus.systemnachricht(db, "a1-po", "gruender", "escalation.raise", vorgang or f"V-{i}", "erste Zeile\nzweite Zeile") for i in range(anzahl)]

    def test_alle_punkte_je_eine_zeile_mit_kennung(self):
        ziel = self.ziel_bereit()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET was = 'Titel\nmit\r\nUmbruch' WHERE id = ?", (ziel,))
        kennungen = self.eskalationen(dashboard.BEI_DIR_ZEILEN + 3) + self.eskalationen(1, vorgang=ziel)
        for befehl in ("status", "lage"):
            with self.subTest(befehl=befehl):
                zeilen = self.punkte_in(befehl)
                self.assertEqual(len(zeilen), len(kennungen), zeilen)
                for kennung in kennungen:
                    self.assertEqual(sum(1 for z in zeilen if f"{kennung} (eskalation)" in z), 1, kennung)
                self.assertNotIn("weitere: `./firma lage`", "\n".join(zeilen))

    def test_gegenfall_ohne_punkte_und_erledigt(self):
        self.assertIn("Bei dir: nichts", self.rufe("status"))
        self.assertEqual(self.punkte_in("lage"), [])
        offen, erledigt = self.eskalationen(2)
        with kern.transaktion() as db:
            db.execute("UPDATE nachrichten SET status = 'erledigt' WHERE id = ?", (erledigt,))
        for befehl in ("status", "lage"):
            with self.subTest(befehl=befehl):
                text = "\n".join(self.punkte_in(befehl))
                self.assertIn(offen, text)
                self.assertNotIn(erledigt, text)

    def test_bericht_nach_aussen_bleibt_gekuerzt(self):
        self.eskalationen(dashboard.BEI_DIR_ZEILEN + 2)
        self.assertIn("und 2 weitere: `./firma lage`", dashboard.unternehmen())


class MeldungenSchliessen(FirmaTest):
    def meldung(self, vorgang, an="gruender", zeit=START, code="escalation.raise"):
        with um(zeit), kern.transaktion() as db:
            return bus.systemnachricht(db, "a1-po", an, code, vorgang, "x")

    def setzen(self, tabelle, kennung, status, spalte, zeit=SPAETER):
        with kern.transaktion() as db:
            db.execute(f"UPDATE {tabelle} SET status = ?, {spalte} = ? WHERE id = ?", (status, zeit, kennung))

    def status(self, kennung):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM nachrichten WHERE id = ?", (kennung,)).fetchone()[0]

    def nachweise(self):
        return [e["daten"] for e in self.kette() if e["art"] == "bus.meldung_geschlossen"]

    def vorgaenge(self):
        """(Tabelle, Kennung, Spalte des Endes, Endstand, offener Stand) je Art."""
        with um(START):
            ziel = self.ziel_bereit()
            schritt = self.ok(aussen.aussenschritt_anlegen("probe", ziel, "Zweck", "Log", wirkung="keine"))["id"]
            antrag = self.ok(freigabe.freigabe_anfragen("kosten", "Kurs", "w", "r", "r", "n", gegenstand={"eur_je_usd": 0.9}))["id"]
        return [("aussenschritte", schritt, "entschieden", "abgeschlossen", "in_arbeit"), ("freigaben", antrag, "entschieden", "erteilt", "offen"),
                ("eintraege", ziel, "geaendert", "verworfen", "bereit")]

    def test_ende_schliesst_mit_nachweis_offen_bleibt(self):
        for tabelle, kennung, spalte, ende, offen in self.vorgaenge():
            with self.subTest(tabelle=tabelle):
                meldung = self.meldung(kennung)
                self.setzen(tabelle, kennung, offen, spalte)
                self.assertEqual(bus.erledigte_meldungen_schliessen(), [], "ein offener Vorgang bleibt stehen")
                self.assertEqual(self.status(meldung), "offen")
                self.setzen(tabelle, kennung, ende, spalte)
                self.assertEqual(bus.erledigte_meldungen_schliessen(), [meldung])
                self.assertEqual(self.status(meldung), "erledigt")
                nachweis = self.nachweise()[-1]
                self.assertEqual((nachweis["id"], nachweis["vorgang"], nachweis["stand"], nachweis["an"]), (meldung, kennung, ende, "gruender"))
                self.assertEqual(bus.erledigte_meldungen_schliessen(), [], "nur einmal")

    def test_planung_am_ende(self):
        with kern.transaktion() as db:
            db.execute("INSERT INTO planungen (id, status, etappen, gestartet_von, erstellt, geaendert) VALUES ('PL-1', 'teams', 1, 'gruender', ?, ?)", (SPAETER, SPAETER))
        meldung = self.meldung("PL-1")
        self.assertEqual(bus.erledigte_meldungen_schliessen(), [])
        self.setzen("planungen", "PL-1", "abgeschlossen", "geaendert")
        self.assertEqual(bus.erledigte_meldungen_schliessen(), [meldung])

    def test_jeder_endstand_schliesst_jeder_andere_nicht(self):
        """Alle Werte aus VORGANG_ENDE, je Tabelle; die Tabelle selbst steht hier noch einmal, damit ein entfallener Endstand auffällt."""
        self.assertEqual({t: enden for t, (_, enden) in bus.VORGANG_ENDE.items()},
                         {"eintraege": ("abgenommen", "verworfen"), "aussenschritte": ("abgeschlossen", "abgelehnt"), "freigaben": ("erteilt", "abgelehnt"),
                          "planungen": ("abgeschlossen", "verworfen")})
        with kern.transaktion() as db:
            db.execute("INSERT INTO planungen (id, status, etappen, gestartet_von, erstellt, geaendert) VALUES ('PL-1', 'teams', 1, 'gruender', ?, ?)", (SPAETER, SPAETER))
        for tabelle, kennung, spalte, _, offen in (*self.vorgaenge(), ("planungen", "PL-1", "geaendert", "", "teams")):
            for ende in bus.VORGANG_ENDE[tabelle][1]:
                with self.subTest(tabelle=tabelle, ende=ende):
                    self.setzen(tabelle, kennung, offen, spalte)
                    meldung = self.meldung(kennung, code="info.system.notice")
                    self.assertEqual(bus.erledigte_meldungen_schliessen(), [])
                    self.setzen(tabelle, kennung, ende, spalte)
                    self.assertEqual(bus.erledigte_meldungen_schliessen(), [meldung])
                    self.assertEqual(self.nachweise()[-1]["stand"], ende)

    def test_fristmeldung_des_takts_schliesst_mit_dem_schritt(self):
        """Der echte Weg: `takt._aussen_frist` meldet dem Gründer unter `aussen_frist:<AS-n>`, die Wartefrist unter `wartefrist:<Kennung>:<Zustand>`."""
        (_, schritt, _, _, _), (_, antrag, _, _, _), _ = self.vorgaenge()
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET bediener = 'gruender' WHERE id = ?", (schritt,))
        with um(START):
            takt._aussen_erinnern(kern.modell())
        with kern.lesen() as db:
            (sofort,) = [z["id"] for z in db.execute("SELECT id FROM nachrichten WHERE an = 'gruender' AND vorgang = ?", (f"aussen_frist:{schritt}",))]
        frist = self.meldung(f"wartefrist:{schritt}:in_arbeit", code="info.system.notice")
        freigabefrist = self.meldung(f"wartefrist:{antrag}:offen", code="info.system.notice")
        eskalation = self.meldung(f"aussen_frist:{schritt}")
        neuer = self.meldung(f"aussen_frist:{schritt}", code="info.system.notice", zeit=START + timedelta(hours=2))
        self.assertEqual(bus.erledigte_meldungen_schliessen(), [], "der Schritt ist offen")
        self.setzen("aussenschritte", schritt, "abgeschlossen", "entschieden")
        self.assertEqual(bus.erledigte_meldungen_schliessen(), [sofort, frist])
        self.assertEqual([(n["id"], n["vorgang"], n["stand"]) for n in self.nachweise()],
                         [(sofort, f"aussen_frist:{schritt}", "abgeschlossen"), (frist, f"wartefrist:{schritt}:in_arbeit", "abgeschlossen")])
        for kennung in (freigabefrist, eskalation, neuer):
            self.assertEqual(self.status(kennung), "offen", kennung)

    def test_eskalation_eines_verbs_bleibt_beim_gruender(self):
        """`resolve.evidence` belegt nur einen späteren sauberen Lauf. Damit nimmt kein Agent dem Gründer eine offene Eskalation weg; er erledigt sie selbst."""
        rahmen.festlegen("mensch:gruender")
        with um(START), self.als("einheit-a-po"):
            verb = self.ok(rahmen.verb("escalate.gruender", "ohne Kennung", "Konflikt", einheit="A"))
        self.lauf_buchen("sauber", ende="2099-01-01T00:00:00+00:00")
        with self.als("einheit-a-po"):
            self.ok(rahmen.verb("resolve.evidence", verb["id"], "entschieden", nachweis_lauf="sauber",
                                vermeidung={"nicht_vermeidbar": "Grund", "herkunft": "vom Eskalierenden"}))
        self.assertEqual(bus.erledigte_meldungen_schliessen(), [])
        self.assertEqual(self.status(verb["nachricht"]), "offen")

    def test_gegenfaelle_bleiben_stehen(self):
        _, (_, antrag, spalte, ende, _), _ = self.vorgaenge()
        an_andere = self.meldung(antrag, an="sparring")
        nach_dem_ende = self.meldung(antrag, zeit=START + timedelta(hours=2))
        gleiche_sekunde = self.meldung(antrag, zeit=START + timedelta(hours=1))
        ohne_vorgang = [self.meldung(v) for v in ("go_pruefung", "tagesblatt:2026-11-14", "A-999", "V-1", f"aussen_frist:{antrag}")]
        self.setzen("freigaben", antrag, ende, spalte)
        self.assertEqual(bus.erledigte_meldungen_schliessen(), [])
        for kennung in (an_andere, nach_dem_ende, gleiche_sekunde, *ohne_vorgang):
            self.assertEqual(self.status(kennung), "offen", kennung)
        self.assertEqual(self.nachweise(), [])

    def test_ohne_journal_bleibt_stehen(self):
        _, (_, antrag, spalte, ende, _), _ = self.vorgaenge()
        meldung = self.meldung(antrag)
        with kern.transaktion() as db:
            db.execute("UPDATE nachrichten SET code = 'info.system.notice' WHERE id = ?", (meldung,))
        self.setzen("freigaben", antrag, ende, spalte)
        self.assertEqual(bus.erledigte_meldungen_schliessen(), [])
        self.assertEqual(self.status(meldung), "offen")

    def test_der_takt_schliesst(self):
        _, (_, antrag, spalte, ende, _), _ = self.vorgaenge()
        meldung = self.meldung(antrag)
        self.setzen("freigaben", antrag, ende, spalte)
        with mock.patch.object(takt.bus, "erledigte_meldungen_schliessen", wraps=bus.erledigte_meldungen_schliessen) as schliessen:
            self.ok(takt.einmal())
        self.assertEqual(schliessen.call_count, 1)
        self.assertEqual(self.status(meldung), "erledigt")
