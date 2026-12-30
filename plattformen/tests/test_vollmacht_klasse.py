"""S-665 (E7-f1, F-190): die Liste „weitreichend“ und das Feld `klasse` an `info.gruender.entscheidung`.

Entscheidung des Gründers 03.12.: Die Liste steht im eigenen obersten Schlüssel `vollmacht_weitreichend` von model/platforms.yaml, direkt nach dem Block
`vollmacht_architekt`. Der Block samt `fassung`, `vollmacht.FELDER` und `vollmacht.WIRKSAM` bleiben unverändert; den Schlüssel schützt
`vollmacht.STAND_SCHLUESSEL`.

k1: (a) `S665Liste`, (b) `S665Paare` über die Fälle in `FAELLE` (`S665Faelle`, `S665Stand`), (c) `S665Routine`, (d) `S665Werte`. Dazu die Form der Liste und
der Nachricht mit ihren Weigerungen (`S665Form`), die ungültige Liste (`S665Ungueltig`), der Schutz des Schlüssels (`S665Geschuetzt`) und der Nachweis, dass kein
Recht vergeben wird (`S665KeinRecht`). Am echten Block und an der echten Liste aus model/platforms.yaml."""
import inspect
import json
import unittest
from unittest import mock

import yaml

from hilfe import FirmaTest

import backlog
import controlling
import einspielen
import freigabe
import handlung_weg
import kern
import sicherung
import vollmacht
import test_einspielen  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal
import test_vollmacht_weg as weg_tests  # ebenso
import test_vollmacht_zeilen as zeilen  # ebenso
from test_einspielen import Launchd
from test_vollmacht_weg import RUECKNAHME, WURZEL, ZIEL

PLATFORMS = WURZEL / "model" / "platforms.yaml"
SCHLUESSEL = "vollmacht_weitreichend"
BUDGET = "plan_je_ziel_wochenbudget_oder_kosten_ueber_letztem_wert"
# k1 (a): der Standard der Vorgabe E7-f1, in der Reihenfolge der Antwort A2 des Auftraggebers.
STANDARD = (("ziel.abnehmen", "trotz"), ("verwerfen", "ziel_freigegeben"), ("einspielen", "immer"), ("update", "immer"),
            ("freigabe.erteilen", "art:rahmen"), ("freigabe.erteilen", "art:regel"), ("budget", BUDGET))
# Die Fassung des Blocks vor der Story (umbau/alle): Der Block bleibt Zeichen für Zeichen (Entscheidung des Gründers 03.12.).
FASSUNG_VORHER = "2a4538b6a211192be50ca75695ae1d5b984da5d5216b9da7d6971cab807c411d"
TITEL = zeilen.FELDER  # die sechs Titel vor `klasse`
W, R = "klasse: weitreichend", "klasse: routine"


def platforms():
    return yaml.safe_load(PLATFORMS.read_text(encoding="utf-8"))


def liste_im_release():
    return platforms().get(SCHLUESSEL)


# k1 (b): (Handlung, Bedingung) -> der Fall (Klasse, Methode), in dem die Nachricht `klasse: weitreichend` trägt.
FAELLE = {
    ("ziel.abnehmen", "trotz"): ("S665Faelle", "test_s665_b_ziel_abnehmen_trotz"),
    ("verwerfen", "ziel_freigegeben"): ("S665Faelle", "test_s665_b_verwerfen_freigegebenes_ziel"),
    ("einspielen", "immer"): ("S665Stand", "test_s665_b_einspielen"),
    ("update", "immer"): ("S665Stand", "test_s665_b_update"),
    ("freigabe.erteilen", "art:rahmen"): ("S665Faelle", "test_s665_b_freigabe_rahmen"),
    ("freigabe.erteilen", "art:regel"): ("S665Faelle", "test_s665_b_freigabe_regel"),
    ("budget", BUDGET): ("S665Faelle", "test_s665_b_budget_kosten_ueber_dem_letzten_wert"),
}


class MitListe:
    """Die echte Liste im Modell der Test-Firma (das Testmodell aus `hilfe` hat keine) und Helfer für die letzte Nachricht. Vor eine Klasse mit `FirmaTest`."""

    def setUp(self):
        super().setUp()
        self.liste_setzen(liste_im_release())

    def liste_setzen(self, wert, entfernen=False):
        modell = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        bloecke = modell.setdefault("platforms", {})
        if entfernen:
            bloecke.pop(SCHLUESSEL, None)
        else:
            bloecke[SCHLUESSEL] = wert
        kern.modell_pfad().write_text(json.dumps(modell), encoding="utf-8")

    def nachricht_zeilen(self):
        return self.meldungen()[-1].split("\n")

    def klasse_zeile(self):
        return self.nachricht_zeilen()[len(TITEL)]

    def werte(self):
        return self.nachricht_zeilen()[len(TITEL) + 1:]

    def gemeldet(self, zeile, werte=None):
        """Die letzte Nachricht trägt `zeile` an der Stelle nach der Rücknahme und, mit `werte`, genau diese Zeilen danach; der Nachweis trägt die Klasse."""
        self.assertEqual(self.klasse_zeile(), zeile)
        if werte is not None:
            self.assertEqual(self.werte(), werte)
        eintrag = self.letzter("vollmacht.entscheidung")["daten"]
        self.assertEqual(eintrag["klasse"], zeile.split(": ", 1)[1])
        self.assertNotIn("klasse_grund", eintrag)

    def weitreichend_gemeldet(self, werte=None):
        self.gemeldet(W, werte)


