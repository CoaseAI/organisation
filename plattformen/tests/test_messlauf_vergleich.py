"""S-741 (F-214:k1): Der Vergleichsweg Mac gegen Container in `messlauf`.

Ein Vergleichslauf (`vergleich` mac oder container) misst denselben Commit mehrfach (umgeht `_schon` ausdrücklich, im Nachweis), zählt nie für Bericht und
Zustimmung und fällt nie auf den anderen Rechner zurück. Der echte Container läuft hier nicht; die Docker-Naht ist ersetzt. Die drei echten Vergleichspaare mit
ML-Kennungen entstehen auf dem Firmen-Mac (Außenschritt)."""
import unittest
from unittest import mock

from hilfe import schreibe_json
from test_container_lauf import DIGEST
from test_messlauf import GRUEN, MessTest, modell_mit_messen

import container_lauf
import diagnosepaket
import kern
import messlauf
import prueflauf
import zustimmung

KONFIG = {"messlauf_container": True}


class Vergleich(MessTest):
    def setUp(self):
        super().setUp()
        # U13ba: Kopplung an den Mac-Rest nur außerhalb von linux/wsl; im Linux-Container sonst ohne Mac-Rest (Muster U10a)
        p = mock.patch.object(kern, "betriebsart", return_value="macos"); p.start(); self.addCleanup(p.stop)

    def image_pinnen(self, digest=DIGEST):
        """Nur der Digest im Modell; der Schalter `messlauf_container` bleibt aus."""
        m = modell_mit_messen()
        m["platforms"]["messimage"] = {"name": "coase-messimage", "kontext": "colima", "digests": {"arm64": digest}}
        schreibe_json(kern.modell_pfad(), m)

    def container_ende(self, kennung, commit, **antwort):
        """Führt den Lauf mit ersetzter Docker-Naht aus; der Mac darf dabei nicht messen."""
        ergebnis = {"ergebnis": "gruen", "grund": "", "ausgabe": "OK", "image_digest": DIGEST,
                    "rueckmeldung": {"commit": commit, "image_digest": DIGEST, "rechner": "firmen-mac", "gestartet": "2026-12-07T08:00:00+00:00",
                                     "gewartet_ms": 5}, **antwort}
        with mock.patch.object(container_lauf, "messen", return_value=ergebnis) as container, mock.patch.object(prueflauf, "commit_pruefen") as mac:
            self.ok(messlauf.ausfuehren(kennung))
        mac.assert_not_called()
        container.assert_called_once()
        self.assertEqual(container.call_args.args[1], commit)
        return self.zeile(kennung)

    def schalter_aus(self):
        self.assertIsNot(kern.konfiguration().get("messlauf_container"), True)
        self.assertFalse(messlauf.container_aktiv(kern.modell()))

    def container_an(self):
        self.image_pinnen()
        echt = kern.konfiguration
        konfig = mock.patch.object(kern, "konfiguration", side_effect=lambda: {**echt(), **KONFIG})
        konfig.start()
        self.addCleanup(konfig.stop)

    def vergleichen(self, story, art, pruefung="unittest", wer="unternehmensarchitekt", commit=""):
        with self.als(wer):
            return messlauf.messlauf_anfordern(story, pruefung, None, art, commit)

    def abgewiesen(self, agent):
        """S-751: `agent` bekommt am Vergleichsweg die Weigerung, auch nachdem am Commit schon gemessen ist; es entsteht kein Lauf und kein Git wird gelesen."""
        story, _, commit = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=GRUEN):
            self.ok(messlauf.ausfuehren("ML-1"))
        vorher = self.zeilen("messlaeufe")
        with mock.patch.object(messlauf, "_koepfe") as git, mock.patch.object(messlauf, "_vergleich_commit") as git_commit:
            for art, angabe in (("mac", ""), ("container", ""), ("mac", commit), ("", commit)):  # S-771: auch die Commit-Angabe
                with self.subTest(vergleich=art, commit=bool(angabe)):
                    self.nein(self.vergleichen(story, art, wer=agent, commit=angabe), "vergleich_nur_plattform_oder_architekt")
        git.assert_not_called()
        git_commit.assert_not_called()
        self.assertEqual(self.zeilen("messlaeufe"), vorher)

    def test_vergleich_abgewiesen_fuer_t_ut_auch_mit_claim(self):
        self.abgewiesen("a1-autor-1")  # hält den Claim der Story und darf normal messen

    def test_vergleich_abgewiesen_fuer_t_po_des_teams(self):
        self.abgewiesen("a1-po")

    def test_vergleich_abgewiesen_fuer_t_am(self):
        self.abgewiesen("a1-teamcoach")

    def test_vergleich_abgewiesen_fuer_e_po(self):
        self.abgewiesen("einheit-a-po")

    def test_vergleich_abgewiesen_fuer_stab(self):
        self.abgewiesen("stabs-agent")

    def test_vergleich_abgewiesen_fuer_t_ut_ohne_claim_und_pruefzelle(self):
        story, _, _ = self.mit_baum()
        for agent in ("a1-autor-2", "qs-pruefer-1"):
            with self.subTest(agent=agent):
                self.nein(self.vergleichen(story, "mac", wer=agent), "vergleich_nur_plattform_oder_architekt")
        self.assertEqual(self.zeilen("messlaeufe"), [])

    def test_vergleich_architekt_nicht_an_story_am_ende_und_misst_sonst_nicht(self):
        story, _, _ = self.mit_baum()
        self.nein(self.anfordern("unternehmensarchitekt", story, "unittest"), "anfordern_nicht_erlaubt")  # der normale Weg bleibt zu
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (story,))
        self.nein(self.vergleichen(story, "mac"), "status_falsch")
        self.assertEqual(self.zeilen("messlaeufe"), [])

    def test_gruener_vergleichslauf_zaehlt_weder_voll_gemessen_noch_uebernehmbar_noch_schon(self):
        story, _, commit = self.mit_baum()
        self.ok(self.vergleichen(story, "mac"))
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=GRUEN):
            self.ok(messlauf.ausfuehren("ML-1"))
        zeile = self.zeile("ML-1")
        self.assertEqual((zeile["zustand"], zeile["angefordert_von"]), ("gruen", "unternehmensarchitekt"))

        def zaehlt():
            with kern.lesen() as db:
                return (messlauf._voll_gemessen(db, "organisation", commit, "unittest"),
                        zustimmung._messlauf_uebernehmbar(db, commit, "unittest", zeile["definition"]),
                        messlauf._schon(db, "organisation", commit, "unittest"))

        self.assertEqual(zaehlt(), (None, None, None))
        with kern.transaktion() as db:  # Gegenprobe: derselbe Lauf ohne `vergleich` zählt in allen drei Regeln
            db.execute("UPDATE messlaeufe SET vergleich = '' WHERE id = 'ML-1'")
        for treffer in zaehlt():
            self.assertIsNotNone(treffer)

    def test_vergleich_umgeht_schon_gemessen_und_ist_im_nachweis(self):
        story, _, commit = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=GRUEN):
            self.ok(messlauf.ausfuehren("ML-1"))
        self.nein(self.anfordern("a1-autor-1", story, "unittest"), "schon_gemessen")
        antwort = self.ok(self.vergleichen(story, "mac"))
        self.assertEqual(antwort["id"], "ML-2")
        zeile = self.zeile("ML-2")
        self.assertEqual((zeile["vergleich"], zeile["commit_hash"], zeile["rechner"], zeile["zustand"]), ("mac", commit, "firmen-mac", "angefordert"))
        self.assertEqual(self.letzter("messlauf.angefordert")["daten"]["vergleich"], "mac")
        self.assertEqual(self.zeile("ML-1")["vergleich"], "")

    def test_vergleichslauf_zaehlt_nie_fuer_entdopplung_und_loest_nichts_ab(self):
        story, _, commit = self.mit_baum()
        self.ok(self.vergleichen(story, "mac"))
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=GRUEN):
            self.ok(messlauf.ausfuehren("ML-1"))
        self.assertEqual(self.zeile("ML-1")["zustand"], "gruen")
        with kern.lesen() as db:
            self.assertIsNone(messlauf._schon(db, "organisation", commit, "unittest"), "ein Vergleichslauf ist kein Ergebnis für die Entdopplung")
            self.assertEqual(messlauf._offene(db, story, "organisation", "unittest"), [])
            self.assertIsNone(messlauf._voll_gemessen(db, "organisation", commit, "unittest"))
        antwort = self.ok(self.anfordern("a1-autor-1", story, "unittest"))  # der normale Lauf wird angelegt, nicht übersprungen
        self.assertEqual(antwort["angefordert"][0]["id"], "ML-2")
        self.assertEqual(self.zeile("ML-2")["vergleich"], "")
        self.assertEqual(self.zeile("ML-1")["zustand"], "gruen", "wird nicht abgelöst")

    def test_gruener_vergleichslauf_zaehlt_nie_fuer_zustimmung_diagnose_und_schlussmessung(self):
        story, _, commit = self.mit_baum()
        self.ok(self.vergleichen(story, "mac"))
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=GRUEN):
            self.ok(messlauf.ausfuehren("ML-1"))
        definition = self.zeile("ML-1")["definition"]
        self.assertTrue(definition, "der Lauf trägt seine Definition; nur `vergleich` hält ihn von der Übernahme ab")
        with kern.transaktion() as db:  # ein abgenommener Berichtsstand genau dieses Commits: ohne `vergleich` wäre ML-1 die Schlussmessung
            db.execute("INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) SELECT id, runde, 'organisation', ?, 'R-1', ? "
                       "FROM eintraege WHERE id = ?", (commit, kern.jetzt_iso(), story))
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (story,))
        with kern.lesen() as db:
            self.assertIsNone(zustimmung._messlauf_uebernehmbar(db, commit, "unittest", definition))
            self.assertEqual(messlauf._schlussmessung(db, self.zeile("ML-1")), {"nicht_schlussmessung": True})
        with kern.transaktion() as db:
            db.execute("UPDATE messlaeufe SET zustand = 'rot' WHERE id = 'ML-1'")
            self.assertEqual(diagnosepaket._messlaeufe(db, story), [])
            db.execute("UPDATE messlaeufe SET zustand = 'gruen', vergleich = '' WHERE id = 'ML-1'")
        with kern.lesen() as db:  # Gegenprobe: ohne `vergleich` zählt derselbe Lauf
            self.assertEqual(zustimmung._messlauf_uebernehmbar(db, commit, "unittest", definition), "ML-1")
            self.assertEqual(messlauf._schlussmessung(db, self.zeile("ML-1")), {})

    def test_vergleich_mac_misst_auf_dem_mac_auch_mit_schalter(self):
        self.container_an()
        story, _, _ = self.mit_baum()
        self.ok(self.vergleichen(story, "mac"))
        with mock.patch.object(container_lauf, "messen") as container, mock.patch.object(prueflauf, "commit_pruefen", return_value=GRUEN) as mac:
            self.ok(messlauf.ausfuehren("ML-1"))
        container.assert_not_called()
        mac.assert_called_once()
        self.assertEqual(self.zeile("ML-1")["image_digest"], "")

    def test_vergleich_container_misst_im_container(self):
        self.container_an()
        story, _, commit = self.mit_baum()
        self.ok(self.vergleichen(story, "container"))
        antwort = {"ergebnis": "gruen", "grund": "", "ausgabe": "OK", "image_digest": DIGEST,
                   "rueckmeldung": {"commit": commit, "image_digest": DIGEST, "rechner": "firmen-mac", "gestartet": "2026-12-07T08:00:00+00:00", "gewartet_ms": 5}}

        def messen(modell, commit, befehl, zeitlimit, exportieren, belegen, beginn=None, **kw):
            beginn(5, "2026-12-07T08:00:00+00:00")
            return antwort

        with mock.patch.object(container_lauf, "messen", side_effect=messen), mock.patch.object(prueflauf, "commit_pruefen") as mac:
            self.ok(messlauf.ausfuehren("ML-1"))
        mac.assert_not_called()
        zeile = self.zeile("ML-1")
        self.assertEqual((zeile["zustand"], zeile["vergleich"], zeile["image_digest"]), ("gruen", "container", DIGEST))

    def test_vergleich_container_bei_schalter_aus_im_container_normaler_lauf_weiter_auf_dem_mac(self):
        story, _, commit = self.mit_baum()
        self.image_pinnen()
        self.schalter_aus()
        vergleich = self.ok(self.vergleichen(story, "container"))["id"]
        zeile = self.container_ende(vergleich, commit)
        self.assertEqual((zeile["zustand"], zeile["vergleich"], zeile["image_digest"], zeile["commit_hash"]), ("gruen", "container", DIGEST, commit))
        m = kern.modell()
        definition = prueflauf.pruefungen(m)["unittest"]
        self.assertEqual(zeile["umfeld"], messlauf._umfeld(definition, messlauf.image_stand(m, vergleich="container")))
        self.assertNotEqual(zeile["umfeld"], messlauf._umfeld(definition), "das Image steht im Umfeld, auch ohne Schalter")
        with kern.lesen() as db:  # der grüne Container-Vergleich zählt nirgends
            self.assertEqual((messlauf._voll_gemessen(db, "organisation", commit, "unittest"),
                              zustimmung._messlauf_uebernehmbar(db, commit, "unittest", zeile["definition"]),
                              messlauf._schon(db, "organisation", commit, "unittest")), (None, None, None))
        normal = self.ok(self.anfordern("a1-autor-1", story, "unittest"))["id"]
        with mock.patch.object(container_lauf, "messen") as container, mock.patch.object(prueflauf, "commit_pruefen", return_value=GRUEN) as mac:
            self.ok(messlauf.ausfuehren(normal))
        container.assert_not_called()
        mac.assert_called_once()
        self.assertEqual((self.zeile(normal)["image_digest"], self.zeile(normal)["vergleich"]), ("", ""))
        self.schalter_aus()

    def test_vergleich_container_ohne_digest_verweigert_und_faellt_nie_auf_den_mac_zurueck(self):
        story, _, _ = self.mit_baum()
        for digest in ("", "coase-messimage:3.14"):
            with self.subTest(digest=digest):
                self.image_pinnen(digest)
                self.nein(self.vergleichen(story, "container"), "messimage_ohne_digest")
        self.assertEqual(self.zeilen("messlaeufe"), [])
        self.image_pinnen()
        self.ok(self.vergleichen(story, "container"))
        self.image_pinnen("")  # der Digest fehlt erst bei der Ausführung
        with mock.patch.object(container_lauf, "messen") as container, mock.patch.object(prueflauf, "commit_pruefen") as mac:
            self.ok(messlauf.ausfuehren("ML-1"))
        container.assert_not_called()
        mac.assert_not_called()
        zeile = self.zeile("ML-1")
        self.assertEqual((zeile["zustand"], zeile["grund"], zeile["image_digest"]), ("fehler", "vergleich_container_nicht_moeglich", ""))

    def test_vergleich_container_ohne_gemessenen_digest_nie_gruen(self):
        story, _, commit = self.mit_baum()
        self.image_pinnen()
        kennung = self.ok(self.vergleichen(story, "container"))["id"]
        zeile = self.container_ende(kennung, commit, image_digest="")
        self.assertEqual((zeile["zustand"], zeile["grund"], zeile["image_digest"]), ("fehler", "vergleich_container_nicht_moeglich", ""))

    def test_regel_3_bei_schalter_aus(self):
        """089 Regel 3 im Stand von S-770, mit dem Container-Vergleich ohne Schalter."""
        story, ordner, _ = self.mit_baum()
        self.image_pinnen()
        normal = self.ok(self.anfordern("a1-autor-1", story, "unittest"))["id"]
        self.nein(self.vergleichen(story, "container"), "messlauf_offen")
        self.assertEqual(self.aktive(), [normal])
        self.beenden(normal)
        self.committen(ordner, {"mandates/a1.md": "# zweiter Stand\n"})
        vergleich = self.ok(self.vergleichen(story, "container"))["id"]
        neu = self.ok(self.anfordern("a1-autor-1", story, "unittest"))["id"]
        self.assertEqual(self.aktive(), [neu])
        self.assertEqual((self.zeile(vergleich)["zustand"], self.zeile(vergleich)["grund"]), ("fehler", "abgeloest"))
        self.schalter_aus()

    def test_vergleich_mit_commit_angabe_misst_genau_diesen_commit(self):
        story, ordner, alt = self.mit_baum()
        kopf = self.committen(ordner, {"mandates/a1.md": "# zweiter Stand\n"})
        self.image_pinnen()
        with mock.patch.object(messlauf, "_koepfe") as arbeitsbaum:
            mac = self.ok(self.vergleichen(story, "mac", commit=alt))["id"]
        arbeitsbaum.assert_not_called()
        self.assertEqual((self.zeile(mac)["commit_hash"], self.zeile(mac)["vergleich"]), (alt, "mac"))
        self.assertEqual(self.letzter("messlauf.angefordert")["daten"]["commit"], alt)
        self.nein(self.vergleichen(story, "container", commit=alt), "messlauf_offen")  # Regel 3 auch am genannten Commit
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=GRUEN) as messen:
            self.ok(messlauf.ausfuehren(mac))
        self.assertEqual(messen.call_args.args[2], alt)
        self.assertNotEqual(alt, kopf)
        container = self.ok(self.vergleichen(story, "container", commit=alt))["id"]
        self.assertEqual(self.container_ende(container, alt)["image_digest"], DIGEST)

    def test_commit_angabe_nur_voll_bekannt_und_nur_mit_vergleich(self):
        story, _, commit = self.mit_baum()
        for angabe in (commit[:12], "HEAD", "story/" + story, "-t", commit + "^"):
            with self.subTest(angabe=angabe):
                self.nein(self.vergleichen(story, "mac", commit=angabe), "vergleich_commit_ungueltig")
        baum = self.git(self.home / "produkte" / "organisation", "rev-parse", commit + "^{tree}")
        for angabe in ("0" * 40, baum):  # fehlt, oder kein Commit
            with self.subTest(angabe=angabe):
                self.nein(self.vergleichen(story, "mac", commit=angabe), "vergleich_commit_unbekannt")
        self.nein(self.vergleichen(story, "", commit=commit), "commit_nur_mit_vergleich")
        self.assertEqual(self.zeilen("messlaeufe"), [])

    def test_ungueltige_vergleiche_werden_verweigert(self):
        story, _, _ = self.mit_baum()
        self.nein(self.vergleichen(story, "linux"), "vergleich_ungueltig")
        self.nein(self.vergleichen(story, "mac", pruefung=""), "vergleich_ohne_pruefung")
        with self.als("unternehmensarchitekt"):
            self.nein(messlauf.messlauf_anfordern(story, "unittest", ["tests/x.py"], "mac"), "vergleich_ohne_auswahl")

    def aktive(self):
        return [z["id"] for z in self.zeilen("messlaeufe") if z["zustand"] in messlauf.OFFEN]

    def beenden(self, kennung):
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=GRUEN):
            self.ok(messlauf.ausfuehren(kennung))

    def test_offener_lauf_dann_vergleich_verweigert(self):
        story, _, _ = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        for zustand in messlauf.OFFEN:
            with self.subTest(zustand=zustand):
                with kern.transaktion() as db:
                    db.execute("UPDATE messlaeufe SET zustand = ? WHERE id = 'ML-1'", (zustand,))
                self.nein(self.vergleichen(story, "mac"), "messlauf_offen")
                self.assertEqual([(z["id"], z["zustand"]) for z in self.zeilen("messlaeufe")], [("ML-1", zustand)])

    def test_offene_teilmessung_einer_anderen_story_am_selben_commit_sperrt_den_vergleich(self):
        story, _, commit = self.mit_baum()
        self.offener_lauf(story, commit)
        with kern.transaktion() as db:
            db.execute("UPDATE messlaeufe SET story = 'S-999', auswahl = ?", ('["tests/test_x.py"]',))
        self.nein(self.vergleichen(story, "mac"), "messlauf_offen")
        self.assertEqual(len(self.zeilen("messlaeufe")), 1)

    def test_ohne_offenen_lauf_vergleich_angenommen_andere_pruefung_oder_anderer_commit_sperren_nicht(self):
        story, ordner, commit = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story, "org-bootstrap"))  # offen, aber andere Prüfung
        erster = self.ok(self.vergleichen(story, "mac"))["id"]
        self.assertEqual(self.zeile(erster)["zustand"], "angefordert")
        self.beenden(erster)
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        neu = self.committen(ordner, {"mandates/a1.md": "# zweiter Stand\n"})
        zweiter = self.ok(self.vergleichen(story, "mac"))["id"]  # der offene Lauf steht am alten Commit
        self.assertEqual(self.zeile(zweiter)["commit_hash"], neu)
        self.assertNotEqual(neu, commit)

    def test_offener_vergleichslauf_dann_normale_anforderung_kein_zweiter_aktiver_lauf(self):
        story, ordner, _ = self.mit_baum()
        for zustand in messlauf.OFFEN:
            with self.subTest(zustand=zustand):
                self.committen(ordner, {"mandates/a1.md": f"# {zustand}\n"})  # je Zustand ein neuer Stand
                vergleich = self.ok(self.vergleichen(story, "mac"))["id"]
                with kern.transaktion() as db:
                    db.execute("UPDATE messlaeufe SET zustand = ? WHERE id = ?", (zustand, vergleich))
                normal = self.ok(self.anfordern("a1-autor-1", story, "unittest"))["id"]
                self.assertEqual(self.aktive(), [normal])
                self.assertEqual((self.zeile(vergleich)["zustand"], self.zeile(vergleich)["grund"]), ("fehler", "abgeloest"))
                eintrag = self.letzter("messlauf.abgeloest")["daten"]
                self.assertEqual((eintrag["id"], eintrag["neu"], eintrag["zustand_vorher"]), (vergleich, normal, zustand))
                self.beenden(normal)

    def test_mac_und_container_eines_paars_nacheinander_nicht_gleichzeitig(self):
        self.container_an()
        story, _, _ = self.mit_baum()
        mac = self.ok(self.vergleichen(story, "mac"))["id"]
        self.nein(self.vergleichen(story, "container"), "messlauf_offen")
        self.assertEqual(self.aktive(), [mac])
        self.beenden(mac)
        container = self.ok(self.vergleichen(story, "container"))["id"]
        self.assertEqual(self.aktive(), [container])
        self.assertEqual(self.zeile(mac)["zustand"], "gruen")

    def test_offener_vergleichslauf_des_mac_rests_unterdrueckt_den_mac_rest_nicht(self):
        story, _, _ = self.mit_baum()
        vergleich = self.ok(self.vergleichen(story, "mac"))["id"]
        with kern.transaktion() as db:
            db.execute("UPDATE messlaeufe SET pruefung = ? WHERE id = ?", (messlauf.MAC_REST, vergleich))
            rest = messlauf._mac_rest_sichern(db, dict(db.execute("SELECT * FROM messlaeufe WHERE id = ?", (vergleich,)).fetchone()))
        self.assertIsNotNone(rest)
        self.assertEqual(self.aktive(), [rest])
        self.assertEqual(self.zeile(rest)["vergleich"], "")

    def test_schema_schritt_230_idempotent_und_bestand_leer(self):
        self.assertIn("230_messlauf_vergleich", [n for n, _ in kern.MIGRATIONEN])
        with kern.transaktion() as db:
            vorher = [tuple(z) for z in db.execute("PRAGMA table_info(messlaeufe)")]
            kern._schritt_messlauf_vergleich(db, set())
            self.assertEqual([tuple(z) for z in db.execute("PRAGMA table_info(messlaeufe)")], vorher)
        story, _, _ = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        self.assertEqual(self.zeile("ML-1")["vergleich"], "")


if __name__ == "__main__":
    unittest.main()
