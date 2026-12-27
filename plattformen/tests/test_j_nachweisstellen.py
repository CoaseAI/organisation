"""Nachweisstellen der Suite org-plattform (test_[a-j]*.py), die test_jz_abdeckung sonst nicht beobachtet:
- `planpruefung.b_setzen_mensch`, Kettentyp `planpruefer.b_setzen` (Nachbesserung S-483): B einer Zielfreigabe, nur der Gründer im eigenen Terminal.
- `werkzeugschritt._nach_fehlschlag`, Kettentyp `werkzeugschritt.git_richten` mit REFUSED (S-723, Nachbesserung, zweite Prüfung, Befund 4): Scheitert nach dem
  Git-Befehl der Nachweis, nimmt der Schritt das Auschecken zurück und hält den Fehlschlag mit den Feldern aus k12 fest.
- `guard._ausfuehren`, Kettentyp `guard.nachricht` (U17h, k3): die Zeile einer SendMessage aus der Stab-Sitzung, geschrieben nach dem Detailsatz.
Beide Wege laufen hier echt durch (keine Abdeckungsliste, keine Ausnahme). Die ausführlichen Fälle stehen in tests/test_s723_werkzeugschritte.py (Suite
org-plattform-2); diese Datei importiert sie nicht, damit org-plattform keine weiteren Testmodule aus [k-z] braucht (`suiten_pfade`)."""
import contextlib
import contextvars
import io
import json
import os
import uuid
from contextlib import contextmanager
from unittest import mock

from hilfe import FirmaTest
from test_prueflauf import PRODUKT, PrueflaufTest
import test_guard  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal (U17h)

import aussen
import backlog
import cli
import dauerauftrag
import detail
import integration
import kern
import nachweis
import planpruefung
import werkzeugschritt

ARCHITEKT = "unternehmensarchitekt"
FREIGABE = "A-950"


class BSetzen(FirmaTest):
    """Nachbesserung S-483: `./firma planpruefer b-setzen` schreibt B an die letzte erteilte Zielfreigabe, einmal, nur der Gründer im eigenen Terminal."""

    def setUp(self):
        super().setUp()
        self.ziel = self.ziel_bereit()

    def zielfreigabe(self, kennung=FREIGABE):
        """Fixture: eine erteilte Zielfreigabe des Ziels, wie sie `freigabe.erteilen` hinterlässt (wie tests/test_zielmittelregel.Basis, dort mit B)."""
        jetzt = kern.jetzt_iso()
        with kern.transaktion() as db:
            db.execute("INSERT INTO freigaben (id, art, gegenstand, was, warum, risiko, rollback, nachweis, von, status, mensch, grund, vorher, erstellt, "
                       "entschieden) VALUES (?, 'ziel', ?, 'w', 'w', 'r', 'r', 'n', 'stabs-agent', 'erteilt', 'gruender', '', '{}', ?, ?)",
                       (kennung, json.dumps({"eintrag": self.ziel}), jetzt, jetzt))

    def setzen(self, betrag, mensch="gruender"):
        with self.als(None):
            return planpruefung.b_setzen_mensch(mensch, self.ziel, betrag)

    def b(self):
        with kern.lesen() as db:
            return planpruefung.freigabewert_eur(db, self.ziel)

    def test_s483_b_setzen_schreibt_b_mit_nachweis(self):
        self.zielfreigabe()
        self.assertIsNone(self.b())
        daten = self.ok(self.setzen(120.004))
        self.assertEqual(daten, {"ziel": self.ziel, "freigabe": FREIGABE, "b_eur": 120.0})
        self.assertEqual(self.b(), 120.0)
        eintrag = self.letzter("planpruefer.b_setzen")
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["daten"]), ("DECIDED", "mensch:gruender", daten))
        self.assertEqual(nachweis.auskunft_luecken(eintrag), [])

    def test_s483_negativ_b_setzen(self):
        """Ohne Zielfreigabe, mit ungültigem Betrag, ein zweites Mal, für einen anderen Menschen oder als Agent: verweigert, B bleibt."""
        self.nein(self.setzen(100), "zielfreigabe_fehlt")
        self.zielfreigabe()
        for betrag in (0, -1, 0.004, "100", True, None, float("nan")):
            with self.subTest(betrag=betrag):
                self.nein(self.setzen(betrag), "b_ungueltig")
        self.nein(self.setzen(100, mensch="sparring"), "nur_gruender_terminal")
        with self.als("stabs-agent"):
            self.assertEqual(self.nein(planpruefung.b_setzen_mensch("gruender", self.ziel, 100), "nur_gruender_terminal")["daten"]["weg"], "agent")
        self.assertIsNone(self.b())
        self.ok(self.setzen(100))
        self.assertEqual(self.nein(self.setzen(200), "b_bereits_gesetzt")["daten"]["b_eur"], 100.0)
        self.assertEqual(self.b(), 100.0)
        self.assertEqual(len([e for e in self.kette() if e["art"] == "planpruefer.b_setzen" and e["ergebnis"] == "DECIDED"]), 1)