class S665Basis(MitListe, zeilen.Basis):
    def antrag(self, art, gegenstand):
        with kern.transaktion() as db:
            return freigabe.antrag_einfuegen(db, art, gegenstand, "Probe", "warum", "risiko", "rollback", "nachweis", "stabs-agent")

    def erteilen(self, kennung):
        self.handeln("freigabe.erteilen", "freigabe", "erteilen", kennung)
        self.assertEqual(self.wert("SELECT status FROM freigaben WHERE id = ?", kennung), "erteilt")


class S665Liste(FirmaTest):
    """k1 (a)."""

    def test_s665_a_liste_ist_als_menge_der_standard(self):
        liste = liste_im_release()
        self.assertIsInstance(liste, list)
        self.assertEqual(len(liste), 7)
        self.assertEqual({(e["handlung"], e["bedingung"]) for e in liste}, set(STANDARD))
        self.assertEqual([(e["handlung"], e["bedingung"]) for e in liste], list(STANDARD))  # Reihenfolge wie Antwort A2
        self.assertEqual(vollmacht.weitreichend_pruefen(liste), list(STANDARD))  # die Plattform nimmt sie an

    def test_s665_a_fassung_passt_und_block_bleibt(self):
        daten = platforms()
        block = daten["vollmacht_architekt"]
        self.assertEqual(block["fassung"], vollmacht.fassung_von(block))
        self.assertEqual(block["fassung"], FASSUNG_VORHER)
        self.assertEqual(vollmacht.aktive_fassung(block), FASSUNG_VORHER)
        self.assertEqual(set(block), set(vollmacht.FELDER))
        self.assertNotIn("weitreichend", block)
        self.assertEqual(vollmacht.FELDER, ("aktiv", "seit", "grundlage", "fassung", "ausnahmen"))
        namen = list(daten)
        self.assertEqual(namen[namen.index("vollmacht_architekt") + 1], SCHLUESSEL)  # direkt nach dem Block

    def test_s665_a_kommentar_nennt_den_schutz(self):
        """Der Kommentar über dem Schlüssel nennt die Wirkung von Ausnahme (a) über STAND_SCHLUESSEL."""
        zeilen_text = PLATFORMS.read_text(encoding="utf-8").splitlines()
        ort = zeilen_text.index(f"{SCHLUESSEL}:")
        kommentar = []
        for zeile in reversed(zeilen_text[:ort]):
            if not zeile.startswith("#"):
                break
            kommentar.insert(0, zeile)
        text = " ".join(kommentar)
        for teil in ("S-665", "Ausnahme (a)", "STAND_SCHLUESSEL", "nur der Gründer"):
            self.assertIn(teil, text)


class S665Paare(FirmaTest):
    """k1 (b): Der Test liest die Liste und scheitert, wenn für einen Eintrag kein Fall existiert, in dem die Nachricht `klasse: weitreichend` trägt."""

    def test_s665_b_jeder_eintrag_hat_einen_fall_mit_klasse_weitreichend(self):
        liste = liste_im_release()
        self.assertTrue(liste)
        for eintrag in liste:
            paar = (eintrag["handlung"], eintrag["bedingung"])
            with self.subTest(paar=paar):
                self.assertIn(paar, FAELLE)
                klasse, methode = FAELLE[paar]
                fall = getattr(globals()[klasse], methode, None)
                self.assertTrue(callable(fall))
                self.assertIn("self.weitreichend_gemeldet(", inspect.getsource(fall))  # der Fall prüft `klasse: weitreichend` in der Nachricht
        self.assertEqual(set(FAELLE), {(e["handlung"], e["bedingung"]) for e in liste})


class S665Faelle(S665Basis):
    """k1 (b): die Fälle der Liste mit echten Handlungen unter `--als architekt --vollmacht`."""

    def test_s665_b_ziel_abnehmen_trotz(self):
        ziel = self.ziel_bereit()
        with mock.patch.object(backlog, "_kinder_abgenommen"):  # die Arbeit unter dem Ziel ist nicht Gegenstand; alle anderen Prüfungen laufen
            self.handeln("ziel.abnehmen", "ziel", "abnehmen", ziel, "--trotz")
        self.weitreichend_gemeldet([])

    def test_s665_b_verwerfen_freigegebenes_ziel(self):
        ziel = self.ziel_bereit()
        self.handeln("verwerfen", "verwerfen", ziel)
        self.weitreichend_gemeldet([])

    def test_s665_b_freigabe_rahmen(self):
        self.erteilen(self.antrag("rahmen", {}))
        self.weitreichend_gemeldet([])

    def test_s665_b_freigabe_regel(self):
        self.erteilen(self.antrag("regel", {"regel": "Berichte sind kurz", "gilt_fuer": "alle"}))
        self.weitreichend_gemeldet([])

    def test_s665_b_budget_kosten_ueber_dem_letzten_wert(self):
        self.gruender(controlling.kosten_setzen_mensch, "posten", "fix", 100)
        self.handeln("kosten", "kosten", "posten", "fix", "150")
        self.weitreichend_gemeldet(["wert_alt: 100", "wert_neu: 150", "waehrung: EUR"])


