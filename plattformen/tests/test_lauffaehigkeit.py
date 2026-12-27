"""S-399 (Z-38 A-k27, Release-E1): Pflichttest „Eine laufende freigegebene Planung bleibt nach dem Einspielen lauffähig“.

Probefirma: eine frische Firma (FirmaTest) mit einer freigegebenen Planung und einer bereiten Story im aktiven Sprint. `./firma einspielen` läuft echt auf dem
kleinen Gerüst, nur launchctl, Prozessliste und `pruefen` sind Nähte (wie test_einspielen). Lauffähig heißt: Die Planung steht weiter auf freigegeben mit derselben
aktiven Etappe, die Story bleibt bereit und ziehbar im selben Sprint, ein T-UT zieht sie und gibt einen Bericht ab. Der Negativfall zeigt, dass die Messung anschlägt,
wenn das Einspielen die Planung anhält."""
import subprocess

from test_einspielen import EinspielenTest, Launchd, SystemdTest

import backlog
import kern
import planung


class Lauffaehigkeit(EinspielenTest):
    def setUp(self):
        super().setUp()
        self.story = self.story_bereit()
        self.planung = self.planung_von(self.story)["id"]
        self.vorher = self.zustand()

    def zustand(self):
        with kern.lesen() as db:
            eintrag = db.execute("SELECT status, sprint, claim_agent FROM eintraege WHERE id = ?", (self.story,)).fetchone()
        planung = self.planung_von(self.story)
        return {"planung": planung["status"], "etappe": planung["aktive_etappe"], "story": eintrag["status"], "sprint": eintrag["sprint"],
                "claim": eintrag["claim_agent"]}

    def maengel(self):
        """Was die laufende Planung anhält: leer heißt lauffähig. Ohne Wirkung auf die Story (kein ziehen)."""
        jetzt = self.zustand()
        maengel = [f"{feld}: {self.vorher[feld]} -> {jetzt[feld]}" for feld in self.vorher if jetzt[feld] != self.vorher[feld]]
        with kern.lesen() as db:
            ziehbar, grund = planung.ziehbar(db, db.execute("SELECT * FROM eintraege WHERE id = ?", (self.story,)).fetchone())
        if not ziehbar:
            maengel.append(f"nicht ziehbar: {grund}")
        return maengel

    def neuer_stand(self):
        alt = self.kopf()
        neu = self.erzeugen("import sys, pathlib\npathlib.Path(sys.argv[1], 'erzeugt.txt').write_text('e1')\n")
        subprocess.run(["git", "checkout", "-q", alt], cwd=self.home / "geruest", check=True)
        return neu

    def test_planung_ist_vor_dem_einspielen_lauffaehig(self):
        self.assertEqual(self.vorher["planung"], "freigegeben")
        self.assertEqual(self.vorher["story"], "bereit")
        self.assertEqual(self.maengel(), [])

    def test_laufende_freigegebene_planung_bleibt_nach_dem_einspielen_lauffaehig(self):
        neu = self.neuer_stand()
        with self.launchd(Launchd(True, [111])):
            daten = self.ok(self.einspielen(neu))
        self.assertEqual(daten["neu"], neu)
        self.assertEqual(self.maengel(), [], "Planung und Story unverändert")
        self.assertEqual(self.zustand(), self.vorher)
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(self.story))["fence"]
            self.ok(backlog.bericht_abgeben(self.story, fence, "nach dem Einspielen gezogen", ["beleg.txt"]))

    def test_ohne_laufenden_takt_bleibt_die_planung_lauffaehig(self):
        neu = self.neuer_stand()
        with self.launchd(Launchd(False)):
            self.ok(self.einspielen(neu))
        self.assertEqual(self.maengel(), [])

    def test_gescheitertes_einspielen_laesst_die_planung_lauffaehig(self):
        alt = self.kopf()
        schlecht = self.erzeugen("raise SystemExit(3)\n")
        subprocess.run(["git", "checkout", "-q", alt], cwd=self.home / "geruest", check=True)
        with self.launchd(Launchd(True, [111])):
            self.nein(self.einspielen(schlecht), "erzeugen_fehlgeschlagen")
        self.assertEqual(self.maengel(), [])

    def test_negativ_angehaltene_planung_wird_erkannt(self):
        """Der Test schlägt an, wenn das Einspielen die Planung anhält (hier: zurück in Phase C) oder die Story verstellt."""
        neu = self.neuer_stand()
        with self.launchd(Launchd(True, [111])):
            self.ok(self.einspielen(neu))
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET status = 'teams' WHERE id = ?", (self.planung,))
        maengel = self.maengel()
        self.assertTrue(any(m.startswith("planung:") for m in maengel), maengel)
        self.assertTrue(any(m.startswith("nicht ziehbar") for m in maengel), maengel)
        with self.als("a1-autor-1"):
            self.nein(backlog.ziehen(self.story), "planung_nicht_freigegeben")

    def test_negativ_verstellte_story_wird_erkannt(self):
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'entwurf' WHERE id = ?", (self.story,))
        self.assertTrue(any(m.startswith("story:") for m in self.maengel()))


class LauffaehigkeitSystemd(Lauffaehigkeit, SystemdTest):
    """U11a (Umzug WSL): dieselben sieben Fälle wie `Lauffaehigkeit`, mit `DienstSystemd` hinter der Naht `dienst` und dem Ersatz `Systemd` statt
    `Launchd` (SystemdTest.launchd). Die laufende freigegebene Planung bleibt auch nach einem Einspielen über systemctl --user lauffähig."""


if __name__ == "__main__":
    import unittest
    unittest.main()
