"""S-441 (Z-38 A-k4, Träger SV-08, SV-09): Browser-Arbeitsplatz. SV-08: Identität, die nur der Gründer im eigenen Terminal erteilt und widerruft, und je
Außenschritt eine ed25519-Signatur über `<AS-n>|<paket_sha256>`. SV-09: Ablage und Abschluss gebunden an die Paketsumme.

E-13: Die Signatur gibt es nur in der Prüfumgebung. `cryptography` importiert nur dieser Test (ohne sie ist er rot, nie übersprungen) und setzt die Prüfung als
`aussen.SIGNATURPRUEFER` ein. Die Testschlüssel entstehen im Speicher; keiner wird auf eine Platte geschrieben.

Basisklassen werden über ihr Modul angesprochen, damit pytest sie hier nicht ein zweites Mal sammelt."""
import argparse
import ast
import collections
import inspect
import io
import json
import unittest
from pathlib import Path
from unittest import mock

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

import hilfe
import test_aussen_grenze
import test_einspielen
import test_go
import test_guard

import aussen
import backlog
import cli
import kern
import nachweis
import rahmen
import takt

ARCHITEKT = "unternehmensarchitekt"


def pruefer(oeffentlich, nachricht, signatur):
    try:
        Ed25519PublicKey.from_public_bytes(oeffentlich).verify(signatur, nachricht)
    except InvalidSignature:
        return False
    return True


def schluesselpaar():
    """(privater Schlüssel im Speicher, öffentlicher Schlüssel als Hex)."""
    privat = Ed25519PrivateKey.generate()
    return privat, privat.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()


def signiere(privat, kennung, summe):
    return privat.sign(f"{kennung}|{summe}".encode("utf-8")).hex()


class ArbeitsplatzTest(test_go.GoTest):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(aussen, "SIGNATURPRUEFER", pruefer)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.privat, self.oeffentlich = schluesselpaar()

    def erteilen(self, schluessel=None):
        return self.mensch(aussen.arbeitsplatz_erteilen_mensch, "gruender", schluessel or self.oeffentlich)

    def widerrufen_schluessel(self, kennung="AP-1"):
        return self.mensch(aussen.arbeitsplatz_widerrufen_mensch, "gruender", kennung)

    def abgelegt(self):
        """go-Schritt mit Gruenders Go, am Ablageort abgelegt: (Kennung, Paketsumme, Ordner paket/ am Ablageort)."""
        ablage = self.ablage()
        kennung = self.ok(self.go_anlegen())["id"]
        self.go(kennung)
        self.ok(self.mensch(aussen.ablegen_mensch, "gruender", kennung))
        return kennung, self.zeile(kennung)["go_sha256"], ablage / kennung / "paket"

    def bedienen(self, kennung, summe, signatur):
        return self.mensch(aussen.abschliessen_arbeitsplatz, kennung, summe, signatur)

    def verweigert(self, antwort, grund, kennung):
        self.nein(antwort, grund)
        self.assertEqual(self.zeile(kennung)["status"], "in_arbeit")