class S665Stand(MitListe, zeilen.Echt, test_einspielen.EinspielenTest):
    """k1 (b): E16-09 am echten Git-Repo des Gerüsts, ein Stand, der nur Doku ändert (wie `test_vollmacht_zeilen.Stand`)."""
    doku_stand = zeilen.Stand.doku_stand

    def test_s665_b_einspielen(self):
        _, neu = self.doku_stand()
        with self.launchd(Launchd(True, [111])):
            self.handeln("einspielen", "einspielen", "--ref", neu)
        self.weitreichend_gemeldet([])

    def test_s665_b_update(self):
        _, neu = self.doku_stand()
        self.handeln("update", "update", "--ref", neu)
        self.weitreichend_gemeldet([])


class S665Routine(S665Basis):
    """k1 (c): Freigabe der Art kriterium und ein Budgetwert gleich oder unter dem zuletzt gültigen Wert sind Routine, darüber weitreichend."""

    def test_s665_c_freigabe_kriterium_ist_routine(self):
        kennung = self.antrag("kriterium", {"antrag": "KA-1"})
        # Die neue Version des Kriteriums ist nicht Gegenstand; Weg, Bindung, Ausnahmen, Erteilung und Nachricht laufen echt.
        with mock.patch.object(backlog, "kriterium_freigabe_wirken", return_value={"antrag": "KA-1", "version": 2}):
            self.erteilen(kennung)
        self.gemeldet(R, [])

    def test_s665_c_freigabe_anderer_art_ist_routine(self):
        self.erteilen(self.antrag("architekt", {"auftrag": "Die Doku prüfen"}))
        self.gemeldet(R, [])

    def test_s665_c_budget_gleich_dem_letzten_wert_ist_routine(self):
        self.gruender(controlling.kosten_setzen_mensch, "posten", "fix", 100)
        self.handeln("kosten", "kosten", "posten", "fix", "100")
        self.gemeldet(R, ["wert_alt: 100", "wert_neu: 100", "waehrung: EUR"])

    def test_s665_c_budget_unter_dem_letzten_wert_ist_routine(self):
        self.gruender(controlling.kosten_setzen_mensch, "posten", "fix", 100)
        self.handeln("kosten", "kosten", "posten", "fix", "80")
        self.gemeldet(R, ["wert_alt: 100", "wert_neu: 80", "waehrung: EUR"])

    def test_s665_c_budget_ueber_dem_letzten_wert_ist_weitreichend_je_groesse(self):
        """Kosten (oben in `S665Faelle`), Wochenbudget je Einheit in USD und Plan je Ziel."""
        self.gruender(controlling.wochenbudget_setzen_mensch, "A", 10)
        self.handeln("wochenbudget.setzen", "wochenbudget", "setzen", "A", "20")
        self.weitreichend_gemeldet(["wert_alt: 10", "wert_neu: 20", "waehrung: USD"])
        ziel = self.ziel_bereit()
        self.gruender(controlling.plan_setzen_mensch, "ziel", ziel, "betrieb", 1000)
        self.handeln("plan", "plan", "ziel", ziel, "betrieb", "1500")
        self.weitreichend_gemeldet(["wert_alt: 1000", "wert_neu: 1500", "waehrung: EUR"])

    def test_s665_c_plan_einer_anderen_ebene_ist_routine(self):
        """Antwort A5: Gezählt wird der Plan je Ziel; ein Plan der Einheit ist auch darüber Routine."""
        self.gruender(controlling.plan_setzen_mensch, "einheit", "A", "betrieb", 100)
        self.handeln("plan", "plan", "einheit", "A", "betrieb", "200")
        self.gemeldet(R, ["wert_alt: 100", "wert_neu: 200", "waehrung: EUR"])

    def test_s665_c_die_liste_ist_die_einzige_quelle(self):
        """Ohne den Eintrag `budget` in der Liste ist dieselbe Erhöhung Routine, mit ihm weitreichend; gelesen im Moment der Handlung."""
        self.gruender(controlling.kosten_setzen_mensch, "posten", "fix", 100)
        self.liste_setzen([e for e in liste_im_release() if e["handlung"] != "budget"])
        self.handeln("kosten", "kosten", "posten", "fix", "150")
        self.gemeldet(R)
        self.liste_setzen(liste_im_release())
        self.handeln("kosten", "kosten", "posten", "fix", "160")
        self.weitreichend_gemeldet(["wert_alt: 150", "wert_neu: 160", "waehrung: EUR"])


