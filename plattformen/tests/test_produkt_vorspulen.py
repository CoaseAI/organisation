"""Notfallpatch 0.19.0-2 (Entscheidung 087, Gruender 06.12.: „wenn wir die Firma wieder starten, ist der Hauptzweig auf 0.19.0“): `./firma produkt vorspulen
<produkt> --mensch gruender` spult den Hauptzweig eines Produkts per Fast-Forward auf `refs/geruest/kopf`, den Stand, den `produkt abgleichen` geholt hat
(`integration.geruest_vorspulen_mensch`). Nur der Gründer im eigenen Terminal (`handlung_weg.nur_gruender_terminal`), nur ein reiner Fast-Forward, nur auf
den HEAD des laufenden Gerüsts, nie gegen eine Reservierung der Merge-Queue (S-704).

Jeder Test ist am Stand vor dem Patch rot: Dort fehlen Funktion und Aktion der CLI. Dateiname in test_[k-z]*.py (Suite org-plattform-2)."""
import contextlib
import io
import subprocess
from unittest import mock

from test_zustimmung import GIT_ENV as ZGIT_ENV, GIT_ICH as ZGIT_ICH, ZustimmungTest
import test_stab_sitzung  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal

import cli
import handlung_weg
import integration
import kern
import mergequeue
import werkzeugschritt
import zustimmung

NACHWEIS = "integration.geruest_vorgespult"


class Grundlage(ZustimmungTest):
    def geruest_weiter(self, version="0.12.0", datei="plattformen/README.md", text="# Plattformen 0.12.0\n"):
        """Wie `test_integration.Abgleich.geruest_weiter`: ein neuer Commit im Gerüst mit gehobener Version."""
        org = self.geruest / "model" / "organisation.yaml"
        alt = org.read_text(encoding="utf-8")
        self.schreiben(self.geruest, {datei: text, "model/organisation.yaml": alt.replace('"0.11.0"', f'"{version}"').replace('"0.12.0"', f'"{version}"')})
        self.git(self.geruest, "add", "-A")
        self.git(self.geruest, *ZGIT_ICH, "commit", "--quiet", "-m", f"Gerüst {version}")
        return self.git(self.geruest, "rev-parse", "HEAD")

    def holen(self):
        with self.als(None):
            return self.ok(integration.geruest_holen_mensch("gruender", "organisation"))

    def vorspulen(self, mensch="gruender", produkt="organisation"):
        with self.als(None):
            return integration.geruest_vorspulen_mensch(mensch, produkt)

    def main(self):
        return subprocess.run(["git", "-C", str(self.repo), "rev-parse", "refs/heads/main"], capture_output=True, text=True, env=ZGIT_ENV).stdout.strip()

    def nachweise(self):
        return [e for e in self.kette() if e["art"] == NACHWEIS]

    def bereit(self):
        """Gerüst weiter und abgeglichen: main steht hinter `refs/geruest/kopf`."""
        neu = self.geruest_weiter()
        self.holen()
        return neu