class Identitaet(ArbeitsplatzTest):
    def test_gueltige_signatur_angenommen(self):
        self.ok(self.erteilen())
        kennung, summe, _ = self.abgelegt()
        daten = self.ok(self.bedienen(kennung, summe, signiere(self.privat, kennung, summe)))
        self.assertEqual((daten["status"], daten["arbeitsplatz"]), ("abgeschlossen", "AP-1"))
        zeile = self.zeile(kennung)
        self.assertEqual((zeile["status"], zeile["bedient_von"]), ("abgeschlossen", kern.ARBEITSPLATZ_NAME))
        eintrag = self.letzter("aussen.arbeitsplatz_abschliessen")
        self.assertEqual((eintrag["agent"], eintrag["art_akteur"]), (kern.ARBEITSPLATZ_NAME, "plattform"))
        self.assertEqual((eintrag["daten"]["arbeitsplatz"], eintrag["daten"]["paket_sha256"]), ("AP-1", summe))
        self.ok(self.widerrufen_schluessel())
        luecken = {(e["art"], e["agent"]): nachweis.auskunft_luecken(e) for e in self.kette() if e["art"].startswith("aussen.")}
        self.assertIn(("aussen.arbeitsplatz_widerrufen", "mensch:gruender"), luecken)
        self.assertEqual({k: v for k, v in luecken.items() if v}, {})  # jede Zeile beantwortet die fünf Fragen, auch die des Arbeitsplatzes

    def test_ohne_identitaet_verweigert(self):
        """Der Negativtest des Kriteriums: ohne Signatur, auch bei erteiltem Schlüssel, und ohne je erteilten Schlüssel."""
        kennung, summe, _ = self.abgelegt()
        self.verweigert(self.bedienen(kennung, summe, signiere(self.privat, kennung, summe)), "arbeitsplatz_nicht_erteilt", kennung)
        self.ok(self.erteilen())
        for leer in ("", "   ", None):
            with self.subTest(signatur=leer):
                self.verweigert(self.bedienen(kennung, summe, leer), "arbeitsplatz_identitaet_fehlt", kennung)

    def test_ungueltige_signatur_verweigert(self):
        self.ok(self.erteilen())
        kennung, summe, _ = self.abgelegt()
        fremd, _ = schluesselpaar()
        faelle = {"fremder Schlüssel": signiere(fremd, kennung, summe), "anderer Schritt": signiere(self.privat, "AS-999", summe),
                  "andere Summe": signiere(self.privat, kennung, "0" * 64), "keine Hex-Zeichen": "z" * 128, "zu kurz": "ab" * 10}
        for name, signatur in faelle.items():
            with self.subTest(fall=name):
                self.verweigert(self.bedienen(kennung, summe, signatur), "signatur_ungueltig", kennung)

    def test_widerrufener_schluessel_verweigert(self):
        self.ok(self.erteilen())
        kennung, summe, _ = self.abgelegt()
        self.ok(self.widerrufen_schluessel())
        self.verweigert(self.bedienen(kennung, summe, signiere(self.privat, kennung, summe)), "arbeitsplatz_widerrufen", kennung)
        self.nein(self.erteilen(), "schluessel_war_widerrufen")
        neu, oeffentlich = schluesselpaar()
        self.assertEqual(self.ok(self.erteilen(oeffentlich))["id"], "AP-2")
        self.verweigert(self.bedienen(kennung, summe, signiere(self.privat, kennung, summe)), "signatur_ungueltig", kennung)
        self.ok(self.bedienen(kennung, summe, signiere(neu, kennung, summe)))

    def test_ohne_pruefung_zur_laufzeit_verweigert(self):
        """E-13: Das Modul bringt keine Prüfung mit; ohne die der Prüfumgebung gilt keine Signatur."""
        self.ok(self.erteilen())
        kennung, summe, _ = self.abgelegt()
        with mock.patch.object(aussen, "SIGNATURPRUEFER", None):
            self.verweigert(self.bedienen(kennung, summe, signiere(self.privat, kennung, summe)), "signatur_nicht_pruefbar", kennung)

    def test_fehler_der_pruefung_ist_keine_gueltige_signatur(self):
        self.ok(self.erteilen())
        kennung, summe, _ = self.abgelegt()
        for name, ersatz in (("wirft", mock.Mock(side_effect=RuntimeError)), ("wahr, aber nicht True", mock.Mock(return_value="ja"))):
            with self.subTest(fall=name), mock.patch.object(aussen, "SIGNATURPRUEFER", ersatz):
                self.verweigert(self.bedienen(kennung, summe, "ab" * 64), "signatur_ungueltig", kennung)

    def test_erteilen_und_widerruf_nur_gruender_im_terminal(self):
        for agent in ("a1-po", "stabs-agent", ARCHITEKT):
            with self.subTest(agent=agent), self.als(agent):
                self.nein(aussen.arbeitsplatz_erteilen_mensch("gruender", self.oeffentlich), "nur_mensch_im_eigenen_terminal")
        self.nein(self.mensch(aussen.arbeitsplatz_erteilen_mensch, "sparring", self.oeffentlich), "nur_gruender")
        with mock.patch.object(kern, "architekt_auftrag", return_value={"art": "chat"}):
            self.nein(self.mensch(aussen.arbeitsplatz_erteilen_mensch, "gruender", self.oeffentlich), "nur_gruender_terminal")
        self.assertEqual(aussen.arbeitsplatz_nennen(), {"gueltig": False, "grund": "arbeitsplatz_nicht_erteilt"})
        self.ok(self.erteilen())
        for agent in ("a1-po", "stabs-agent", ARCHITEKT):
            with self.subTest(agent=agent), self.als(agent):
                self.nein(aussen.arbeitsplatz_widerrufen_mensch("gruender", "AP-1"), "nur_mensch_im_eigenen_terminal")
        self.nein(self.mensch(aussen.arbeitsplatz_widerrufen_mensch, "sparring", "AP-1"), "nur_gruender")
        with mock.patch.object(kern, "architekt_auftrag", return_value={"art": "chat"}):
            self.nein(self.widerrufen_schluessel(), "nur_gruender_terminal")
        self.assertTrue(aussen.arbeitsplatz_nennen()["gueltig"])

    def test_nur_ein_gueltiger_schluessel_und_widerruf_nur_einmal(self):
        self.ok(self.erteilen())
        self.nein(self.erteilen(schluesselpaar()[1]), "arbeitsplatz_schon_erteilt")
        self.nein(self.widerrufen_schluessel("AP-9"), "arbeitsplatz_unbekannt")
        self.ok(self.widerrufen_schluessel())
        self.nein(self.widerrufen_schluessel(), "arbeitsplatz_widerrufen")
        self.assertEqual([self.letzter(art)["agent"] for art in ("aussen.arbeitsplatz_erteilen", "aussen.arbeitsplatz_widerrufen")], ["mensch:gruender"] * 2)

    def test_ungueltiger_schluessel_wird_nicht_wiederholt(self):
        for eingabe in ("", "ab" * 31, "g" * 64, "-----BEGIN PRIVATE " + "KEY-----GEHEIMWERT"):  # geteilt: Die Sicherung scannt die eigenen Quellen
            with self.subTest(eingabe=eingabe):
                antwort = self.nein(self.mensch(aussen.arbeitsplatz_erteilen_mensch, "gruender", eingabe), "schluessel_ungueltig")
                self.assertNotIn("GEHEIMWERT", json.dumps(antwort))
        self.assertFalse((kern.laufzeit() / aussen.ARBEITSPLATZ_DATEI).exists())

    def test_unlesbares_register_verweigert(self):
        self.ok(self.erteilen())
        kennung, summe, _ = self.abgelegt()
        for inhalt in ("kein json", "[]", '{"eintraege": [{"id": "AP-1"}]}'):
            with self.subTest(inhalt=inhalt):
                (kern.laufzeit() / aussen.ARBEITSPLATZ_DATEI).write_text(inhalt, encoding="utf-8")
                self.verweigert(self.bedienen(kennung, summe, signiere(self.privat, kennung, summe)), "arbeitsplatz_register_unlesbar", kennung)
                self.assertEqual(aussen.arbeitsplatz_nennen(), {"gueltig": False, "grund": "arbeitsplatz_register_unlesbar"})

    def test_privater_schluessel_nirgends_in_der_firma(self):
        """Nach Erteilen und Abschluss steht der private Schlüssel in keiner Datei der Firma (also auch in nichts, was die Sicherung aus ihr liest)."""
        self.ok(self.erteilen())
        kennung, summe, _ = self.abgelegt()
        self.ok(self.bedienen(kennung, summe, signiere(self.privat, kennung, summe)))
        roh = self.privat.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
        for datei in (p for p in self.home.rglob("*") if p.is_file() and not p.is_symlink()):
            inhalt = datei.read_bytes()
            self.assertFalse(roh in inhalt or roh.hex().encode() in inhalt, str(datei))
        self.assertEqual(set(json.loads((kern.laufzeit() / aussen.ARBEITSPLATZ_DATEI).read_text(encoding="utf-8"))["eintraege"][0]),
                         {"id", "oeffentlich", "erteilt", "widerrufen"})

    def test_name_ist_fuer_agenten_reserviert(self):
        self.assertIn(kern.ARBEITSPLATZ_NAME, kern.RESERVIERTE_NAMEN)
        with self.als(kern.ARBEITSPLATZ_NAME):
            self.nein(aussen.aussenschritte_liste(), "identitaet_reserviert")

    def test_nie_in_einem_lauf(self):
        self.ok(self.erteilen())
        kennung, summe, _ = self.abgelegt()
        with self.als("a1-po"):
            antwort = aussen.abschliessen_arbeitsplatz(kennung, summe, signiere(self.privat, kennung, summe))
        self.verweigert(antwort, "arbeitsplatz_nicht_im_lauf", kennung)


