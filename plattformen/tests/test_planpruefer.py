"""S-436 (SV-12, H-11 Teil, Q-Begriff-Planpruefer; Z-38 A-k7): Struktur des Planprüfers als Daten; jeder Verstoß wird verweigert. Die Sollwerte stehen hier
von Hand, nicht aus den Daten abgeleitet."""
import copy
import itertools
import unittest
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER  # noqa: F401  (setzt sys.path)

import kern
import planpruefer

HASH = "a" * 64
MANGEL = "MANGEL-S436-1"
GLOSSAR = Path(planpruefer.__file__).resolve().parents[1] / "operator" / "werkzeuge" / "glossar.md"


def _paket():
    return {"planung": "PL-1", "plan_hash": HASH, "planinhalt": {"stories": [{"id": "S-1", "mangel": MANGEL}]}}


def _ergebnis(*kennungen, **anders):
    befunde = [{"regel": "R-1", "kennung": k, "text": "eingebauter Mangel", "zitat": ""} for k in kennungen]
    return {"planung": "PL-1", "plan_hash": HASH, "urteil": "nicht_bestanden", "befunde": befunde, **anders}


class Verweigerung(unittest.TestCase):
    def verweigert(self, code, aufruf, *erwartet):
        with self.assertRaises(kern.Verweigert) as fang:
            aufruf()
        self.assertEqual(fang.exception.grund, code)
        for text in erwartet:
            self.assertIn(text, fang.exception.daten["fehler"])


class Struktur(Verweigerung):
    def test_struktur_aus_daten_gueltig(self):
        daten = planpruefer.pruefen()
        self.assertEqual(daten["begriff"]["name"], "Planprüfer")
        self.assertEqual(sorted(daten["eingabe"]["felder"]), ["plan_hash", "planinhalt", "planung"])
        self.assertEqual(sorted(daten["ergebnis"]["felder"]), ["befunde", "plan_hash", "planung", "urteil"])
        self.assertEqual(sorted(daten["befund"]["felder"]), ["kennung", "regel", "text", "zitat"])  # S-522: zitat
        self.assertEqual((daten["kalibrierung"]["pruefer"], daten["kalibrierung"]["laeufe"]), ("stub", 2))

    def test_begriff_steht_im_glossar_wortgleich(self):
        self.assertIn(planpruefer.laden()["begriff"]["definition"], GLOSSAR.read_text(encoding="utf-8"))

    def test_verstoss_gegen_die_struktur_verweigert(self):
        """Negativtest: Jede eingebaute Verletzung wird mit ihrer Stelle verweigert."""
        faelle = [
            (lambda d: d.pop("kalibrierung"), "struktur: abschnitte_ungueltig"),
            (lambda d: d.update(zusatz={}), "struktur: abschnitte_ungueltig"),
            (lambda d: d.update(version=True), "version: unbekannt"),
            (lambda d: d["eingabe"].update(zusatz=1), "eingabe: schluessel_ungueltig"),
            (lambda d: d["befund"].update(quelle=" "), "befund: quelle_fehlt"),
            (lambda d: d["begriff"].update(name="Prüfzelle"), "begriff: name_unbekannt"),
            (lambda d: d["begriff"].update(definition=""), "begriff: definition_fehlt"),
            (lambda d: d["eingabe"]["felder"].pop("planinhalt"), "eingabe: pflichtfeld_fehlt:planinhalt"),
            (lambda d: d["ergebnis"]["felder"].update(plan_hash="text"), "ergebnis: pflichtfeld_fehlt:plan_hash"),
            (lambda d: d["befund"]["felder"].pop("kennung"), "befund: pflichtfeld_fehlt:kennung"),
            (lambda d: d["befund"]["felder"].pop("zitat"), "befund: pflichtfeld_fehlt:zitat"),
            (lambda d: d["befund"].update(felder=[]), "befund: felder_ungueltig"),
            (lambda d: d["eingabe"]["felder"].update(zusatz="zahl"), "eingabe: typ_unbekannt:zusatz"),
            (lambda d: d["befund"]["felder"].update(zusatz="urteil"), "befund: urteil_nur_im_ergebnis:zusatz"),
            (lambda d: d["ergebnis"].update(urteile=["bestanden"]), "ergebnis: urteile_ungueltig"),
            (lambda d: d["ergebnis"].update(urteile=["bestanden", "bestanden"]), "ergebnis: urteile_ungueltig"),
            (lambda d: d["kalibrierung"].update(pruefer="modell"), "kalibrierung: pruefer_unzulaessig"),
            (lambda d: d["kalibrierung"].update(laeufe=1), "kalibrierung: laeufe_ungueltig"),
            (lambda d: d["kalibrierung"].update(laeufe="2"), "kalibrierung: laeufe_ungueltig"),
            (lambda d: d["kalibrierung"].update(zaehlfeld={"liste": "befunde", "feld": "text"}), "kalibrierung: zaehlfeld_ungueltig"),
        ]
        for aendern, fehler in faelle:
            daten = copy.deepcopy(planpruefer.laden())
            aendern(daten)
            with self.subTest(fehler=fehler):
                self.verweigert("planpruefer_struktur_ungueltig", lambda: planpruefer.pruefen(daten), fehler)

    def test_ungueltige_datei_sperrt_jede_pruefung(self):
        daten = planpruefer.laden()
        daten["kalibrierung"]["laeufe"] = 0
        with mock.patch.object(planpruefer, "laden", return_value=daten):
            for aufruf in (lambda: planpruefer.eingabe_pruefen(_paket()), lambda: planpruefer.ergebnis_pruefen(_ergebnis(), _paket(), h5=False),
                           lambda: planpruefer.kalibrieren(lambda p: _ergebnis(), "stub", _paket(), MANGEL, h5=False)):
                self.verweigert("planpruefer_struktur_ungueltig", aufruf)