class S665Werte(S665Basis):
    """k1 (d)."""

    def test_s665_d_budget_von_40_auf_50_eur(self):
        self.gruender(controlling.plan_setzen_mensch, "einheit", "A", "betrieb", 40)
        self.handeln("plan", "plan", "einheit", "A", "betrieb", "50")
        self.assertEqual(self.werte(), ["wert_alt: 40", "wert_neu: 50", "waehrung: EUR"])
        self.assertEqual(self.nachricht_zeilen()[-3:], ["wert_alt: 40", "wert_neu: 50", "waehrung: EUR"])

    def test_s665_d_ohne_budgetwert_keine_der_drei_zeilen(self):
        self.handeln("ziel.anlegen", *ZIEL)
        self.assertEqual([z.split(":", 1)[0] for z in self.nachricht_zeilen()], [*TITEL, "klasse"])
        for feld in vollmacht.BUDGET_FELDER:
            self.assertFalse(any(z.startswith(f"{feld}:") for z in self.nachricht_zeilen()), feld)
        self.gemeldet(R, [])


FELDER = {"handlung": "plan", "gegenstand": "plan einheit A betrieb", "ziel": "A", "wozu": "Warum", "danach": "Fertig.", "ruecknahme": "nicht rücknehmbar",
          "klasse": "routine"}


class S665Form(FirmaTest):
    """Die Prüfung der Liste (fail-closed) und der Nachricht, je Weigerung ein Fall; die Regel `klasse` je Eintrag."""

    def abgelehnt(self, grund, aufruf, *argumente):
        with self.assertRaises(kern.Verweigert) as fehler:
            aufruf(*argumente)
        self.assertEqual(fehler.exception.grund, grund, argumente)

    def test_s665_klasse_je_eintrag_und_merkmal(self):
        paare = vollmacht.weitreichend_pruefen([{"handlung": h, "bedingung": b} for h, b in STANDARD])

        def budget(groesse, alt, neu):
            return {"budget": [{"groesse": list(groesse), "alt": alt, "neu": neu, "waehrung": "EUR"}]}
        faelle = [("ziel.abnehmen", {"trotz": True}, "weitreichend"), ("ziel.abnehmen", {}, "routine"),
                  ("verwerfen", {"ziel_freigegeben": True}, "weitreichend"), ("verwerfen", {}, "routine"),
                  ("einspielen", {}, "weitreichend"), ("update", {}, "weitreichend"),
                  ("freigabe.erteilen", {"art": "rahmen"}, "weitreichend"), ("freigabe.erteilen", {"art": "regel"}, "weitreichend"),
                  ("freigabe.erteilen", {"art": "kriterium"}, "routine"), ("freigabe.erteilen", {"art": "ziel"}, "routine"),
                  ("kosten", budget(("kosten", "p"), 40, 50), "weitreichend"), ("kosten", budget(("kosten", "p"), 50, 50), "routine"),
                  ("kosten", budget(("kosten", "p"), 50, 40), "routine"), ("wochenbudget.setzen", budget(("wochenbudget", "A"), 10, 20), "weitreichend"),
                  ("plan", budget(("plan", "ziel", "Z-1", "betrieb"), 0, 1), "weitreichend"),
                  ("plan", budget(("plan", "einheit", "A", "betrieb"), 1, 2), "routine"),
                  ("freigabe.erteilen", {"art": "budget", **budget(("plan", "ziel", "Z-1", "betrieb"), 1, 2)}, "weitreichend"),
                  ("kosten", budget(("kosten", "p"), 40, "50"), "weitreichend"),  # kein Betrag: fail-closed
                  ("ziel.anlegen", {}, "routine"), ("aussen.beginnen", {}, "routine")]
        for handlung, merkmale, erwartet in faelle:
            with self.subTest(handlung=handlung, merkmale=merkmale):
                self.assertEqual(vollmacht.klasse(handlung, merkmale, paare), erwartet)
        self.assertEqual(vollmacht.klasse("ziel.anlegen", {}, None), "weitreichend")  # ungültige Liste
        self.assertEqual(vollmacht.KLASSEN, ("weitreichend", "routine"))

    def test_s665_liste_ungueltig_verweigert(self):
        gut = {"handlung": "update", "bedingung": "immer"}
        faelle = {"fehlt": None, "verzeichnis": {}, "leer": [], "text": "update", "kein_eintrag": ["update"], "ohne_bedingung": [{"handlung": "update"}],
                  "zusatzfeld": [{**gut, "mehr": 1}], "leerer_text": [{**gut, "handlung": " "}], "keine_zeichenkette": [{**gut, "bedingung": 1}],
                  "doppelt": [gut, dict(gut)], "unbekannte_bedingung": [{**gut, "bedingung": "manchmal"}],
                  "bedingung_an_fremder_handlung": [{"handlung": "ziel.anlegen", "bedingung": "trotz"}],
                  "immer_ohne_cli": [{"handlung": "verwerfen", "bedingung": "immer"}], "art_unbekannt": [{"handlung": "freigabe.erteilen", "bedingung": "art:gibtsnicht"}],
                  "art_an_anderer_handlung": [{"handlung": "update", "bedingung": "art:rahmen"}], "budget_immer": [{"handlung": "budget", "bedingung": "immer"}]}
        for name, liste in faelle.items():
            with self.subTest(fall=name):
                self.abgelehnt("weitreichend_ungueltig", vollmacht.weitreichend_pruefen, liste)

    def test_s665_liste_aus_dem_modell_fehlt_oder_gilt(self):
        self.abgelehnt("weitreichend_ungueltig", vollmacht.weitreichend)  # das Testmodell hat den Schlüssel nicht
        MitListe.liste_setzen(self, liste_im_release())
        self.assertEqual(vollmacht.weitreichend(), list(STANDARD))

    def test_s665_nachricht_klasse_und_werte(self):
        self.assertEqual(vollmacht.nachricht_text(FELDER).split("\n")[-1], "klasse: routine")
        self.assertEqual(vollmacht.nachricht_text({**FELDER, "klasse": "weitreichend"}).split("\n")[-1], "klasse: weitreichend")
        text = vollmacht.nachricht_text({**FELDER, "wert_alt": 40.0, "wert_neu": 50, "waehrung": "EUR"})
        self.assertEqual(text.split("\n")[-4:], ["klasse: routine", "wert_alt: 40", "wert_neu: 50", "waehrung: EUR"])
        text = vollmacht.nachricht_text({**FELDER, "wert_alt": 0, "wert_neu": 40.5, "waehrung": "USD"})
        self.assertEqual(text.split("\n")[-3:], ["wert_alt: 0", "wert_neu: 40.5", "waehrung: USD"])

    def test_s665_nachricht_weigerungen(self):
        ohne = {k: v for k, v in FELDER.items() if k != "klasse"}
        werte = {"wert_alt": 40, "wert_neu": 50, "waehrung": "EUR"}
        faelle = [("klasse_unbekannt", {**FELDER, "klasse": "rechte"}), ("klasse_unbekannt", {**FELDER, "klasse": "Routine"}),
                  ("pflichtfeld_leer:klasse", ohne), ("pflichtfeld_leer:klasse", {**FELDER, "klasse": " "}),
                  ("pflichtfeld_platzhalter:klasse", {**FELDER, "klasse": "TODO"}),
                  ("pflichtfeld_leer:wert_neu", {**FELDER, "wert_alt": 40}), ("pflichtfeld_leer:waehrung", {**FELDER, "wert_alt": 40, "wert_neu": 50}),
                  ("pflichtfeld_leer:wert_alt", {**FELDER, "waehrung": "EUR"}), ("waehrung_unbekannt", {**FELDER, **werte, "waehrung": "CHF"}),
                  ("budget_wert_ungueltig", {**FELDER, **werte, "wert_neu": -1}), ("budget_wert_ungueltig", {**FELDER, **werte, "wert_alt": "40"}),
                  ("budget_wert_ungueltig", {**FELDER, **werte, "wert_neu": True}), ("budget_wert_ungueltig", {**FELDER, **werte, "wert_alt": float("nan")}),
                  ("nachricht_feld_unbekannt", {**FELDER, "wert_mitte": 1})]
        for grund, felder in faelle:
            with self.subTest(grund=grund, felder=sorted(felder.items(), key=str)):
                self.abgelehnt(grund, vollmacht.nachricht_text, felder)

    def test_s665_merken_ohne_vollmacht_wirkungslos(self):
        with self.als(None):
            self.assertIsNone(vollmacht.auftrag())
            self.assertIsNone(vollmacht.merken(trotz=True))
            self.assertIsNone(vollmacht.budget_merken(("kosten", "p"), 1, 2, "EUR"))
            self.assertIsNone((kern.kontext_oder_none() or {}).get("meldung"))