class Vorspulen(Grundlage):
    def test_vorspulen_positiv_fast_forward_mit_nachweis_und_arbeitsbaum(self):
        baum = self.home / "werkstatt" / "S-1" / "organisation"
        self.git(self.repo, "worktree", "add", "--quiet", "-b", "story/S-1", str(baum), "main")
        kopf_baum = self.git(baum, "rev-parse", "HEAD")
        vorher = self.main()
        neu = self.bereit()
        self.assertFalse(integration.auf_geruest("organisation"))
        daten = self.ok(self.vorspulen())
        self.assertEqual((daten["produkt"], daten["zweig"], daten["commit"], daten["hauptzweig"]), ("organisation", "main", neu, vorher))
        self.assertEqual(daten["vorgespult"], [{"produkt": "organisation", "zweig": "main", "alt": vorher, "neu": neu}])
        self.assertEqual(self.main(), neu)
        self.assertEqual(self.git(self.repo, "rev-parse", "HEAD"), neu, "der Checkout des Hauptzweigs steht mit")
        self.assertEqual(self.git(self.repo, "status", "--porcelain", "--untracked-files=no"), "", "Index und Arbeitsbaum stimmig")
        self.assertEqual((self.repo / "plattformen" / "README.md").read_text(encoding="utf-8"), "# Plattformen 0.12.0\n")
        self.assertEqual(self.git(baum, "rev-parse", "HEAD"), kopf_baum, "der Arbeitsbaum einer Story bleibt")
        self.assertTrue(integration.auf_geruest("organisation"))
        zustimmung._kette(self.repo, "main", neu)  # die Bewegung steht lückenlos in der Kette des Hauptzweigs, sonst hauptzweig_ohne_nachweis
        nachweis = self.letzter(NACHWEIS)
        self.assertEqual((nachweis["daten"]["alt"], nachweis["daten"]["neu"], nachweis["daten"]["org_version"], nachweis["agent"]),
                         (vorher, neu, "0.12.0", "mensch:gruender"))

    def test_vorspulen_unveraendert_ohne_zweiten_nachweis(self):
        neu = self.bereit()
        self.ok(self.vorspulen())
        daten = self.ok(self.vorspulen())
        self.assertEqual((daten["unveraendert"], daten["commit"], daten["hauptzweig"]), (True, neu, neu))
        self.git(self.repo, *ZGIT_ICH, "commit", "--quiet", "--allow-empty", "-m", "main weiter")  # main enthält den Kopf und mehr
        weiter = self.main()
        self.assertTrue(self.ok(self.vorspulen())["unveraendert"])
        self.assertEqual(self.main(), weiter)
        self.assertEqual(len(self.nachweise()), 1)

    def test_vorspulen_negativ_kein_fast_forward(self):
        neu = self.bereit()
        self.git(self.repo, *ZGIT_ICH, "commit", "--quiet", "--allow-empty", "-m", "eigener Commit auf main")
        eigen = self.main()
        daten = self.nein(self.vorspulen(), "kein_fast_forward")["daten"]
        self.assertEqual((daten["zweig"], daten["hauptzweig"], daten["kopf"]), ("main", eigen, neu))
        self.assertEqual((self.main(), self.nachweise()), (eigen, []))

    def test_vorspulen_negativ_kopf_fehlt(self):
        vorher = self.main()
        self.geruest_weiter()
        self.nein(self.vorspulen(), "kopf_fehlt")
        self.assertEqual((self.main(), self.nachweise()), (vorher, []))

    def test_vorspulen_negativ_kopf_nicht_geruest(self):
        vorher = self.main()
        kopf = self.bereit()
        weiter = self.geruest_weiter(version="0.12.1", text="# Plattformen 0.12.1\n")
        daten = self.nein(self.vorspulen(), "kopf_nicht_geruest")["daten"]
        self.assertEqual((daten["kopf"], daten["geruest"]), (kopf, weiter))
        self.assertEqual((self.main(), self.nachweise()), (vorher, []))

    def test_vorspulen_negativ_repo_unsauber(self):
        vorher = self.main()
        self.bereit()
        pfad = self.repo / "model" / "organisation.yaml"
        pfad.write_text(pfad.read_text(encoding="utf-8") + "# von Hand\n", encoding="utf-8")
        self.nein(self.vorspulen(), "produkt_nicht_sauber")
        self.assertEqual((self.main(), self.nachweise()), (vorher, []))

    def test_vorspulen_negativ_hauptzweig_reserviert(self):
        vorher = self.main()
        self.bereit()
        with mock.patch.object(mergequeue, "sperre", return_value={"organisation": "S-9"}) as sperre:
            daten = self.nein(self.vorspulen(), "hauptzweig_reserviert")["daten"]
        self.assertEqual(daten["reserviert"], {"organisation": "S-9"})
        self.assertEqual(sperre.call_args.args[2:], ("", ["organisation"]), "jede Story hält, auch ohne eigene")
        self.assertEqual((self.main(), self.nachweise()), (vorher, []))

    def test_vorspulen_negativ_angaben(self):
        self.bereit()
        self.nein(self.vorspulen(produkt=""), "pflichtfeld_leer:produkt")
        self.nein(self.vorspulen(produkt="../x"), "produkt_ungueltig")
        self.assertEqual(self.nein(self.vorspulen(produkt="coaseAI"), "produkt_nicht_aus_geruest")["daten"]["erlaubt"], ["organisation"])
        self.git(self.repo, "checkout", "--quiet", "--detach")
        self.nein(self.vorspulen(), "kein_hauptzweig")
        self.git(self.repo, "checkout", "--quiet", "main")
        self.assertEqual(self.nachweise(), [])

    def test_vorspulen_nachweis_scheitert_hauptzweig_zurueck(self):
        vorher = self.main()
        self.bereit()
        echt = kern.nachweis

        def kaputt(art, *args, **kwargs):
            if art == NACHWEIS:
                raise RuntimeError("kaputt")
            return echt(art, *args, **kwargs)

        with mock.patch.object(kern, "nachweis", side_effect=kaputt), mock.patch("sys.stderr"):
            self.nein(self.vorspulen())
        self.assertEqual(self.main(), vorher)
        self.assertEqual(self.git(self.repo, "status", "--porcelain", "--untracked-files=no"), "")


