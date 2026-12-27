"""S-451 (Träger ON-k9 Rest, RN-4; Z-38 A-k17): Stützt eine Rolle eines Teams eine Handlung auf eine Entscheidung des Gründers, gilt als Grundlage nur eine
Freigabe mit Kennung, nie eine Chat-Klausel. Die Freigabe ist hier eine Fixture: eine Zeile in der Datenbank des Tests. Gemessen wird nur an ihr, im Betrieb
wirkt die Regel nicht (kein Befehl, kein MCP-Werkzeug)."""
from pathlib import Path

from hilfe import FirmaTest

import bus
import kern


class TeamrolleGrundlage(FirmaTest):
    def freigabe_fixture(self, kennung="A-901", status="erteilt", mensch="gruender", weg="terminal"):
        with kern.transaktion() as db:
            db.execute("INSERT INTO freigaben (id, art, gegenstand, was, warum, risiko, rollback, nachweis, von, status, mensch, erstellt, entschieden, weg) "
                       "VALUES (?, 'aktion', '{}', 'Fixture', 'Test', 'keines', 'keiner', 'Test', 'a1-po', ?, ?, ?, ?, ?)",
                       (kennung, status, mensch, kern.jetzt_iso(), kern.jetzt_iso(), weg))
        return {"art": "freigabe", "id": kennung}

    def beauftragen(self, grundlage, rolle="a1-po"):
        with kern.transaktion() as db:
            return bus.auftrag_der_teamrolle(db, rolle, "a1-autor-1", "Der Gründer hat entschieden, bitte umsetzen.", grundlage)

    def zahl_nachrichten(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM nachrichten").fetchone()[0]

    def verweigert(self, grund, grundlage, rolle="a1-po"):
        with self.assertRaises(kern.Verweigert) as fehler:
            self.beauftragen(grundlage, rolle)
        self.assertEqual(fehler.exception.grund, grund)
        self.assertEqual(self.zahl_nachrichten(), 0)

    def test_teamrolle_grundlage_freigabe_kennung_angenommen(self):
        grundlage = self.freigabe_fixture()
        for rolle in ("a1-po", "a1-teamcoach", "a1-autor-2"):
            with self.subTest(rolle=rolle):
                daten = self.beauftragen(grundlage, rolle)
                self.assertEqual(daten["grundlage"], {"art": "freigabe", "id": "A-901"})
                nachweis = [e for e in kern.nachweise_lesen() if e.get("art") == "bus.auftrag_grundlage"][-1]["daten"]
                self.assertEqual((nachweis["id"], nachweis["auftraggeber"], nachweis["grundlage"]), (daten["id"], rolle, grundlage))
        self.assertEqual(self.zahl_nachrichten(), 3)

    def test_teamrolle_grundlage_chat_klausel_verweigert(self):
        """Negativtest: auch mit einer erteilten Freigabe daneben, und auch, wenn die Chat-Klausel eine Kennung mitbringt."""
        self.freigabe_fixture()
        chat = {"art": "chat", "sitzung": "s-1", "zeit": kern.jetzt_iso(), "klausel": "Mach das."}
        for rolle in ("a1-po", "a1-teamcoach", "a1-autor-1"):
            for grundlage in (chat, {**chat, "id": "A-901"}):
                with self.subTest(rolle=rolle, mit_kennung="id" in grundlage):
                    self.verweigert("grundlage_nur_freigabe_kennung", grundlage, rolle)
        self.assertEqual([e for e in kern.nachweise_lesen() if e.get("art") == "bus.auftrag_grundlage"], [])

    def test_andere_oder_keine_grundlage_wird_verweigert(self):
        self.freigabe_fixture()
        for grundlage in (None, {}, "A-901", "Chat: Mach das.", {"art": "dauerauftrag", "id": "DA-1"}, {"art": "vollmacht"}):
            with self.subTest(grundlage=grundlage):
                self.verweigert("grundlage_nur_freigabe_kennung", grundlage)

    def test_kennung_fehlt_oder_ist_unbekannt(self):
        for kennung in (None, "", "DA-1", "A-0", "Mach das.", 901):
            with self.subTest(kennung=kennung):
                self.verweigert("freigabe_kennung_ungueltig", {"art": "freigabe", "id": kennung})
        self.verweigert("freigabe_unbekannt", {"art": "freigabe", "id": "A-902"})

    def test_nur_eine_erteilte_freigabe_zaehlt(self):
        for nummer, status in enumerate(("offen", "abgelehnt"), start=1):
            with self.subTest(status=status):
                self.verweigert("freigabe_nicht_erteilt", self.freigabe_fixture(f"A-91{nummer}", status=status))

    def test_nur_eine_freigabe_des_gruenders_zaehlt(self):
        faelle = (("sparring", "terminal"), ("gruender", "chat"), ("gruender", "dauerauftrag"), ("gruender", "vollmacht"), ("gruender", ""))
        for nummer, (mensch, weg) in enumerate(faelle, start=1):
            with self.subTest(mensch=mensch, weg=weg):
                self.verweigert("freigabe_nicht_vom_gruender", self.freigabe_fixture(f"A-92{nummer}", mensch=mensch, weg=weg))

    def test_stab_sitzung_des_gruenders_zaehlt(self):
        self.assertEqual(self.beauftragen(self.freigabe_fixture(weg="stab_sitzung"))["grundlage"]["id"], "A-901")

    def test_stab_und_architekt_sind_keine_teamrolle(self):
        grundlage = self.freigabe_fixture()
        for rolle in ("stabs-agent", "unternehmensarchitekt"):
            with self.subTest(rolle=rolle):
                self.verweigert("keine_teamrolle", grundlage, rolle)

    def test_kein_befehl_und_kein_werkzeug(self):
        """Bis zur Mandatsfreigabe des Gründers ruft nichts im Betrieb den Weg auf."""
        namen = [w.__name__ for w in bus.WERKZEUGE]
        self.assertNotIn("auftrag_der_teamrolle", namen)
        self.assertNotIn("teamrolle_grundlage_pruefen", namen)
        for datei in sorted(Path(bus.__file__).parent.glob("*.py")):
            if datei.name != "bus.py":
                with self.subTest(datei=datei.name):
                    text = datei.read_text(encoding="utf-8")
                    if datei.name == "codelint.py":
                        # S-469: Der Lint nennt den Weg genau einmal als Sendeweg (Schlüssel in SENDEWEGE), um den Code an jeder Aufrufstelle zu prüfen; das
                        # ist kein Aufruf. Jede weitere Nennung in codelint.py bleibt rot.
                        text = text.replace('"auftrag_der_teamrolle": 5,', "", 1)
                    self.assertNotIn("auftrag_der_teamrolle", text)