class S665Ungueltig(S665Basis):
    """Fehlt die Liste oder ist sie ungültig, ist jede Handlung weitreichend (nie still Routine); die Handlung selbst ändert sich nicht."""

    def test_s665_ohne_liste_weitreichend_mit_grund(self):
        self.liste_setzen(None, entfernen=True)
        self.handeln("ziel.anlegen", *ZIEL)
        self.assertEqual(self.klasse_zeile(), W)
        self.assertEqual(self.letzter("vollmacht.entscheidung")["daten"]["klasse_grund"], "weitreichend_ungueltig")

    def test_s665_ungueltige_liste_weitreichend_mit_grund(self):
        self.gruender(controlling.kosten_setzen_mensch, "posten", "fix", 100)
        self.liste_setzen([*liste_im_release(), {"handlung": "update", "bedingung": "immer"}])  # doppelt
        self.handeln("kosten", "kosten", "posten", "fix", "80")  # sonst Routine
        self.assertEqual(self.klasse_zeile(), W)
        self.assertEqual(self.werte(), ["wert_alt: 100", "wert_neu: 80", "waehrung: EUR"])
        self.assertEqual(self.letzter("vollmacht.entscheidung")["daten"]["klasse_grund"], "weitreichend_ungueltig")


class S665Geschuetzt(weg_tests.EinspielGeruest):
    """Entscheidung des Gründers 03.12.: `vollmacht_weitreichend` steht in STAND_SCHLUESSEL. Ein Stand mit geänderter Liste wird unter Vollmacht verweigert,
    ohne Vollmacht nicht."""
    DATEI = "model/platforms.yaml"
    ZEILE = "  - {handlung: update, bedingung: immer}\n"

    def alter_stand(self, text):
        self.git("checkout", "-q", "--detach", self.alt)
        self.schreiben(self.DATEI, text)
        self.alt = self.commit()
        return text

    def test_s665_geaenderte_liste_unter_vollmacht_verweigert(self):
        self.assertIn(SCHLUESSEL, vollmacht.STAND_SCHLUESSEL)
        echt = self.alter_stand(PLATFORMS.read_text(encoding="utf-8"))
        self.assertIn(self.ZEILE, echt)
        for fall, neu in (("geaendert", echt.replace(self.ZEILE, "", 1)), ("entfernt", weg_tests.ohne_block(echt, SCHLUESSEL)),
                          ("erweitert", echt.replace(self.ZEILE, self.ZEILE + "  - {handlung: kosten, bedingung: immer}\n", 1))):
            with self.subTest(fall=fall):
                alt_bloecke, neu_bloecke = vollmacht.oberste_bloecke(echt), vollmacht.oberste_bloecke(neu)
                self.assertEqual({k for k in set(alt_bloecke) | set(neu_bloecke) if alt_bloecke.get(k) != neu_bloecke.get(k)}, {SCHLUESSEL})
                daten = []
                self.assertEqual(self.grund({self.DATEI: neu}, daten), "vollmacht_schluessel_geschuetzt")
                self.assertEqual(daten, [{"datei": self.DATEI, "schluessel": SCHLUESSEL, "bleibt_beim": "gruender"}] * 2)
        self.assertEqual(self.grund({self.DATEI: echt}), "")  # Gegenprobe: unverändert erlaubt

    def test_s665_geaenderte_liste_ohne_vollmacht_erlaubt(self):
        self.assertIn(SCHLUESSEL, vollmacht.STAND_SCHLUESSEL)
        echt = self.alter_stand(PLATFORMS.read_text(encoding="utf-8"))
        neu_text = echt.replace(self.ZEILE, "", 1)
        neu = self.neuer_stand({self.DATEI: neu_text})
        self.assertIsNone(vollmacht.auftrag())
        with mock.patch.object(kern, "geruest", return_value=self.repo):
            self.assertIsNone(einspielen.vollmacht_stand_pruefen(neu))
            self.assertIsNone(sicherung._vollmacht_pruefen(self.alt, neu))
        self.assertIsNone(vollmacht.einspielen_pruefen(lambda p: echt, lambda p: neu_text, [self.DATEI]))