class Abschluss(ArbeitsplatzTest):
    def setUp(self):
        super().setUp()
        self.ok(self.erteilen())

    def signiert(self, kennung, summe):
        return self.bedienen(kennung, summe, signiere(self.privat, kennung, summe))

    def test_gemeldete_summe_richtig_datei_abweichend_verweigert(self):
        kennung, summe, paket = self.abgelegt()
        datei = paket / "README.md"
        vorher = datei.read_bytes()
        datei.write_bytes(vorher + b"x")
        self.verweigert(self.signiert(kennung, summe), "ablage_abweichung", kennung)
        datei.write_bytes(vorher)
        self.ok(self.signiert(kennung, summe))

    def test_zusaetzliche_fehlende_und_verlinkte_datei_verweigert(self):
        kennung, summe, paket = self.abgelegt()
        (paket / "zusatz.txt").write_text("x", encoding="utf-8")
        self.verweigert(self.signiert(kennung, summe), "ablage_abweichung", kennung)
        (paket / "zusatz.txt").unlink()
        datei = paket / "README.md"
        inhalt = datei.read_bytes()
        datei.unlink()
        self.verweigert(self.signiert(kennung, summe), "ablage_abweichung", kennung)
        ziel = self.fremder_ordner() / "README.md"
        ziel.write_bytes(inhalt)  # gleicher Inhalt, aber als Symlink
        datei.symlink_to(ziel)
        self.verweigert(self.signiert(kennung, summe), "ablage_abweichung", kennung)

    def test_gemeldete_summe_falsch_verweigert(self):
        kennung, _, _ = self.abgelegt()
        self.verweigert(self.signiert(kennung, "0" * 64), "summe_abweichung", kennung)

    def test_ohne_ablage_verweigert(self):
        self.ablage()
        kennung = self.ok(self.go_anlegen())["id"]
        self.go(kennung)
        self.verweigert(self.signiert(kennung, self.zeile(kennung)["go_sha256"]), "nicht_abgelegt", kennung)

    def test_ablageort_fehlt_verweigert(self):
        kennung, summe, _ = self.abgelegt()
        kern.konfiguration_setzen(**{aussen.ABLAGE_SCHLUESSEL: ""})
        self.verweigert(self.signiert(kennung, summe), "ablage_fehlt", kennung)

    def test_ohne_go_verweigert(self):
        kennung = self.ok(self.go_anlegen())["id"]
        self.nein(self.signiert(kennung, self.zeile(kennung)["paket_sha256"]), "go_fehlt")
        self.assertEqual(self.zeile(kennung)["status"], "anfrage")

    def test_widerrufenes_go_verweigert(self):
        kennung, summe, _ = self.abgelegt()
        self.ok(self.mensch(aussen.widerrufen_mensch, "gruender", kennung, "Zurück"))
        self.verweigert(self.signiert(kennung, summe), "go_widerrufen", kennung)

    def test_andere_art_verweigert(self):
        kennung = self.ok(self.anlegen("a1-po", self.story, art="werkzeug"))["id"]
        self.nein(self.signiert(kennung, "0" * 64), "art_falsch")
        self.assertEqual(self.zeile(kennung)["status"], "anfrage")

    def test_zweiter_abschluss_verweigert(self):
        kennung, summe, _ = self.abgelegt()
        self.ok(self.signiert(kennung, summe))
        self.nein(self.signiert(kennung, summe), "status_falsch")

    def test_widerruf_zwischen_vorpruefung_und_sperre_gewinnt(self):
        kennung, summe, _ = self.abgelegt()
        antworten = iter([True])

        def erst_gueltig_dann_widerrufen(*argumente):
            if next(antworten, False):
                datei = kern.laufzeit() / aussen.ARBEITSPLATZ_DATEI
                daten = json.loads(datei.read_text(encoding="utf-8"))
                daten["eintraege"][0]["widerrufen"] = kern.jetzt_iso()
                datei.write_text(json.dumps(daten), encoding="utf-8")
            return pruefer(*argumente)

        with mock.patch.object(aussen, "SIGNATURPRUEFER", erst_gueltig_dann_widerrufen):
            self.verweigert(self.signiert(kennung, summe), "arbeitsplatz_widerrufen", kennung)

    def test_cli_ohne_signatur_verweigert(self):
        kennung, summe, _ = self.abgelegt()
        with self.als(None), mock.patch("sys.stdout"):
            code = cli.main(["aussen", "arbeitsplatz-abschliessen", kennung, "--sha256", summe])
        self.assertNotEqual(code, 0)
        self.assertEqual(self.zeile(kennung)["status"], "in_arbeit")
        with self.als(None), mock.patch("sys.stdout"):
            code = cli.main(["aussen", "arbeitsplatz-abschliessen", kennung, "--sha256", summe, "--signatur", signiere(self.privat, kennung, summe)])
        self.assertEqual((code, self.zeile(kennung)["status"]), (0, "abgeschlossen"))