def scheitert(art):
    """`kern.nachweis`, das beim DECIDED-Eintrag `art` einmal scheitert (etwa volle Platte); alle anderen Einträge wie sonst (wie test_s723_werkzeugschritte).
    Einmalig: Nach dem Fehlschlag steht wieder das echte `kern.nachweis`. So läuft die Ersatzzeile REFUSED aus `_nach_fehlschlag` direkt in die Kette, und
    der Beobachter (`sys._getframe(2)` in `kern._nachweis_schreiben`) sieht ihre echte Aufrufstelle in werkzeugschritt.py statt dieses Ersatzes."""
    original = kern.nachweis

    def ersatz(eintrag_art, *argumente, **benannt):
        ergebnis = argumente[1] if len(argumente) > 1 else benannt.get("ergebnis", "DECIDED")
        if eintrag_art == art and ergebnis == "DECIDED":
            kern.nachweis = original  # `mock.patch.object` stellt beim Verlassen ohnehin das Original her
            raise OSError("Nachweis scheitert")
        return original(eintrag_art, *argumente, **benannt)

    return mock.patch.object(kern, "nachweis", ersatz)


class GitRichtenFehlschlag(PrueflaufTest):
    """S-723 (Befund 4): `_nach_fehlschlag` nach dem Auschecken im Werkzeugschritt git_richten, über den echten Weg des Architekten an der CLI."""

    def setUp(self):
        super().setUp()
        self.repo = self.produkt()
        with self.als(None):
            self.schalter = self.ok(werkzeugschritt.einschalten_mensch("gruender", werkzeugschritt.GIT_RICHTEN, "Fixture: Werkzeugschritt des Architekten"))["id"]
            self.da = self.ok(dauerauftrag.erteilen_mensch("gruender", ["aussen.beginnen", "aussen.abschliessen"]))["id"]
        ziel = self.ziel_bereit()
        with self.als("stabs-agent"):
            self.schritt = self.ok(aussen.aussenschritt_anlegen("werkzeug", ziel, "Zweck werkzeug", "Erwartet", wirkung="keine"))["id"]
        self.entschieden(self.architekt_ruft("aussen", "beginnen", self.schritt, "--als", "architekt", "--dauerauftrag", self.da))

    @contextmanager
    def architekt_sitzung(self):
        """Die Session des Architekten außerhalb der Firma: ohne Agentenvariablen der Firma, mit CLAUDECODE."""
        werte = {k: v for k, v in os.environ.items() if k not in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ", "COASE_SITZUNG")}
        with mock.patch.dict(os.environ, {**werte, "CLAUDECODE": "1"}, clear=True), kern.im_kontext(None):
            yield

    def architekt_ruft(self, *argumente):
        ausgabe = io.StringIO()
        with self.architekt_sitzung(), contextlib.redirect_stdout(ausgabe):
            code = contextvars.copy_context().run(cli.main, list(argumente))
        return code, ausgabe.getvalue()

    def entschieden(self, antwort):
        code, text = antwort
        self.assertEqual(code, 0, text)
        self.assertTrue(text.startswith("DECIDED"), text)
        return json.loads(text.split("\n", 1)[1])

    def verweigert(self, antwort, grund):
        code, text = antwort
        self.assertEqual(code, 1, text)
        self.assertTrue(text.startswith(f"REFUSED {grund}"), text)

    def richten(self):
        return self.architekt_ruft("produkt", "richten", PRODUKT, "--anlass", "kein_hauptzweig", "--zweig", "main", "--als", "architekt",
                                   "--dauerauftrag", self.da, "--werkzeugschritt", self.schritt)

    def fehlschlag(self):
        zeilen = [e for e in self.kette() if e["art"] == "werkzeugschritt.git_richten" and e["ergebnis"] == "REFUSED" and "werkzeugschritt" in e["daten"]]
        self.assertEqual(len(zeilen), 1, zeilen)
        eintrag = zeilen[0]
        self.assertEqual((eintrag["agent"], eintrag["fuer"], eintrag["wie"]["weg"], eintrag["daten"]["werkzeugschritt"], eintrag["daten"]["dauerauftrag"],
                          eintrag["daten"]["schalter"]), (ARCHITEKT, "mensch:gruender", "dauerauftrag", self.schritt, self.da, self.schalter))
        self.assertEqual(nachweis.auskunft_luecken(eintrag), [])
        return eintrag["daten"]

    def test_s723_nachweis_scheitert_auschecken_wird_zurueckgenommen(self):
        kopf = self.git(self.repo, "rev-parse", "HEAD")
        self.git(self.repo, "checkout", "--quiet", "--detach")
        with scheitert("werkzeugschritt.git_richten"):
            self.verweigert(self.richten(), "interner_fehler")
        self.assertEqual((integration.hauptzweig(PRODUKT), self.git(self.repo, "rev-parse", "HEAD")), (None, kopf))
        daten = self.fehlschlag()
        self.assertEqual((daten["anlass"], daten["zweig"], daten["kopf_vorher"], daten["kopf_nachher"], daten["zurueckgenommen"]),
                         ("kein_hauptzweig", "main", kopf, kopf, True))
        self.assertEqual([e for e in self.kette() if e["art"] == "werkzeugschritt.git_richten" and e["ergebnis"] == "DECIDED"], [])
        self.entschieden(self.richten())
        self.assertEqual(integration.hauptzweig(PRODUKT), "main", "danach wirkt der Schritt wie sonst")


class GuardNachrichtNachDetail(test_guard.GuardTest):
    """U17h (k3): `guard._ausfuehren` schreibt `guard.nachricht` erst nach dem Detailsatz. Die Stelle liegt seit U17h in `_ausfuehren` (Suite org-plattform,
    „Rest“); die ausführlichen Fälle stehen in tests/test_u17h_stab_schalter.py und tests/test_u17f_stab_sitzung.py (org-plattform-2). Die Sitzung ist wie in
    tests/test_stab_sitzung.SitzungTest._sitzung angelegt (Marke mit `launcher_pid`, Kettenzeile `launcher.interaktiv` von `mensch:gruender`), ohne das Modul zu
    importieren (`suiten_pfade`)."""

    def test_s17h_nachricht_nach_dem_detailsatz_in_der_kette(self):
        with self.als(None):
            self.ok(backlog.k9_einschalten_mensch("gruender", backlog.STAB_NACHRICHTEN_SCHALTER, "Fixture: U17h"))
        sid = str(uuid.uuid4())
        kern.json_schreiben(kern.laufzeit() / "sitzungen_aktiv" / f"{sid}.json", {"agent": "stabs-agent", "sitzung": sid, "launcher_pid": os.getpid()})
        with self.als(None):
            akteur = kern.mensch_pruefen("gruender")
            kern.wie_ergaenzen(sitzung=sid)
            kern.nachweis("launcher.interaktiv", {"agent": "stabs-agent", "sitzung": sid}, akteur=akteur)
        folge, echt = [], detail.satz_schreiben

        def satz(*argumente, **benannt):
            folge.append(argumente[2])
            return echt(*argumente, **benannt)

        with self.als_sitzung("stabs-agent"), mock.patch.dict(os.environ, {"COASE_SITZUNG": sid}), \
                mock.patch.object(detail, "satz_schreiben", side_effect=satz):
            self.erlaubt(self.werkzeug("SendMessage", to="unternehmensarchitekt", message="Hallo"))
        zeilen = [e for e in self.kette() if e["art"] == "guard.nachricht"]
        self.assertEqual(len(zeilen), 1)
        self.assertEqual((zeilen[0]["daten"]["sitzung"], zeilen[0]["daten"]["an"], zeilen[0]["daten"]["auszug"]), (sid, "unternehmensarchitekt", "Hallo"))
        self.assertEqual(folge, ["erlaubt"], "der Detailsatz des erlaubten Aufrufs steht vor der Zeile")
        self.assertEqual(nachweis.auskunft_luecken(zeilen[0]), [])