class S665KeinRecht(S665Basis):
    """Antwort A7, ohne Teilaussage: Die Liste vergibt kein Recht. `WIRKSAM`, `AUSNAHME_HANDLUNGEN` und die Ausgänge von `weg` je Handlung von E-16 sind mit
    gültiger, fehlender und leerer Liste gleich; die Liste selbst ist geschützt."""

    def ausgaenge(self):
        handlungen = sorted({h for z in handlung_weg.E16 for h in (*z["cli"], *z["intern"])} | set(handlung_weg.FREIGABE_HANDLUNGEN) | {"verwerfen"})
        ergebnis = {}
        for handlung in handlungen:
            try:
                ergebnis[handlung] = ("DONE", json.dumps(vollmacht.weg(handlung, "Warum", RUECKNAHME), sort_keys=True))
            except kern.Verweigert as fehler:
                ergebnis[handlung] = ("REFUSED", fehler.grund)
        return ergebnis

    def test_s665_kein_recht_vergeben(self):
        self.assertIn(SCHLUESSEL, vollmacht.STAND_SCHLUESSEL)
        self.assertEqual(vollmacht.WIRKSAM, frozenset(("E16-01", "E16-02", "E16-04", "E16-05", "E16-06", "E16-07", "E16-08", "E16-09", "E16-10", "E16-11",
                                                       "E16-13", "E16-21")))  # E16-21: S-1745, nicht die Liste
        self.assertEqual(vollmacht.AUSNAHME_HANDLUNGEN, {"vollmacht.setzen": "a", "vollmacht.widerrufen": "a", "planung.go-vorab": "c", "aussen.beginnen.go": "c"})
        mit = self.ausgaenge()
        self.assertIn("DONE", {a for a, _ in mit.values()})
        self.assertIn("REFUSED", {a for a, _ in mit.values()})
        self.liste_setzen(None, entfernen=True)
        self.assertEqual(self.ausgaenge(), mit)
        self.liste_setzen([])
        self.assertEqual(self.ausgaenge(), mit)


# --- S-665 Nachbesserung (Befunde einer unabhängigen Prüfung) ------------------------------------------------------------------------------------------

FEHLT = object()  # die Liste fehlt im Modell
# Befund 1: die echten Handlungen je Zeile von E-16 aus test_vollmacht_zeilen, Positivfälle (DONE) und Negativfälle (REFUSED mit Grund).
FALL_KLASSEN = (zeilen.Freigaben, zeilen.Befehle, zeilen.Einstellen, zeilen.Stand, zeilen.NegativEcht)