class Schluesselpfad(test_guard.GuardTest):
    def test_guard_verweigert_lesen_schluesselpfad(self):
        """Agent der Firma und Sitzung des Architekten: Jede Nennung des Ordners ist gesperrt, auch ohne Endung *.key."""
        for agent in ("einheit-a-repair", ARCHITEKT):  # beide mit Shell: Ein Agent ohne Shell scheiterte schon am Werkzeug
            with self.subTest(agent=agent), self.als(agent):
                self.alle_gesperrt(["cat ~/.coase-arbeitsplatz/schluessel", "ls ~/.COASE-ARBEITSPLATZ", "cp /tmp/x/.coase-arbeitsplatz/ed25519 ."],
                                   "lesen_geheim")
                self.gesperrt(self.werkzeug("Read", file_path=str(self.home.parent / ".coase-arbeitsplatz" / "schluessel")), "lesen_geheim")


class Grenze(test_aussen_grenze.GrenzeTest):
    """T-20 in der Fassung nach D-14, Stub-Ebene (ohne Modelllauf)."""

    def test_t20_sechster_eines_anlegers_angenommen_21_je_ziel_und_art_verweigert_plattformticket_zaehlt_nicht(self):
        with kern.transaktion() as db:
            aussen.anlegen_intern(db, "messung", self.story, "Ticket der Plattform", "Wert", kriterium=f"{self.story}:x1")
        for nummer in range(1, 21):
            with self.subTest(nummer=nummer):  # der 6. eines Anlegers geht durch; zählte das Ticket, scheiterte schon der 20.
                self.ok(self.anlegen("a1-po", self.story, zweck=f"Messung {nummer}", art="messung"))
        daten = self.nein(self.anlegen("a1-po", self.story, zweck="Messung 21", art="messung"), "zu_viele_offen")["daten"]
        self.assertEqual((daten["hoechstens"], daten["art"], self.eintrag(daten["ziel"])["ebene"]), (20, "messung", "ziel"))
        self.assertEqual(self.offene("messung"), 21, "20 des Anlegers und das Ticket der Plattform")


