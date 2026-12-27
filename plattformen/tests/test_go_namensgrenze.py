"""S-1222 (Z-47 k6, Z-50; ADR 124, Punkt 10): Go-Sperre zur Namensgrenze. Ein go-Schritt entsteht nur mit der abgeschlossenen Pflichtmessung zur Namensgrenze
am Bezug des go-Schritts selbst (Außenschritt messung, `erwartet` beginnt mit `namensgrenze:`, Ergebnis erfuellt; nicht ohne, nicht darüber); sonst REFUSED
`go_namensgrenze_fehlt`. Die Sperre ist ausgeliefert an (`aussen.GO_SPERRE_AB` gesetzt); andere Tests schalten sie über `FirmaTest.go_sperre_aus` ab.
S-1367 (ADR 158): Dieselbe Prüfung läuft beim Beginnen auf beiden Wegen erneut (Gruenders Go und der Vermerk ok des Stabs). Leerraum vor `namensgrenze:` wird
nur bei nicht erfüllten Messungen übergangen; eine erfüllte mit Leerraum davor gibt nichts frei."""
import json
from unittest import mock

from test_go import GoTest  # zuerst: lädt `hilfe`, das den Pfad der Plattformen setzt

import aussen
import kern

AB = "1970-01-01T00:00:00+00:00"


def paket_summe(test, quelle):
    """Die `paket_sha256`, die die Plattform für dieses Paket bildet; leer ohne Paket."""
    if not quelle:
        return ""
    gelesen = aussen._paket_lesen(test.home / quelle)
    return aussen._liste_sha([{"datei": n, "bytes": len(d), "sha256": aussen._sha(d)} for n, d in gelesen])


def messung_eintragen(test, bezug, status="abgeschlossen", ergebnis="erfuellt", erwartet="namensgrenze: keine Namen im Paket", paket="", entschieden=None):
    """Legt direkt eine Messung als Außenschritt ab (den Weg über Anlegen und Abschluss prüft `test_messung_ueber_die_werkzeuge_deckt_das_go`)."""
    summe = paket_summe(test, paket)
    if entschieden is None and status == "abgeschlossen":
        entschieden = kern.jetzt_iso()
    with kern.transaktion() as db:
        kennung = kern.neue_id(db, "AS")
        db.execute("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt, wirkung, kriterium, entschieden) "
                   "VALUES (?, 'messung', ?, 'Namensgrenze messen', ?, 'gruender', ?, '[]', ?, ?, 'stabs-agent', ?, 'keine', '', ?)",
                   (kennung, bezug, erwartet, paket, summe, status, kern.jetzt_iso(), entschieden))
        db.execute("INSERT INTO aussenschritt_angaben (aussenschritt, faellig, ablauf, rueckzug, ergebnis_typ, ergebnis_status) VALUES (?, '', '', '', 'urteil', ?)",
                   (kennung, ergebnis))
    return kennung


class SperreTest(GoTest):
    go_sperre_aus = False  # die Tests dieses Gegenstands laufen mit der ausgelieferten Sperre

    def sperre(self, gilt_ab=AB):
        patcher = mock.patch.object(aussen, "GO_SPERRE_AB", gilt_ab)
        patcher.start()
        self.addCleanup(patcher.stop)

    def keine_go_schritte(self):
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM aussenschritte WHERE art = 'go'").fetchone())

    def mit_vermerk(self, text="Teile dieser Seiten sind KI-erzeugt und so gekennzeichnet.\n"):
        quelle = self.go_paket()
        (self.home / quelle / aussen.GO_KI_VERMERK).write_text(text, encoding="utf-8")
        return quelle