def faelle_laufen(liste, klassen=FALL_KLASSEN, fehler_bei_ungueltig=False):
    """Führt die Fälle aus `klassen` je in eigener Test-Firma aus, die Liste `liste` (oder FEHLT) im Modell, das `kern.modell` liefert. Liefert
    ({Fall: "ok" oder Fehlertext}, [(Handlung, Liste, Klasse)] aus jedem Aufruf von `vollmacht.klasse`). `fehler_bei_ungueltig` ist die Gegenprobe zu Befund 1:
    Bei ungültiger Liste verweigert die Klasse, statt weitreichend zu liefern."""
    echt_modell, echt_klasse, aufrufe = kern.modell, vollmacht.klasse, []

    def modell(*argumente, **benannt):
        m = echt_modell(*argumente, **benannt)
        bloecke = m.setdefault("platforms", {})
        if liste is FEHLT:
            bloecke.pop(SCHLUESSEL, None)
        else:
            bloecke[SCHLUESSEL] = json.loads(json.dumps(liste))
        return m

    def klasse(handlung, merkmale, paare):
        if fehler_bei_ungueltig and paare is None:
            raise kern.Verweigert("weitreichend_ungueltig")
        ergebnis = echt_klasse(handlung, merkmale, paare)
        aufrufe.append((handlung, None if paare is None else [tuple(p) for p in paare], ergebnis))
        return ergebnis

    ausgaenge = {}
    with mock.patch.object(kern, "modell", modell), mock.patch.object(vollmacht, "klasse", klasse):
        for fall in klassen:
            for methode in unittest.TestLoader().getTestCaseNames(fall):
                ergebnis = unittest.TestResult()
                fall(methode).run(ergebnis)
                probleme = ergebnis.failures + ergebnis.errors
                ausgaenge[f"{fall.__name__}.{methode}"] = "ok" if ergebnis.wasSuccessful() and not ergebnis.skipped else (
                    probleme[0][1].strip().splitlines()[-1] if probleme else "skipped")
    return ausgaenge, aufrufe


class S665BefundKeinRecht(unittest.TestCase):
    """Befund 1 (test_vollmacht_klasse.py, `S665KeinRecht`): Der Nachweis „kein Recht vergeben“ verglich nur die Rückgaben von `weg`, die die Liste nie liest.
    Jetzt laufen die echten Handlungen je Zeile von E-16 (Positiv- und Negativfälle aus test_vollmacht_zeilen) mit gültiger, fehlender und leerer Liste: Kein
    DONE und kein REFUSED ändert sich, nur die Klasse. Die Gegenprobe zeigt, dass eine Verweigerung bei ungültiger Liste auffällt."""

    def test_s665_befund_1_kein_done_und_kein_refused_aendert_sich(self):
        gueltig, mit = faelle_laufen(liste_im_release())
        self.assertTrue(gueltig)
        self.assertEqual({f: a for f, a in gueltig.items() if a != "ok"}, {})
        for name, liste in (("fehlt", FEHLT), ("leer", [])):
            with self.subTest(liste=name):
                ausgaenge, aufrufe = faelle_laufen(liste)
                self.assertEqual(ausgaenge, gueltig)  # dieselben Fälle, jeder DONE bleibt DONE, jedes REFUSED bleibt dasselbe REFUSED
                self.assertEqual([h for h, _, _ in aufrufe], [h for h, _, _ in mit])  # dieselben Handlungen kamen bis zur Klasse
                self.assertEqual({(l, k) for _, l, k in aufrufe}, {(None, vollmacht.KLASSE_WEITREICHEND)})  # nur die Klasse ändert sich: fail-closed
        # Die gültige Liste kam wirklich an: Die Klassen unterscheiden sich je Handlung.
        self.assertEqual({tuple(l) for _, l, _ in mit}, {STANDARD})
        self.assertEqual({k for _, _, k in mit}, set(vollmacht.KLASSEN))
        self.assertIn(("ziel.anlegen", vollmacht.KLASSE_ROUTINE), {(h, k) for h, _, k in mit})
        self.assertIn(("update", vollmacht.KLASSE_WEITREICHEND), {(h, k) for h, _, k in mit})

    def test_s665_befund_1_gegenprobe_verweigern_bei_ungueltiger_liste_faellt_auf(self):
        """Das Szenario des Befunds: Verweigerte die Plattform bei ungültiger Liste, statt weitreichend zu melden, scheitern die echten Handlungen."""
        klassen = (zeilen.Befehle,)
        gut, _ = faelle_laufen([], klassen)
        falsch, _ = faelle_laufen([], klassen, fehler_bei_ungueltig=True)
        self.assertEqual({f: a for f, a in gut.items() if a != "ok"}, {})
        geaendert = {f for f in gut if falsch[f] != gut[f]}
        self.assertIn("Befehle.test_ziel_anlegen", geaendert)
        self.assertIn("Befehle.test_kosten", geaendert)