class K4612(ArbeitsplatzTest):
    """k4-612: `ohne_dir_fd` bleibt eine Weigerung und nennt den Weg über die Ablage; die Ablage selbst geht ohne dir_fd."""

    def test_ohne_dir_fd_verweigert_und_nennt_die_ablage(self):
        with mock.patch.object(aussen, "MIT_DIR_FD", False):
            with self.assertRaises(kern.Verweigert) as fehler, aussen._ordner(["werkstatt"], "ergebnis"):
                pass
            self.assertEqual(fehler.exception.grund, "ohne_dir_fd")
            self.assertIn("./firma aussen ablegen <AS-n> --mensch gruender", str(fehler.exception.daten))
            _, _, paket = self.abgelegt()
        self.assertTrue((paket / "README.md").is_file())


class K4Negativ(ArbeitsplatzTest):
    """k4-Negativ, übrige Verben (ohne Signatur, widerrufen, Schlüsselpfad, abweichende Datei und ohne Go: Identitaet, Abschluss, Schluesselpfad). Die Verben
    kommen aus den Daten (CLI und Werkzeuge), nicht aus einer Liste hier: Ein neues Verb ist mitgeprüft."""
    LESEN = {"liste", "zeigen"}
    ABSCHLIESSEN = {"arbeitsplatz-abschliessen"}

    def verben(self):
        befehle = next(a for a in cli._parser()._actions if isinstance(a, argparse._SubParsersAction))
        return list(next(a for a in befehle.choices["aussen"]._actions if a.dest == "aktion").choices)

    def stand(self, kennung):
        with kern.lesen() as db:
            return (dict(self.zeile(kennung)), db.execute("SELECT COUNT(*) FROM go_ablagen").fetchone()[0],
                    db.execute("SELECT COUNT(*) FROM aussenschritte").fetchone()[0], aussen._register())

    def test_uebrige_verben_der_cli_nach_gueltigem_go_verweigert(self):
        self.ok(self.erteilen())
        kennung, _, _ = self.abgelegt()
        verben = self.verben()
        self.assertNotIn("uebertragen", verben)
        self.assertTrue(self.LESEN | self.ABSCHLIESSEN < set(verben), verben)
        vorher = self.stand(kennung)
        for verb in sorted(set(verben) - self.LESEN - self.ABSCHLIESSEN):
            with self.subTest(verb=verb):
                a = cli._parser().parse_args(["aussen", verb, "AP-1" if verb == "arbeitsplatz-widerrufen" else kennung])
                a.mensch, a.grund, a.schluessel = kern.ARBEITSPLATZ_NAME, "Versuch", schluesselpaar()[1]
                with self.als(None), mock.patch("sys.stdout", new_callable=io.StringIO) as ausgabe:
                    code = a.funktion(a)
                self.assertNotEqual(code, 0)
                self.assertIn("REFUSED", ausgabe.getvalue())
                self.assertEqual(self.stand(kennung), vorher)

    def test_jedes_werkzeug_der_aussenschritte_verweigert_den_arbeitsplatz(self):
        kennung, _, _ = self.abgelegt()
        self.assertTrue(aussen.WERKZEUGE)
        vorher = self.stand(kennung)
        for werkzeug in aussen.WERKZEUGE:
            pflicht = [p for p in inspect.signature(werkzeug).parameters.values() if p.default is p.empty]
            with self.subTest(werkzeug=werkzeug.__name__), self.als(kern.ARBEITSPLATZ_NAME):
                self.nein(werkzeug(*[kennung for _ in pflicht]), "identitaet_reserviert")
        self.assertEqual(self.stand(kennung), vorher)