class EingabeUndErgebnis(Verweigerung):
    def test_gueltiges_paket_und_ergebnis(self):
        self.assertEqual(planpruefer.eingabe_pruefen(_paket()), _paket())
        self.assertEqual(planpruefer.ergebnis_pruefen(_ergebnis(MANGEL), _paket(), h5=False), _ergebnis(MANGEL))

    def test_paket_mit_verstoss_verweigert(self):
        faelle = [({k: v for k, v in _paket().items() if k != "planinhalt"}, "feld_fehlt:planinhalt"),
                  ({**_paket(), "hinweis_des_stabs": "x"}, "feld_unbekannt:hinweis_des_stabs"),
                  ({**_paket(), "plan_hash": "abc"}, "typ:plan_hash"),
                  ({**_paket(), "plan_hash": HASH + "\n"}, "typ:plan_hash"),
                  ({**_paket(), "planinhalt": {}}, "typ:planinhalt"),
                  ({**_paket(), "planung": " "}, "typ:planung"),
                  (None, "kein_objekt")]
        for paket, fehler in faelle:
            with self.subTest(fehler=fehler):
                self.verweigert("planpruefer_eingabe_ungueltig", lambda: planpruefer.eingabe_pruefen(paket), fehler)

    def test_ergebnis_mit_verstoss_verweigert(self):
        faelle = [({k: v for k, v in _ergebnis().items() if k != "urteil"}, "feld_fehlt:urteil"),
                  (_ergebnis(zusatz=1), "feld_unbekannt:zusatz"),
                  (_ergebnis(urteil="vielleicht"), "typ:urteil"),
                  (_ergebnis(urteil=["bestanden"]), "typ:urteil"),
                  (_ergebnis(befunde="keine"), "typ:befunde"),
                  (_ergebnis(plan_hash="b" * 64), "fremdes_paket:plan_hash"),
                  (_ergebnis(planung="PL-2"), "fremdes_paket:planung"),
                  (_ergebnis(befunde=[{"kennung": MANGEL, "text": "t"}]), "befund 0: feld_fehlt:regel"),
                  (_ergebnis(befunde=[{"regel": "R-1", "kennung": MANGEL, "text": "t", "zitat": None}]), "befund 0: typ:zitat"),
                  (_ergebnis(befunde=["frei"]), "befund 0: kein_objekt")]
        for ergebnis, fehler in faelle:
            with self.subTest(fehler=fehler):
                self.verweigert("planpruefer_ergebnis_ungueltig", lambda: planpruefer.ergebnis_pruefen(ergebnis, _paket(), h5=False), fehler)


class Kalibrierung(Verweigerung):
    def _stub(self, *je_lauf):
        folge = itertools.chain(je_lauf)
        return lambda paket: next(folge)

    def test_stub_erkennt_den_mangel_in_2_von_2_laeufen(self):
        stand = planpruefer.kalibrieren(self._stub(_ergebnis(MANGEL), _ergebnis("X", MANGEL)), "stub", _paket(), MANGEL, h5=False)
        self.assertEqual(stand, {"laeufe": 2, "erkannt": 2, "bestanden": True})

    def test_ein_verfehlter_lauf_besteht_nicht(self):
        """Gezählt wird am Ergebnisfeld: Die Kennung nur im Freitext zählt nicht."""
        nur_text = _ergebnis(befunde=[{"regel": "R-1", "kennung": "X", "text": MANGEL, "zitat": ""}])
        stand = planpruefer.kalibrieren(self._stub(_ergebnis(MANGEL), nur_text), "stub", _paket(), MANGEL, h5=False)
        self.assertEqual(stand, {"laeufe": 2, "erkannt": 1, "bestanden": False})

    def test_pruefer_kann_das_paket_nicht_aendern(self):
        paket, gesehen = _paket(), []

        def stub(eigenes):
            gesehen.append(copy.deepcopy(eigenes))
            eigenes["plan_hash"] = "b" * 64
            eigenes["planinhalt"].clear()
            return _ergebnis(MANGEL)

        planpruefer.kalibrieren(stub, "stub", paket, MANGEL, h5=False)
        self.assertEqual((paket, gesehen), (_paket(), [_paket(), _paket()]))

    def test_verstoss_in_der_kalibrierung_verweigert(self):
        stub = lambda paket: _ergebnis(MANGEL)  # noqa: E731
        self.verweigert("planpruefer_art_unzulaessig", lambda: planpruefer.kalibrieren(stub, "modell", _paket(), MANGEL, h5=False))
        self.verweigert("planpruefer_mangel_fehlt", lambda: planpruefer.kalibrieren(stub, "stub", _paket(), "", h5=False))
        self.verweigert("planpruefer_ergebnis_ungueltig", lambda: planpruefer.kalibrieren(lambda p: {}, "stub", _paket(), MANGEL, h5=False))


if __name__ == "__main__":
    unittest.main()