class S665BefundBudgetZeilen(S665Basis):
    """Befund 2 (test_vollmacht_zeilen.py, `Echt.zusagen`): Die Prüfung ließ die drei Budgetzeilen bei jeder Handlung zu. Jetzt verlangt sie sie genau bei
    einer Handlung, die einen Budgetwert setzt (Zeile E16-04), und verbietet sie sonst, mit Grund `budget_zeilen_je_handlung`."""

    EIN_WERT = {"groesse": ["kosten", "p"], "alt": 40, "neu": 50, "waehrung": "EUR"}

    def abgelehnt(self, handlung, *befehl):
        with self.assertRaises(AssertionError) as fehler:
            self.handeln(handlung, *befehl)
        self.assertIn(f"{zeilen.BUDGET_ZEILEN}: {handlung}", str(fehler.exception))

    def test_s665_befund_2_budgetzeilen_an_einer_handlung_ohne_budget_fallen_auf(self):
        self.handeln("ziel.anlegen", *ZIEL)  # Gegenprobe: ohne Fehler gilt die Zusage
        with mock.patch.object(vollmacht, "budget_anzeige", return_value=self.EIN_WERT):
            self.abgelehnt("ziel.anlegen", *ZIEL)
        self.assertEqual(self.werte()[-3:], ["wert_alt: 40", "wert_neu: 50", "waehrung: EUR"])  # die Nachricht trug sie wirklich

    def test_s665_befund_2_fehlende_budgetzeilen_an_einer_budgethandlung_fallen_auf(self):
        self.gruender(controlling.kosten_setzen_mensch, "posten", "fix", 100)
        with mock.patch.object(vollmacht, "budget_anzeige", return_value=None):
            self.abgelehnt("kosten", "kosten", "posten", "fix", "150")
        self.assertEqual(self.werte(), [])

    def test_s665_befund_2_regel_je_handlung_aus_e16_04(self):
        self.assertEqual(set(zeilen.BUDGET_ZEILE["cli"]), {"plan", "wochenbudget.setzen", "kosten"})
        self.assertEqual(set(zeilen.BUDGET_ZEILE["arten"]), {"budget", "kosten"})
        for handlung in sorted({h for z in handlung_weg.E16 for h in (*z["cli"], *z["intern"])} - set(zeilen.BUDGET_ZEILE["cli"])):
            with self.subTest(handlung=handlung):
                self.assertFalse(zeilen.budget_erwartet(handlung, []))
        erteilt = {"art": "freigabe.erteilen"}
        self.assertTrue(zeilen.budget_erwartet("freigabe.erteilen", [{**erteilt, "daten": {"art": "budget", "gegenstand": {"ebene": "ziel"}}}]))
        self.assertTrue(zeilen.budget_erwartet("freigabe.erteilen", [{**erteilt, "daten": {"art": "kosten", "gegenstand": {"posten": "p"}}}]))
        self.assertFalse(zeilen.budget_erwartet("freigabe.erteilen", [{**erteilt, "daten": {"art": "kosten", "gegenstand": {"eur_je_usd": 0.9}}}]))
        self.assertFalse(zeilen.budget_erwartet("freigabe.erteilen", [{**erteilt, "daten": {"art": "rahmen", "gegenstand": {}}}]))


class S665BefundWerte(S665Basis):
    """Befund 3 (vollmacht.py, `vor_nachweis`): Schreibt eine Handlung mehrere Budgetwerte, kommen `wert_alt`, `wert_neu` und `waehrung` aus dem Eintrag, der
    die Klasse weitreichend macht (`budget_anzeige`), nicht aus dem ersten."""

    def zwei_werte(self, routine_zuerst):
        """`kosten` unter Vollmacht von 100 auf 150 (weitreichend), dazu in derselben Handlung ein Plan der Einheit von 40 auf 30 (Routine)."""
        echt = controlling.kosten_schreiben

        def schreiben(db, *argumente):
            if routine_zuerst:
                controlling._budget_merken(("plan", "einheit", "A", "betrieb"), 40, 30)
            ergebnis = echt(db, *argumente)
            if not routine_zuerst:
                controlling._budget_merken(("plan", "einheit", "A", "betrieb"), 40, 30)
            return ergebnis
        self.gruender(controlling.kosten_setzen_mensch, "posten", "fix", 100)
        with mock.patch.object(controlling, "kosten_schreiben", schreiben):
            self.handeln("kosten", "kosten", "posten", "fix", "150")

    def test_s665_befund_3_werte_vom_weitreichenden_eintrag_auch_wenn_er_nicht_der_erste_ist(self):
        self.zwei_werte(routine_zuerst=True)
        self.weitreichend_gemeldet(["wert_alt: 100", "wert_neu: 150", "waehrung: EUR"])

    def test_s665_befund_3_werte_vom_weitreichenden_eintrag_als_erstem(self):
        self.zwei_werte(routine_zuerst=False)
        self.weitreichend_gemeldet(["wert_alt: 100", "wert_neu: 150", "waehrung: EUR"])

    def test_s665_befund_3_budget_anzeige(self):
        routine = {"groesse": ["plan", "einheit", "A", "betrieb"], "alt": 40, "neu": 30, "waehrung": "EUR"}
        ebene = {"groesse": ["plan", "einheit", "A", "betrieb"], "alt": 0, "neu": 100, "waehrung": "EUR"}  # höher, zählt aber nicht als Budget
        ziel = {"groesse": ["plan", "ziel", "Z-1", "betrieb"], "alt": 0, "neu": 100, "waehrung": "EUR"}
        self.assertIsNone(vollmacht.budget_anzeige([], vollmacht.KLASSE_WEITREICHEND))
        self.assertIs(vollmacht.budget_anzeige([routine, ebene, ziel], vollmacht.KLASSE_WEITREICHEND), ziel)
        self.assertIs(vollmacht.budget_anzeige([routine, ziel], vollmacht.KLASSE_ROUTINE), routine)
        self.assertIs(vollmacht.budget_anzeige([routine, ebene], vollmacht.KLASSE_WEITREICHEND), routine)  # weitreichend aus anderem Grund: der erste