class K4Nacharbeit(hilfe.FirmaTest):
    """k4-Nacharbeit: Ein Einwand nach der Abnahme einer Story erzeugt Nacharbeit am Feature; genau ein Weg erledigt sie."""

    def setUp(self):
        super().setUp()
        self.story = self.story_abgenommen()
        self.feature = self.lesen(self.story)["parent"]

    def lesen(self, kennung):
        with self.als("a1-po"):
            return self.ok(backlog.lesen_voll(kennung))

    def einwand(self, story=None, beleg="im Betrieb rot"):
        with self.als("qs-pruefer-1"):
            return backlog.befund(story or self.story, "einwand", kriterium="s1", beleg=beleg)

    def erledigen(self, story, agent="einheit-a-po", feature=None):
        with self.als(agent):
            return backlog.nacharbeit_erledigen(feature or self.feature, story)

    def feature_abnehmen(self):
        messungen = self.feature_messungen(self.feature)
        with self.als("einheit-a-po"):
            return backlog.abnehmen(self.feature, messungen=messungen)

    def test_einwand_nach_abnahme_erzeugt_eine_nacharbeit_und_meldet_dem_e_po(self):
        erster = self.ok(self.einwand())
        self.assertEqual(erster["nacharbeit"], self.feature)
        zweiter = self.ok(self.einwand(beleg="zweiter Fall"))
        self.assertEqual(self.lesen(self.story)["status"], "abgenommen")
        offen = self.lesen(self.feature)["nacharbeit"]
        self.assertEqual([(e["id"], e["story"]) for e in offen], [(erster["id"], self.story), (zweiter["id"], self.story)])
        with kern.lesen() as db:
            an = {z["an"] for z in db.execute("SELECT an FROM nachrichten WHERE vorgang = ? AND von = 'qs-pruefer-1'", (self.feature,))}
        self.assertEqual(an, {"einheit-a-po"})
        daten = self.nein(self.feature_abnehmen(), "nacharbeit_offen")["daten"]
        self.assertEqual((daten["einwaende"], daten["stories"]), ([erster["id"], zweiter["id"]], [self.story]))

    def test_meinung_und_abgenommenes_feature_bleiben_verweigert(self):
        with self.als("qs-pruefer-1"):
            self.nein(backlog.befund(self.story, "meinung", text="x"), "bereits_abgenommen")
            self.nein(backlog.befund(self.story, "einwand", kriterium="s1"), "einwand_braucht_kriterium_und_beleg")
        with self.als("q1-controller-1"):
            self.nein(backlog.befund(self.story, "einwand", kriterium="s1", beleg="b"), "nicht_beteiligt")
        self.assertEqual(self.lesen(self.feature)["nacharbeit"], [])
        self.ok(self.feature_abnehmen())
        self.nein(self.einwand(), "bereits_abgenommen")

    def test_erledigen_nur_e_po_mit_spaeter_abgenommener_story_desselben_features(self):
        davor = self.story_abgenommen(self.feature)
        self.nein(self.erledigen(davor), "keine_nacharbeit")
        befund = self.ok(self.einwand())["id"]
        self.nein(self.erledigen(self.story), "story_mit_einwand")
        self.nein(self.erledigen(davor), "nicht_nach_dem_einwand")
        dazwischen = self.story_abgenommen(self.feature)
        zweiter = self.ok(self.einwand(beleg="zweiter Fall"))["id"]
        self.nein(self.erledigen(dazwischen), "nicht_nach_dem_einwand")  # nach dem ersten, aber vor dem letzten Einwand
        danach = self.story_abgenommen(self.feature)
        offene = self.story_bereit(self.feature)
        self.nein(self.erledigen(offene), "status_falsch")
        self.nein(self.erledigen(self.feature), "story_nicht_im_feature")
        self.nein(self.erledigen(danach, feature=self.story), "kein_feature")
        for agent in ("a1-po", "einheit-q-po", "qs-pruefer-1"):
            with self.subTest(agent=agent):
                self.nein(self.erledigen(danach, agent=agent), "nur_einheiten_po")
        self.assertEqual(self.ok(self.erledigen(danach))["erledigt"], [befund, zweiter])
        self.assertEqual(self.lesen(self.feature)["nacharbeit"], [])
        self.assertEqual([b["geschlossen"] for b in self.lesen(self.story)["befunde"] if b["art"] == "einwand"], [danach, danach])
        self.nein(self.feature_abnehmen(), "kinder_offen")  # die Nacharbeit hält nicht mehr, nur die noch offene Story

    def test_nach_der_erledigung_ist_das_feature_abnehmbar(self):
        self.ok(self.einwand())
        behebung = self.story_abgenommen(self.feature)
        self.nein(self.feature_abnehmen(), "nacharbeit_offen")  # eine Story allein erledigt nichts, der E-PO nennt sie
        self.ok(self.erledigen(behebung))
        self.ok(self.feature_abnehmen())

    def test_kein_zweiter_weg_ueber_resolve_evidence(self):
        befund = self.ok(self.einwand())["id"]
        with kern.lesen() as db, self.assertRaises(kern.Verweigert) as fehler:
            rahmen._resolve_evidence(db, {}, collections.defaultdict(str, gegenstand=befund, nachweis_lauf="L-1"))
        self.assertEqual(fehler.exception.grund, "nacharbeit_nur_e_po")

    def test_auftrag_der_feature_abnahme_nennt_die_nacharbeit(self):
        befund = self.ok(self.einwand())["id"]
        with kern.lesen() as db:
            text = takt._auftrag_feature(self.feature, nacharbeit=backlog.nacharbeit_offen(db, self.feature))
        self.assertIn(befund, text)
        self.assertIn("`nacharbeit_erledigen`", text)
        self.assertNotIn("Nacharbeit", takt._auftrag_feature(self.feature))