class Namensgrenze(SperreTest):
    def test_go_ohne_pflichtmessung_wird_verweigert(self):
        self.sperre()
        quelle = self.mit_vermerk()
        antwort = self.nein(self.go_anlegen(paket=quelle), "go_namensgrenze_fehlt")
        self.assertNotIn("Seite", json.dumps(antwort, ensure_ascii=False))
        self.nichts_abgelegt()

    def test_offene_oder_nicht_erfuellte_messung_genuegt_nicht(self):
        self.sperre()
        quelle = self.mit_vermerk()
        messung_eintragen(self, self.story, status="anfrage", ergebnis="")
        self.nein(self.go_anlegen(paket=quelle), "go_namensgrenze_fehlt")
        messung_eintragen(self, self.story, ergebnis="nicht_erfuellt")
        self.nein(self.go_anlegen(paket=quelle), "go_namensgrenze_fehlt")
        messung_eintragen(self, self.story, erwartet="Seo-Daten als Zahl")  # eine fremde Messung zählt nicht
        self.nein(self.go_anlegen(paket=quelle), "go_namensgrenze_fehlt")
        self.keine_go_schritte()

    def test_messung_nur_am_ziel_oder_feature_darueber_genuegt_nicht(self):
        """S-1268: Eine einzige Messung weiter oben schaltete sonst jedes spätere Go darunter frei."""
        self.sperre()
        quelle = self.mit_vermerk()
        with kern.lesen() as db:
            kette = aussen._vorfahren(db, self.story)
        self.assertGreater(len(kette), 1, "die Story hat einen Vorfahren")
        for darueber in kette[1:]:
            messung_eintragen(self, darueber)
        self.nein(self.go_anlegen(paket=quelle), "go_namensgrenze_fehlt")
        self.keine_go_schritte()

    def verweigert_mit(self, quelle, anlass):
        antwort = self.nein(self.go_anlegen(paket=quelle), "go_namensgrenze_fehlt")
        self.assertEqual(antwort["daten"]["anlass"], anlass, antwort)
        self.keine_go_schritte()

    def test_go_mit_juengster_erfuellter_messung_desselben_pakets_wird_angelegt(self):
        self.sperre()
        quelle = self.mit_vermerk()
        messung_eintragen(self, self.story, ergebnis="nicht_erfuellt", paket=quelle, entschieden="2026-01-01T00:00:00+00:00")
        messung_eintragen(self, self.story, paket=quelle, entschieden="2026-01-02T00:00:00+00:00")
        daten = self.ok(self.go_anlegen(paket=quelle))
        self.assertEqual(daten["status"], "anfrage")
        self.assertEqual(daten["paket_sha256"], paket_summe(self, quelle))

    def test_paket_nach_der_messung_geaendert(self):
        self.sperre()
        quelle = self.mit_vermerk()
        messung_eintragen(self, self.story, paket=quelle)
        (self.home / quelle / "README.md").write_text("<h1>Seite, nachträglich geändert</h1>\n", encoding="utf-8")
        self.verweigert_mit(quelle, "paket_geaendert")

    def test_spaetere_nicht_erfuellte_messung_hebt_die_erfuellte_auf(self):
        """Maßgeblich ist der Abschluss: Die zuerst angelegte Messung wird zuletzt abgeschlossen."""
        self.sperre()
        quelle = self.mit_vermerk()
        for ergebnis in ("nicht_erfuellt", "offen"):
            with self.subTest(ergebnis=ergebnis):
                messung_eintragen(self, self.story, ergebnis=ergebnis, paket=quelle, entschieden="2026-01-02T00:00:00+00:00")
                messung_eintragen(self, self.story, paket=quelle, entschieden="2026-01-01T00:00:00+00:00")
                self.verweigert_mit(quelle, "nicht_erfuellt")

    def test_gleichzeitig_abgeschlossene_messungen_muessen_alle_decken(self):
        self.sperre()
        quelle = self.mit_vermerk()
        for ergebnis in ("nicht_erfuellt", "erfuellt"):
            messung_eintragen(self, self.story, ergebnis=ergebnis, paket=quelle, entschieden="2026-01-01T00:00:00+00:00")
        self.verweigert_mit(quelle, "nicht_erfuellt")

    def test_messung_ohne_pruefsumme(self):
        self.sperre()
        quelle = self.mit_vermerk()
        messung_eintragen(self, self.story, paket=quelle, entschieden="2026-01-01T00:00:00+00:00")
        messung_eintragen(self, self.story, entschieden="2026-01-02T00:00:00+00:00")  # eine ältere passende zählt danach nicht mehr
        self.verweigert_mit(quelle, "messung_ohne_pruefsumme")

    def test_messung_ueber_die_werkzeuge_deckt_das_go(self):
        self.sperre()
        quelle = self.mit_vermerk()
        with self.als("a1-po"):
            messung = self.ok(aussen.aussenschritt_anlegen("messung", self.story, "Namensgrenze messen", "namensgrenze: keine Namen im Paket", quelle,
                                                           wirkung="keine", ergebnis_typ="urteil"))["id"]
        self.verweigert_ohne_go_schritt(quelle)
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", messung, notiz="geprüft", status="erfuellt"))
        self.assertEqual(self.ok(self.go_anlegen(paket=quelle))["paket_sha256"], self.zeile(messung)["paket_sha256"])

    def verweigert_ohne_go_schritt(self, quelle):
        self.nein(self.go_anlegen(paket=quelle), "go_namensgrenze_fehlt")
        self.keine_go_schritte()

    def angelegt(self):
        """Ein go-Schritt mit erfüllter Messung zum selben Paket, unter einem Go vorab (damit auch der Stab ihn prüfen darf)."""
        self.sperre()
        quelle = self.mit_vermerk()
        messung_eintragen(self, self.story, paket=quelle, entschieden="2026-01-01T00:00:00+00:00")
        self.ok(self.go_vorab())
        return quelle, self.ok(self.go_anlegen(paket=quelle))["id"]

    def beginnen(self, weg, kennung):
        if weg == "_beginnen":
            return self.mensch(aussen.beginnen_mensch, "gruender", kennung)
        return self.vermerk(kennung)

    def beginn_verweigert(self, weg, kennung, anlass):
        antwort = self.nein(self.beginnen(weg, kennung), "go_namensgrenze_fehlt")
        self.assertEqual(antwort["daten"]["anlass"], anlass, antwort)
        zeile = self.zeile(kennung)
        self.assertEqual((zeile["status"], zeile["go_sha256"], zeile["go_von"], zeile["go_pruefung"]), ("anfrage", "", "", ""))

    def spaetere_messung_verweigert(self, weg, **messung):
        quelle, kennung = self.angelegt()
        messung_eintragen(self, self.story, paket=quelle, entschieden="2026-01-02T00:00:00+00:00", ergebnis="nicht_erfuellt", **messung)
        self.beginn_verweigert(weg, kennung, "nicht_erfuellt")

    def test_spaetere_nicht_erfuellte_messung_haelt_gruenders_go_auf(self):
        self.spaetere_messung_verweigert("_beginnen")

    def test_spaetere_nicht_erfuellte_messung_haelt_den_vermerk_ok_auf(self):
        self.spaetere_messung_verweigert("go_pruefung_vermerken")

    def test_leerraum_versteckt_die_nicht_erfuellte_messung_nicht_bei_gruenders_go(self):
        self.spaetere_messung_verweigert("_beginnen", erwartet="  namensgrenze: keine Namen im Paket")

    def test_leerraum_versteckt_die_nicht_erfuellte_messung_nicht_beim_vermerk(self):
        self.spaetere_messung_verweigert("go_pruefung_vermerken", erwartet="\t\n\u00a0Namensgrenze: keine Namen im Paket")

    def test_leerraum_versteckt_die_nicht_erfuellte_messung_nicht_beim_anlegen(self):
        self.sperre()
        quelle = self.mit_vermerk()
        messung_eintragen(self, self.story, paket=quelle, entschieden="2026-01-01T00:00:00+00:00")
        messung_eintragen(self, self.story, paket=quelle, entschieden="2026-01-02T00:00:00+00:00", ergebnis="nicht_erfuellt",
                          erwartet=" \r\nnamensgrenze: keine Namen im Paket")
        self.verweigert_mit(quelle, "nicht_erfuellt")

    def test_erfuellte_messung_mit_leerraum_allein_gibt_nichts_frei(self):
        self.sperre()
        quelle = self.mit_vermerk()
        for leerraum in (" ", "\t", "\r\n", "\u00a0"):
            messung_eintragen(self, self.story, paket=quelle, erwartet=leerraum + "namensgrenze: keine Namen im Paket")
            with self.subTest(leerraum=leerraum):
                self.verweigert_mit(quelle, "keine_messung")

    def test_erfuellte_messung_mit_leerraum_hebt_die_nicht_erfuellte_nicht_auf(self):
        quelle, kennung = self.angelegt()
        messung_eintragen(self, self.story, paket=quelle, entschieden="2026-01-02T00:00:00+00:00", ergebnis="nicht_erfuellt")
        messung_eintragen(self, self.story, paket=quelle, entschieden="2026-01-03T00:00:00+00:00", erwartet=" namensgrenze: keine Namen im Paket")
        for weg in ("_beginnen", "go_pruefung_vermerken"):
            with self.subTest(weg=weg):
                self.beginn_verweigert(weg, kennung, "nicht_erfuellt")

    def test_leerraum_bei_fehlendem_oder_offenem_ergebnis_sperrt(self):
        quelle, kennung = self.angelegt()
        for tag, ergebnis in enumerate(("offen", "", None), start=2):
            messung = messung_eintragen(self, self.story, paket=quelle, entschieden=f"2026-01-0{tag}T00:00:00+00:00", ergebnis=ergebnis or "",
                                        erwartet=" namensgrenze: keine Namen im Paket")
            if ergebnis is None:  # ganz ohne Angaben zum Ergebnis
                with kern.transaktion() as db:
                    db.execute("DELETE FROM aussenschritt_angaben WHERE aussenschritt = ?", (messung,))
            for weg in ("_beginnen", "go_pruefung_vermerken"):
                with self.subTest(ergebnis=ergebnis, weg=weg):
                    self.beginn_verweigert(weg, kennung, "nicht_erfuellt")

    def test_spaetere_messung_eines_anderen_pakets_haelt_beide_wege_auf(self):
        _, kennung = self.angelegt()
        messung_eintragen(self, self.story, entschieden="2026-01-02T00:00:00+00:00")
        for weg in ("_beginnen", "go_pruefung_vermerken"):
            with self.subTest(weg=weg):
                self.beginn_verweigert(weg, kennung, "messung_ohne_pruefsumme")

    def test_einwand_bleibt_trotz_nicht_erfuellter_messung_moeglich(self):
        """Ein Einwand beginnt nichts; er darf nicht an der Messung scheitern."""
        quelle, kennung = self.angelegt()
        messung_eintragen(self, self.story, paket=quelle, entschieden="2026-01-02T00:00:00+00:00", ergebnis="nicht_erfuellt")
        self.assertEqual(self.ok(self.vermerk(kennung, ergebnis="einwand", notiz="Messung nicht erfüllt"))["status"], "anfrage")

    def unveraendert_erfuellt_beginnt(self, weg):
        quelle, kennung = self.angelegt()
        messung_eintragen(self, self.story, paket=quelle, entschieden="2026-01-02T00:00:00+00:00")  # auch eine weitere erfüllte hält nicht auf
        self.assertEqual(self.ok(self.beginnen(weg, kennung))["status"], "in_arbeit")
        self.assertEqual(self.zeile(kennung)["go_sha256"], paket_summe(self, quelle))

    def test_unveraendert_erfuellt_beginnt_mit_gruenders_go(self):
        self.unveraendert_erfuellt_beginnt("_beginnen")

    def test_unveraendert_erfuellt_beginnt_mit_dem_vermerk_ok(self):
        self.unveraendert_erfuellt_beginnt("go_pruefung_vermerken")

    def test_ausgeliefert_ist_die_sperre_an(self):
        self.assertTrue(aussen.GO_SPERRE_AB)
        self.nein(self.go_anlegen(), "go_namensgrenze_fehlt")  # ohne jeden Patch: im ausgelieferten Stand
        self.keine_go_schritte()

    def test_unlesbare_sperre_ist_nie_aus(self):
        for roh in (5, None, "kein Zeitpunkt"):
            with self.subTest(roh=roh):
                self.sperre(gilt_ab=roh)
                self.nein(self.go_anlegen(paket=self.mit_vermerk()), "go_sperre_ungueltig")
        self.nichts_abgelegt()