class Wege(Grundlage):
    """Nur der Gründer im eigenen Terminal: nie das Sparring, ein Agent, der Weg des Architekten (Dauerauftrag, Vollmacht, Chat) oder ein Werkzeugschritt."""

    def test_vorspulen_negativ_sparring_agent_architekt(self):
        vorher = self.main()
        self.bereit()
        self.assertEqual(self.nein(self.vorspulen(mensch="sparring"), "nur_gruender_terminal")["daten"]["weg"], "nur_gruender")
        for agent in ("a1-po", "stabs-agent", "unternehmensarchitekt"):
            with self.subTest(agent=agent), self.als(agent):
                self.assertEqual(self.nein(integration.geruest_vorspulen_mensch("gruender", "organisation"), "nur_gruender_terminal")["daten"]["weg"], "agent")
        for art in ("dauerauftrag", "vollmacht", "chat"):
            with self.subTest(art=art), mock.patch.object(kern, "architekt_auftrag", return_value={"art": art, "id": "DA-1"}):
                self.assertEqual(self.nein(self.vorspulen(), "nur_gruender_terminal")["daten"]["weg"], "architektenweg")
        self.assertEqual((self.main(), self.nachweise()), (vorher, []))

    def test_vorspulen_registriert_nur_gruender(self):
        self.assertIsNone(handlung_weg.AUFRUFSTELLEN["integration:geruest_vorspulen_mensch"])
        self.assertIsNone(handlung_weg.zeile_fuer("produkt.vorspulen"), "keine Zeile in E-16, also auch kein Vollmacht-Block")
        self.assertIn("produkt.vorspulen", handlung_weg.CLI_NUR_GRUENDER)
        self.assertNotIn("produkt.vorspulen", werkzeugschritt.HANDLUNGEN)


class StabSitzung(test_stab_sitzung.SitzungTest):
    def test_vorspulen_negativ_stab_sitzung(self):
        for agent in test_stab_sitzung.AGENTEN:
            with self.subTest(agent=agent):
                sid = self._sitzung(agent)
                with self.drin(agent, sid):
                    antwort = integration.geruest_vorspulen_mensch("gruender", "organisation")
                self.nein(antwort, "nur_gruender_terminal")
                self.assertEqual(antwort["daten"]["weg"], "sitzung")


class Cli(Grundlage):
    def rufe(self, *argumente):
        ausgabe = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(ausgabe):
            code = cli.main(list(argumente))
        return code, ausgabe.getvalue()

    def test_vorspulen_cli_und_hilfe(self):
        neu = self.bereit()
        code, text = self.rufe("produkt", "vorspulen", "organisation", "--mensch", "gruender")
        self.assertEqual(code, 0, text)
        self.assertEqual(self.main(), neu)
        hilfe = io.StringIO()
        with contextlib.redirect_stdout(hilfe), self.assertRaises(SystemExit):
            cli.main(["produkt", "--help"])
        self.assertIn("vorspulen", hilfe.getvalue())

    def test_vorspulen_cli_im_werkzeugschritt_verweigert(self):
        """Im Zweig des Werkzeugschritts fiele eine unbekannte Aktion auf `werkzeugschritt.uebernahme`; `vorspulen` verweigert vorher selbst."""
        vorher = self.main()
        self.bereit()
        with mock.patch.object(werkzeugschritt, "im_schritt", return_value=True), \
                mock.patch.object(kern, "architekt_auftrag", return_value={"art": "dauerauftrag", "id": "DA-1"}), \
                mock.patch.object(werkzeugschritt, "uebernahme") as uebernahme:
            code, text = self.rufe("produkt", "vorspulen", "organisation", "--mensch", "gruender")
        self.assertNotEqual(code, 0, text)
        self.assertIn("nur_gruender_terminal", text)
        uebernahme.assert_not_called()
        self.assertEqual((self.main(), self.nachweise()), (vorher, []))
