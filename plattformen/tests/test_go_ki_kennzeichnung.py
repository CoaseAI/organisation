"""S-1222 (Z-47 k6, Z-50; ADR 124): Das Go-Tor verweigert jede Veröffentlichung ohne Kennzeichnungsvermerk für KI-Inhalte (Datei `ki-kennzeichnung.txt` mit
Inhalt im Paket) mit REFUSED `go_ki_kennzeichnung_fehlt`."""
from test_go_namensgrenze import SperreTest, messung_eintragen


class KiKennzeichnung(SperreTest):
    def test_go_ohne_vermerk_wird_verweigert(self):
        self.sperre()
        quelle = self.go_paket()
        messung_eintragen(self, self.story, paket=quelle)
        self.nein(self.go_anlegen(paket=quelle), "go_ki_kennzeichnung_fehlt")
        self.keine_go_schritte()

    def test_leerer_vermerk_genuegt_nicht(self):
        self.sperre()
        quelle = self.mit_vermerk(" \n")
        messung_eintragen(self, self.story, paket=quelle)
        self.nein(self.go_anlegen(paket=quelle), "go_ki_kennzeichnung_fehlt")
        self.keine_go_schritte()

    def test_vermerk_in_unterordner_zaehlt(self):
        self.sperre()
        quelle = self.go_paket()
        (self.home / quelle / "bilder" / "ki-kennzeichnung.txt").write_text("KI-erzeugt, gekennzeichnet\n", encoding="utf-8")
        messung_eintragen(self, self.story, paket=quelle)
        self.ok(self.go_anlegen(paket=quelle))

    def test_go_mit_vermerk_wird_angelegt(self):
        self.sperre()
        quelle = self.mit_vermerk()
        messung_eintragen(self, self.story, paket=quelle)
        daten = self.ok(self.go_anlegen(paket=quelle))
        self.assertEqual(daten["status"], "anfrage")