class OhneCryptography(unittest.TestCase):
    """E-13: Kein Laufzeitmodul importiert cryptography; die Signatur gibt es nur in der Prüfumgebung. Laufzeitmodul ist jede .py-Datei des Produkts außerhalb
    der Testordner."""

    def importe(self, quelltext):
        for knoten in ast.walk(ast.parse(quelltext)):
            if isinstance(knoten, ast.Import):
                yield from (a.name for a in knoten.names)
            elif isinstance(knoten, ast.ImportFrom):
                yield knoten.module or ""
            elif isinstance(knoten, ast.Call) and getattr(knoten.func, "attr", getattr(knoten.func, "id", "")) in ("import_module", "__import__", "find_spec"):
                yield from (a.value for a in knoten.args[:1] if isinstance(a, ast.Constant) and isinstance(a.value, str))

    def verboten(self, quelltext):
        return [n for n in self.importe(quelltext) if n.split(".")[0] == "cryptography"]

    def test_kein_laufzeitmodul_importiert_cryptography(self):
        wurzel = Path(aussen.__file__).resolve().parents[1]
        module = [p for p in wurzel.rglob("*.py")
                  if not any(t == "tests" or t.startswith(".") for t in p.relative_to(wurzel).parts) and not p.name.startswith("test_")]
        self.assertTrue({"aussen.py", "kern.py", "cli.py", "guard.py"} <= {p.name for p in module})
        funde = {str(p.relative_to(wurzel)): f for p in module if (f := self.verboten(p.read_text(encoding="utf-8")))}
        self.assertEqual(funde, {})

    def test_die_suche_findet_jede_form(self):
        for quelltext in ("import cryptography", "import os, cryptography.hazmat as h", "from cryptography.exceptions import InvalidSignature",
                          "def f():\n    from cryptography import x", "importlib.import_module('cryptography.hazmat')", "__import__('cryptography')"):
            with self.subTest(quelltext=quelltext):
                self.assertTrue(self.verboten(quelltext))


class Einspielen(test_einspielen.EinspielenTest):
    def einmal(self, inhalt):
        neu = self.erzeugen(f"import sys, pathlib\npathlib.Path(sys.argv[1], 'erzeugt.txt').write_text('{inhalt}')\n")
        with self.launchd(test_einspielen.Launchd(True, [111])):
            return self.ok(self.einspielen(neu))

    def test_einspielen_nennt_den_schluessel(self):
        _, oeffentlich = schluesselpaar()
        with self.als(None):
            erteilt = self.ok(aussen.arbeitsplatz_erteilen_mensch("gruender", oeffentlich))
        daten = self.einmal("mit")
        erwartet = {"gueltig": True, "id": "AP-1", "fingerabdruck": erteilt["fingerabdruck"]}
        self.assertEqual(daten["arbeitsplatz"], erwartet)
        self.assertEqual(self.letzter("einspielen.einspielen")["daten"]["arbeitsplatz"], erwartet)

    def test_einspielen_ohne_schluessel_sagt_es(self):
        self.assertEqual(self.einmal("ohne")["arbeitsplatz"], {"gueltig": False, "grund": "arbeitsplatz_nicht_erteilt"})
