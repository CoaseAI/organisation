"""Außenschritt (Eintrag 052, Teil C): anlegen über das Werkzeug, festgehaltenes Paket, Abschluss nur durch Gruender, Wirkung auf Takt, ziehen, lesen und Dashboard.
0.13.0, Block 4: Der Architekt bedient (Mandat 0.5, Eintrag 058), Tagesprotokoll an Gruender, Übernahme eines Ergebnisses in den Arbeitsbaum (Lücke o)."""
import hashlib
import io
import json
import os
import stat
import subprocess
import tempfile
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from hilfe import FirmaTest
from test_launcher import LauferTest

import aussen
import backlog
import dashboard
import guard
import kern
import launcher
import planung
import sicherung
import takt

ZWECK = "Podcast aus den Quellen im Audio-Werkzeug erzeugen, Moderatoren erfunden, Merkwort-Zweck-7"
ERWARTET = "MP3 und Transkript als TXT, Merkwort-Erwartung-7"


def schluessel_text():
    """Ein Text, den der Scan als Schlüssel erkennt. Zur Laufzeit zusammengesetzt, damit die Quelle selbst den Scan der Sicherung besteht."""
    return "sk-" + "ant-" + "a" * 12


def fremder_pfad():
    return "/" + "Users/jemand/x"


def kann_fifo():
    return hasattr(os, "mkfifo")


def rechte_wirken():
    """chmod 0o000 sperrt das Lesen nur auf POSIX und nicht für root."""
    return os.name == "posix" and os.geteuid() != 0


class AussenTest(FirmaTest):
    def paket(self, story, name="paket", inhalt="Quelle\n"):
        ordner = self.home / "werkstatt" / story / "web" / name
        ordner.mkdir(parents=True, exist_ok=True)
        (ordner / "README.md").write_text(inhalt, encoding="utf-8")
        return f"werkstatt/{story}/web/{name}"

    def fremder_ordner(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        return Path(temp.name)

    def datei(self, name, inhalt=b"x"):
        """Eine Datei außerhalb der Firma, in einem eigenen Temp-Ordner. Liefert den absoluten Pfad."""
        pfad = self.fremder_ordner() / name
        pfad.write_bytes(inhalt)
        return str(pfad)

    def anlegen(self, agent, bezug, zweck=ZWECK, art="werkzeug", erwartet=ERWARTET, paket="", wirkung="keine"):
        with self.als(agent):
            return aussen.aussenschritt_anlegen(art, bezug, zweck, erwartet, paket, wirkung=wirkung)

    def mensch(self, funktion, *args, **kwargs):
        with self.als(None):
            return funktion(*args, **kwargs)

    def zeile(self, kennung):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM aussenschritte WHERE id = ?", (kennung,)).fetchone())

    def nachrichten(self, vorgang):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT von, an, code, decke FROM nachrichten WHERE vorgang = ? ORDER BY rowid", (vorgang,)))

    def eintrag(self, kennung):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (kennung,)).fetchone())

    def nichts_abgelegt(self):
        wurzel = aussen.wurzel()
        reste = sorted(p.name for p in wurzel.iterdir()) if wurzel.exists() else []
        self.assertEqual(reste, [], "kein Ordner AS-* und kein .neu-* nach einer Verweigerung")
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT wert FROM zaehler WHERE name = 'AS'").fetchone(), "der Zähler AS steht nicht")

    def ausfuehrbar(self, pfad):
        return stat.S_IMODE(os.stat(pfad).st_mode) & 0o111


class Anlegen(AussenTest):
    def test_anlegen_mit_claim_haelt_paket_fest(self):
        story, _ = self.story_gezogen("a1-autor-1")
        quelle = self.paket(story)
        (self.home / quelle / "unter").mkdir()
        (self.home / quelle / "unter" / "prompt.txt").write_text("Prompt\n", encoding="utf-8")
        daten = self.ok(self.anlegen("a1-autor-1", story, paket=quelle))
        self.assertEqual((daten["id"], daten["status"], daten["paket_dateien"]), ("AS-1", "anfrage", 2))
        self.assertIn("bericht_abgeben", daten["hinweis"])
        self.assertEqual(daten["paket_ordner"], "laufzeit/aussen/AS-1/paket")
        ablage = aussen.ordner("AS-1") / "paket"
        for name in ("README.md", "unter/prompt.txt"):
            self.assertEqual((ablage / name).read_bytes(), (self.home / quelle / name).read_bytes())
            self.assertEqual(self.ausfuehrbar(ablage / name), 0)
        zeile = self.zeile("AS-1")
        self.assertEqual(zeile["paket_sha256"], aussen._liste_sha(json.loads(zeile["paket_dateien"])))
        self.assertEqual(zeile["paket"], quelle, "Quelle relativ")
        self.assertEqual((zeile["von"], zeile["bediener"], zeile["bezug"]), ("a1-autor-1", "gruender", story))
        nachweis = self.letzter("aussen.aussenschritt_anlegen")
        self.assertEqual(nachweis["daten"]["paket_dateien"], 2)
        text = json.dumps(nachweis, ensure_ascii=False)
        for teil in ("Merkwort-Zweck-7", "Merkwort-Erwartung-7", "Podcast", "Transkript"):
            self.assertNotIn(teil, text)

    def test_anlegen_ohne_paket(self):
        ziel = self.ziel_bereit()
        daten = self.ok(self.anlegen("stabs-agent", ziel, art="messung"))
        self.assertEqual((daten["id"], daten["paket_ordner"], daten["paket_sha256"]), ("AS-1", "", ""))
        self.assertFalse(aussen.ordner("AS-1").exists())

    def test_rechte_je_rolle(self):
        story, _ = self.story_gezogen("a1-autor-1")
        feature = self.eintrag(story)["parent"]
        ziel = self.eintrag(feature)["parent"]
        for agent, grund in (("a1-autor-2", "nur_mit_claim"), ("a1-teamcoach", "anlegen_nicht_erlaubt"), ("einheit-a-teamcoach", "anlegen_nicht_erlaubt"),
                             ("qs-pruefer-1", "anlegen_nicht_erlaubt"), ("fehlerinjektion-1", "anlegen_nicht_erlaubt"),
                             ("unternehmensarchitekt", "anlegen_nicht_erlaubt"),  # der Architekt legt keinen an
                             ("einheit-q-po", "ausserhalb_einheit"), ("q1-po", "ausserhalb_team")):
            with self.subTest(agent=agent):
                self.assertEqual(self.nein(self.anlegen(agent, story))["grund"], grund)
        with self.als("q1-po"):
            self.nein(aussen.aussenschritt_anlegen("werkzeug", feature, "x", "y", wirkung="keine"), "ausserhalb_team")
        for nummer, (agent, bezug) in enumerate((("a1-po", story), ("einheit-a-po", story), ("einheit-q-po", ziel), ("a1-po", feature), ("stabs-agent", story),
                                                 ("a1-autor-1", story))):
            with self.subTest(agent=agent, bezug=bezug):
                self.ok(self.anlegen(agent, bezug, zweck=f"Zweck {nummer}"))

    def test_anlegen_form(self):
        ziel = self.ziel_bereit()
        with self.als("stabs-agent"):
            self.nein(aussen.aussenschritt_anlegen("x", ziel, "z", "e"), "art_ungueltig")
            self.nein(aussen.aussenschritt_anlegen("probe", "", "z", "e"), "pflichtfeld_leer:bezug")
            self.nein(aussen.aussenschritt_anlegen("probe", ziel, " ", "e"), "pflichtfeld_leer:zweck")
            self.nein(aussen.aussenschritt_anlegen("probe", ziel, "z", ""), "pflichtfeld_leer:erwartet")
            antwort = self.nein(aussen.aussenschritt_anlegen("probe", ziel, "z" * 4001, "e"), "text_zu_lang:zweck")
            self.assertEqual(antwort["daten"]["hoechstens"], aussen.TEXT_MAX)
            self.nein(aussen.aussenschritt_anlegen("probe", ziel, "z", "e" * 4001), "text_zu_lang:erwartet")
            for bediener in ("max", "sparring"):  # Bediener ist nur Gruender
                antwort = self.nein(aussen.aussenschritt_anlegen("probe", ziel, "z", "e", bediener=bediener), "bediener_ungueltig")
                self.assertEqual(antwort["daten"]["erlaubt"], ["gruender"])
            antwort = self.nein(aussen.aussenschritt_anlegen("probe", "S-99", "z", "e", wirkung="keine"), "eintrag_unbekannt")
            self.assertEqual(antwort["daten"]["id"], "S-99")
        feature = self.feature_bereit(ziel)
        abgenommen = self.story_abgenommen(feature)
        verworfen = self.story_entwurf(feature)
        self.mensch(backlog.verwerfen_mensch, "gruender", verworfen, "überholt")
        for story, status in ((abgenommen, "abgenommen"), (verworfen, "verworfen")):
            with self.subTest(story=story):
                antwort = self.nein(self.anlegen("stabs-agent", story), "status_falsch")
                self.assertEqual(antwort["daten"]["status"], status)
        self.nichts_abgelegt()

    def test_paket_grenzen(self):
        ziel = self.ziel_bereit()
        werkstatt = self.home / "werkstatt"
        werkstatt.mkdir()
        (self.home / "laufzeit" / "pruefung" / "anker").mkdir(parents=True)

        def nein(paket, grund):
            antwort = self.nein(self.anlegen("stabs-agent", ziel, paket=paket), grund)
            self.nichts_abgelegt()
            return antwort

        for paket in (str(werkstatt / "x"), "../x", "werkstatt/../laufzeit", "C:/x", "~/x", "werkstatt//x", "werkstatt/x/.git", "werkstatt/x/.GIT/config",
                      "werkstatt/" + schluessel_text()):
            with self.subTest(paket=paket):
                antwort = nein(paket, "paket_ungueltig")
                self.assertNotIn(schluessel_text(), json.dumps(antwort))
        nein("laufzeit/pruefung/anker", "paket_ausserhalb")
        nein("werkstatt/fehlt", "paket_fehlt")
        leer = werkstatt / "leer"
        leer.mkdir()
        nein("werkstatt/leer", "paket_leer")
        (werkstatt / "echt").mkdir()
        (werkstatt / "echt" / "a.txt").write_text("a\n", encoding="utf-8")
        (werkstatt / "weg").symlink_to(werkstatt / "echt", target_is_directory=True)
        self.assertEqual(nein("werkstatt/weg/a.txt", "paket_symlink")["daten"]["datei"], "werkstatt/weg")
        ordner_link = werkstatt / "mit-ordnerlink"
        ordner_link.mkdir()
        (ordner_link / "a.txt").write_text("a\n", encoding="utf-8")
        (ordner_link / "l").symlink_to(werkstatt / "echt", target_is_directory=True)
        nein("werkstatt/mit-ordnerlink", "paket_symlink")
        datei_link = werkstatt / "mit-dateilink"  # Symlink auf eine Datei: erkannt per lstat vor dem Öffnen, sonst am Deskriptor (O_NOFOLLOW, ELOOP)
        datei_link.mkdir()
        (datei_link / "a.txt").write_text("a\n", encoding="utf-8")
        (datei_link / "b.txt").symlink_to(datei_link / "a.txt")
        self.assertEqual(nein("werkstatt/mit-dateilink", "paket_symlink")["daten"]["datei"], "b.txt")
        zwei = werkstatt / "zwei"
        zwei.mkdir()
        (zwei / "a.txt").write_text("a\n", encoding="utf-8")
        (zwei / "b.txt").write_text("b\n", encoding="utf-8")
        with mock.patch.object(aussen, "PAKET_MAX_DATEIEN", 1):
            nein("werkstatt/zwei", "paket_zu_viele_dateien")
        with mock.patch.object(aussen, "PAKET_MAX_BYTES", 3):
            nein("werkstatt/zwei", "paket_zu_gross")
        for name, inhalt, art in (("schluessel", f"Schlüssel {schluessel_text()}\n", "secret"), ("pfad", f"liegt in {self.home}/x\n", "absoluter_pfad")):
            with self.subTest(inhalt=name):
                ordner = werkstatt / name
                ordner.mkdir()
                (ordner / "a.txt").write_text(inhalt, encoding="utf-8")
                antwort = nein(f"werkstatt/{name}", "paket_scan")
                self.assertEqual(antwort["daten"]["treffer"], [{"datei": "a.txt", "arten": [art]}])
                self.assertNotIn(schluessel_text(), json.dumps(antwort))
                self.assertNotIn(str(self.home), json.dumps(antwort))
        hart = werkstatt / "hart"
        hart.mkdir()
        (hart / "a.txt").write_text("a\n", encoding="utf-8")
        os.link(hart / "a.txt", werkstatt / "zweiter-link.txt")
        nein("werkstatt/hart", "paket_hardlink")
        for name in (".env", "x.tmp", "zeile\numbruch.txt", "a b.txt"):
            with self.subTest(name=name):
                ordner = werkstatt / f"name-{len(name)}-{name.count('.')}"
                ordner.mkdir(exist_ok=True)
                for alt in ordner.iterdir():
                    alt.unlink()
                (ordner / "ok.txt").write_text("a\n", encoding="utf-8")
                (ordner / name).write_text("a\n", encoding="utf-8")
                self.assertEqual(nein(f"werkstatt/{ordner.name}", "paket_dateiname")["grund"], "paket_dateiname")  # genau, nicht paket_dateiname_scan
        # Ein Name, der wie ein Schlüssel aussieht, käme in Tabelle und Kette und hielte jede Sicherung an; er steht auch nicht in der Antwort.
        for wo in ("datei", "ordner"):
            with self.subTest(schluessel_im_namen=wo):
                ordner = werkstatt / f"schluesselname-{wo}"
                ordner.mkdir()
                (ordner / "a.txt").write_text("a\n", encoding="utf-8")
                if wo == "datei":
                    (ordner / (schluessel_text() + ".txt")).write_text("b\n", encoding="utf-8")
                else:
                    (ordner / schluessel_text()).mkdir()
                    (ordner / schluessel_text() / "b.txt").write_text("b\n", encoding="utf-8")
                antwort = nein(f"werkstatt/{ordner.name}", "paket_dateiname_scan")
                self.assertEqual(antwort["daten"], {"nummer": 2})
                self.assertNotIn(schluessel_text(), json.dumps(antwort))
        if kann_fifo():  # Eine FIFO hielte das Öffnen auf, bis ein Schreiber kommt.
            fifo = werkstatt / "mit-fifo"
            fifo.mkdir()
            (fifo / "a.txt").write_text("a\n", encoding="utf-8")
            os.mkfifo(fifo / "b.txt")
            self.assertEqual(nein("werkstatt/mit-fifo", "paket_sonderdatei")["daten"]["datei"], "b.txt")
            self.assertEqual(nein("werkstatt/mit-fifo/b.txt", "paket_sonderdatei")["daten"]["datei"], "b.txt")
        if rechte_wirken():
            gesperrt = werkstatt / "gesperrt"
            gesperrt.mkdir()
            (gesperrt / "a.txt").write_text("a\n", encoding="utf-8")
            os.chmod(gesperrt / "a.txt", 0)
            self.addCleanup(os.chmod, gesperrt / "a.txt", 0o644)
            self.assertEqual(nein("werkstatt/gesperrt", "paket_unlesbar")["daten"]["datei"], "a.txt")

    def test_paket_geheim(self):
        """Blinde Prüfung 0.11.0 (B1, B7): Kein Teil der Paketwurzel und kein Name im Paket passt auf guard.GEHEIM, ohne Rücksicht auf Groß- und
        Kleinschreibung. Die Kopie unter laufzeit/aussen/ trüge den geheimen Ordnernamen nicht mehr (der Guard sperrte das Lesen dort nicht), und eine Datei
        wie server.pem hielte `spawn.py --aus-sicherung` bei jeder späteren Sicherung an."""
        ziel = self.ziel_bereit()

        def nein(paket, datei):
            antwort = self.nein(self.anlegen("stabs-agent", ziel, paket=paket), "paket_geheim")
            self.assertEqual(antwort["daten"]["datei"], datei)
            self.nichts_abgelegt()

        for wurzel in (".aws", "x.key", ".SSH"):
            with self.subTest(wurzel=wurzel):
                ordner = self.home / "werkstatt" / "S-1" / "web" / wurzel
                ordner.mkdir(parents=True)
                (ordner / "credentials").write_text("profile_secret=probe\n", encoding="utf-8")  # ein Format, das der Scan der Sicherung nicht kennt
                nein(f"werkstatt/S-1/web/{wurzel}", f"werkstatt/S-1/web/{wurzel}")
                nein(f"werkstatt/S-1/web/{wurzel}/credentials", f"werkstatt/S-1/web/{wurzel}")
        produkt = self.home / "produkte" / "web" / "tls"
        produkt.mkdir(parents=True)
        (produkt / "server.pem").write_text("oeffentliches Zertifikat, Probe\n", encoding="utf-8")
        nein("produkte/web/tls/server.pem", "produkte/web/tls/server.pem")
        for nummer, (name, datei) in enumerate((("server.pem", "server.pem"), ("Server.PEM", "Server.PEM"), ("certs.key/a.txt", "certs.key/a.txt"))):
            with self.subTest(im_paket=name):
                quelle = self.paket("S-2", name=f"im-paket-{nummer}")
                (self.home / quelle / name).parent.mkdir(parents=True, exist_ok=True)
                (self.home / quelle / name).write_text("oeffentliches Zertifikat, Probe\n", encoding="utf-8")
                nein(quelle, datei)
        self.ok(self.anlegen("stabs-agent", ziel, paket=self.paket("S-3")))  # ohne solchen Namen geht es weiter

    def test_paket_deckt_die_namen_der_wiederherstellung(self):
        """B7: Was `spawn._mitglied_erlaubt` beim Einspielen einer Sicherung als Geheimnis verweigert (`archiv_secret`), verweigert schon das Anlegen."""
        import importlib.util
        import guard
        from hilfe import PLATTFORMEN_ORDNER
        spec = importlib.util.spec_from_file_location("spawn_fuer_aussen", PLATTFORMEN_ORDNER.parent / "bootstrap" / "spawn.py")
        spawn = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(spawn)
        for name in (*spawn.SECRET_TEILE, *(f"x{endung}" for endung in spawn.SECRET_ENDUNGEN)):
            with self.subTest(name=name):
                with self.assertRaises(spawn.Verweigert):
                    spawn._mitglied_erlaubt(f"laufzeit/aussen/AS-1/paket/{name}")
                self.assertTrue(aussen._geheim([name]), f"{name} fehlt in guard.GEHEIM {guard.GEHEIM}")

    def test_git_und_pycache_bleiben_draussen(self):
        """`.git` (Ordner und Datei eines Worktrees) und `__pycache__` bleiben draußen; `__init__.py` geht."""
        ziel = self.ziel_bereit()
        quelle = self.paket("S-9")
        basis = self.home / quelle
        (basis / ".git").mkdir()
        (basis / ".git" / "HEAD").write_text("ref\n", encoding="utf-8")
        (basis / "modul").mkdir()
        (basis / "modul" / ".git").write_text("gitdir: x\n", encoding="utf-8")
        (basis / "modul" / "__init__.py").write_text("", encoding="utf-8")
        (basis / "modul" / "__pycache__").mkdir()
        (basis / "modul" / "__pycache__" / "x.cpython-314.pyc").write_bytes(b"\x00")
        (basis / "__pycache__").mkdir()
        (basis / "__pycache__" / "y.pyc").write_bytes(b"\x00")
        (basis / "gross" / "__PYCACHE__").mkdir(parents=True)  # auch in anderer Schreibung (macOS, Windows)
        (basis / "gross" / "__PYCACHE__" / "z.pyc").write_bytes(b"\x00")
        (basis / "gross" / ".GIT").mkdir()
        (basis / "gross" / ".GIT" / "HEAD").write_text("ref\n", encoding="utf-8")
        daten = self.ok(self.anlegen("stabs-agent", ziel, paket=quelle))
        dateien = [d["datei"] for d in self.ok(aussen.aussenschritt_zeigen(daten["id"]))["paket_dateien"]]
        self.assertEqual(dateien, ["README.md", "modul/__init__.py"])
        self.assertFalse((aussen.ordner("AS-1") / "paket" / "__pycache__").exists())

    def test_duplikat_und_obergrenze(self):
        ziel = self.ziel_bereit()
        self.ok(self.anlegen("stabs-agent", ziel, zweck="Zweck 0"))
        antwort = self.nein(self.anlegen("stabs-agent", ziel, zweck="Zweck 0"), "duplikat")
        self.assertEqual(antwort["daten"]["aussenschritt"], "AS-1")
        self.ok(self.anlegen("stabs-agent", ziel, zweck="Zweck 0", art="probe"))
        kern.konfiguration_setzen(**{aussen.OFFEN_SCHLUESSEL: 2})  # S-442: je Ziel und Art, nicht mehr je Rolle
        self.ok(self.anlegen("stabs-agent", ziel, zweck="Zweck 1"))
        antwort = self.nein(self.anlegen("einheit-a-po", ziel, zweck="Zweck 9"), "zu_viele_offen")
        self.assertEqual(antwort["daten"], {"hoechstens": 2, "ziel": ziel, "art": "werkzeug"})
        self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", "AS-1", "nicht nötig"))
        self.ok(self.anlegen("einheit-a-po", ziel, zweck="Zweck 9"))

    def test_werkzeuge_an_backlog(self):
        namen = {f.werkzeug["name"]: f for f in backlog.WERKZEUGE}
        self.assertLessEqual({"aussenschritt_anlegen", "aussenschritte_liste", "aussenschritt_zeigen"}, set(namen))
        self.assertTrue(namen["aussenschritte_liste"].werkzeug["liest"])
        self.assertTrue(namen["aussenschritt_zeigen"].werkzeug["liest"])
        self.assertFalse(namen["aussenschritt_anlegen"].werkzeug["liest"])
        # 0.13.0, Block 4 (Mandat 0.5): Beginnen, Abschließen und Ablehnen gibt es als Werkzeug nur für den Architekten, sonst nur als Weg für Menschen.
        bedienen = {f.werkzeug["name"] for f in aussen.WERKZEUGE if any(v in f.werkzeug["name"] for v in ("abschliessen", "ablehnen", "beginnen"))}
        self.assertEqual(bedienen, {"aussenschritt_beginnen", "aussenschritt_abschliessen", "aussenschritt_ablehnen"})
        for name in bedienen:
            self.assertTrue(namen[name].werkzeug["description"].startswith("Nur Architekt"), name)
            self.assertFalse(namen[name].werkzeug["liest"])
        self.assertFalse(namen["aussen_uebernehmen"].werkzeug["liest"])
        for weg in (aussen.abschliessen_mensch, aussen.beginnen_mensch, aussen.ablehnen_mensch, aussen.liste_mensch, aussen.zeigen_mensch):
            self.assertFalse(hasattr(weg, "werkzeug"))
        self.assertIn("nur gruender", namen["aussenschritt_anlegen"].werkzeug["description"])

    def test_ende_wie_planung(self):
        self.assertEqual(aussen.ENDE_EINTRAG, planung.ENDE)


class Lesen(AussenTest):
    def test_liste_und_zeigen(self):
        ziel = self.ziel_bereit()
        quelle = self.paket("Z")
        self.ok(self.anlegen("stabs-agent", ziel, paket=quelle))
        epic = self.mensch(backlog.epic_anlegen_mensch, "gruender", ziel, "Epic", "Kunden", "Nutzen", "Lücke", "hoch",
                           [{"schluessel": "e1", "messbar": "da", "pruefart": "urteil"}])
        self.ok(epic)
        epic = epic["id"]
        self.ok(self.anlegen("stabs-agent", epic, art="messung"))
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", "AS-2", notiz="Position 3"))
        with self.als("a1-autor-1"):
            self.assertEqual([z["id"] for z in self.ok(aussen.aussenschritte_liste())["aussenschritte"]], ["AS-1"])
            self.assertEqual([z["id"] for z in self.ok(aussen.aussenschritte_liste(""))["aussenschritte"]], ["AS-1", "AS-2"])
            self.assertEqual([z["id"] for z in self.ok(aussen.aussenschritte_liste("abgeschlossen"))["aussenschritte"]], ["AS-2"])
            self.assertEqual([z["id"] for z in self.ok(aussen.aussenschritte_liste("", epic))["aussenschritte"]], ["AS-2"])
            zeile = self.ok(aussen.aussenschritte_liste())["aussenschritte"][0]
            self.assertNotIn("zweck", zeile)
            antwort = self.nein(aussen.aussenschritte_liste("x"), "status_ungueltig")
            self.assertIn("offen", antwort["daten"]["erlaubt"])
            self.nein(aussen.aussenschritt_zeigen("AS-99"), "aussenschritt_unbekannt")
            self.nein(aussen.aussenschritt_zeigen("x"), "aussenschritt_unbekannt")
            daten = self.ok(aussen.aussenschritt_zeigen("AS-1"))
        self.assertEqual(daten["paket_ordner"], "laufzeit/aussen/AS-1/paket")
        self.assertEqual(daten["hinweis"], aussen.HINWEIS)
        self.assertEqual([d["datei"] for d in daten["paket_dateien"]], ["README.md"])
        self.assertEqual((daten["zweck"], daten["erwartet"], daten["ergebnis_ordner"]), (ZWECK, ERWARTET, ""))
        with self.als("fremd"):
            self.nein(aussen.aussenschritte_liste(), "unbekannte_identitaet")
            self.nein(aussen.aussenschritt_zeigen("AS-1"), "unbekannte_identitaet")
        with self.als(None):
            self.assertEqual([z["id"] for z in self.ok(aussen.liste_mensch())["aussenschritte"]], ["AS-1"])
            self.nein(aussen.liste_mensch("falsch"), "status_ungueltig")
            self.assertEqual(self.ok(aussen.zeigen_mensch("AS-2"))["notiz"], "Position 3")
            self.nein(aussen.zeigen_mensch("AS-0"), "aussenschritt_unbekannt")

    def test_lesen_zeigt_aussenschritte(self):
        story, _ = self.story_gezogen()
        self.ok(self.anlegen("a1-autor-1", story, paket=self.paket(story)))
        with self.als("a1-po"):
            eintrag = self.ok(backlog.lesen_voll(story))
        self.assertEqual(len(eintrag["aussenschritte"]), 1)
        zeile = eintrag["aussenschritte"][0]
        self.assertEqual((zeile["id"], zeile["art"], zeile["status"], zeile["dateien"], zeile["ergebnis_ordner"]), ("AS-1", "werkzeug", "anfrage", [], ""))
        self.assertFalse({"zweck", "erwartet", "notiz", "grund"} & set(zeile))
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", "AS-1", [self.datei("folge.txt", b"Transkript\n")]))
        with self.als("a1-po"):
            zeile = self.ok(backlog.lesen_voll(story))["aussenschritte"][0]
        self.assertEqual((zeile["status"], zeile["dateien"], zeile["ergebnis_ordner"]), ("abgeschlossen", ["folge.txt"], "laufzeit/aussen/AS-1/ergebnis"))

    def test_dashboard_und_status(self):
        ziel = self.ziel_bereit()
        vorher = dashboard._ampel(dashboard.stand())
        self.assertEqual(dashboard.stand()["aussenschritte"], [])
        self.ok(self.anlegen("stabs-agent", ziel))
        s = dashboard.stand()
        self.assertEqual([z["id"] for z in s["aussenschritte"]], ["AS-1"])
        self.assertFalse({"zweck", "erwartet", "notiz", "grund", "paket"} & set(s["aussenschritte"][0]))
        self.assertEqual(dashboard._ampel(s), vorher, "Ein offener Außenschritt ist kein Fehler")
        text = dashboard.unternehmen(s)
        self.assertIn("AS-1", text)
        self.assertNotIn("Merkwort", text)
        self.ok(self.mensch(aussen.ablehnen_mensch, "sparring", "AS-1", "kein Bedarf"))
        self.assertEqual(dashboard.stand()["aussenschritte"], [])


class Menschen(AussenTest):
    def setUp(self):
        super().setUp()
        self.ziel = self.ziel_bereit()
        self.quelle = self.paket("S-1")
        self.ok(self.anlegen("stabs-agent", self.ziel, paket=self.quelle))

    def test_menschenwege_nur_im_eigenen_terminal(self):
        for weg, argumente in ((aussen.beginnen_mensch, ()), (aussen.abschliessen_mensch, ([], "n")), (aussen.ablehnen_mensch, ("g",))):
            with self.subTest(weg=weg.__name__):
                self.nein(weg("gruender", "AS-1", *argumente), "nur_mensch_im_eigenen_terminal")
                nachweis = self.letzter(f"aussen.{weg.__name__}")
                # 0.14.0 (Baustein 2): Bis 0.13.0 stand der Versuch unter dem behaupteten `mensch:gruender`. Der Akteur kommt jetzt aus dem Kontext (hier der Stab
                # im Lauf), der behauptete Mensch steht nur in `daten.behauptet`.
                self.assertEqual((nachweis["ergebnis"], nachweis["agent"], nachweis["art_akteur"], nachweis["daten"].get("behauptet")), ("REFUSED", "stabs-agent", "agent", "gruender"))
                with mock.patch.dict(os.environ, {"CLAUDECODE": "1"}):
                    with self.als(None):
                        self.nein(weg("gruender", "AS-1", *argumente), "nur_mensch_im_eigenen_terminal")
                self.nein(self.mensch(weg, "max", "AS-1", *argumente), "kein_mensch")
        self.assertEqual(self.zeile("AS-1")["status"], "anfrage")

    def test_nur_gruender_beginnt_und_schliesst_ab(self):
        """E1 „alles nach außen immer mit Gruender“: Beginnen und Abschließen nur Gruender, das Sparring darf nur ablehnen."""
        antwort = self.nein(self.mensch(aussen.beginnen_mensch, "sparring", "AS-1"), "nur_gruender")
        self.assertIn("ablehnen", antwort["daten"]["ersatz"])
        self.assertEqual(self.letzter("aussen.beginnen_mensch")["agent"], "mensch:sparring")
        self.nein(self.mensch(aussen.abschliessen_mensch, "sparring", "AS-1", notiz="erledigt"), "nur_gruender")
        self.nein(self.mensch(aussen.abschliessen_mensch, "sparring", "AS-1", [self.datei("a.txt")]), "nur_gruender")
        self.assertEqual(self.zeile("AS-1")["status"], "anfrage")
        self.ok(self.mensch(aussen.beginnen_mensch, "gruender", "AS-1"))
        self.ok(self.mensch(aussen.ablehnen_mensch, "sparring", "AS-1", "doch nicht"))
        zeile = self.zeile("AS-1")
        self.assertEqual((zeile["status"], zeile["mensch"]), ("abgelehnt", "sparring"))
        self.assertEqual(self.letzter("aussen.ablehnen")["agent"], "mensch:sparring")

    def test_beginnen(self):
        daten = self.ok(self.mensch(aussen.beginnen_mensch, "gruender", "AS-1"))
        self.assertEqual((daten["status"], daten["paket_ordner"]), ("in_arbeit", "laufzeit/aussen/AS-1/paket"))
        zeile = self.zeile("AS-1")
        self.assertEqual((zeile["status"], zeile["mensch"]), ("in_arbeit", "gruender"))
        self.assertTrue(zeile["begonnen"])
        nachweis = self.letzter("aussen.beginnen")
        self.assertEqual((nachweis["agent"], nachweis["daten"]), ("mensch:gruender", {"id": "AS-1", "bezug": self.ziel}))
        antwort = self.nein(self.mensch(aussen.beginnen_mensch, "gruender", "AS-1"), "status_falsch")
        self.assertEqual(antwort["daten"]["status"], "in_arbeit")
        self.nein(self.mensch(aussen.beginnen_mensch, "gruender", "AS-7"), "aussenschritt_unbekannt")
        self.ok(self.anlegen("stabs-agent", self.ziel, zweck="Zweiter", paket=self.quelle))
        (aussen.ordner("AS-2") / "paket" / "README.md").write_text("verändert\n", encoding="utf-8")
        self.nein(self.mensch(aussen.beginnen_mensch, "gruender", "AS-2"), "paket_veraendert")
        self.assertEqual(self.zeile("AS-2")["status"], "anfrage")

    def test_abschliessen_verweigert(self):
        def nein(grund, dateien=None, notiz=""):
            antwort = self.nein(self.mensch(aussen.abschliessen_mensch, "gruender", "AS-1", dateien, notiz), grund)
            self.assertEqual(self.zeile("AS-1")["status"], "anfrage")
            self.assertFalse((aussen.ordner("AS-1") / "ergebnis").exists())
            self.assertEqual(sorted(p.name for p in aussen.wurzel().iterdir()), ["AS-1"], "kein .neu-*")
            return antwort

        nein("ergebnis_fehlt", [], " ")
        nein("text_zu_lang:notiz", [], "n" * 4001)
        self.nein(self.mensch(aussen.abschliessen_mensch, "gruender", "AS-9", notiz="n"), "aussenschritt_unbekannt")
        nein("zu_viele_dateien", [self.datei(f"d{n}.txt") for n in range(6)])
        nein("dateiname_ungueltig", [self.datei("a b.txt")])
        nein("dateiname_ungueltig", [self.datei(".versteckt")])
        nein("dateiname_ungueltig", [self.datei("x.tmp")])
        nein("dateiname_doppelt", [self.datei("a.txt"), self.datei("a.txt")])
        nein("dateiname_doppelt", [self.datei("Folge.txt"), self.datei("folge.txt")])  # auf macOS und Windows dieselbe Datei
        for dateien, nummer in (([self.datei("ok.txt"), self.datei(schluessel_text() + ".txt")], 2), ([self.datei(schluessel_text() + ".txt")] * 2, 1)):
            antwort = nein("dateiname_scan", dateien)  # vor allen anderen Prüfungen je Datei, auch vor dateiname_doppelt
            self.assertEqual(antwort["daten"], {"nummer": nummer})
            self.assertNotIn(schluessel_text(), json.dumps(antwort))
        nein("datei_fehlt", [str(self.fremder_ordner() / "fehlt.txt")])
        ordner = self.fremder_ordner() / "ordner"
        ordner.mkdir()
        nein("datei_keine_datei", [str(ordner)])
        if kann_fifo():
            fifo = self.fremder_ordner() / "fifo.txt"
            os.mkfifo(fifo)
            nein("datei_keine_datei", [str(fifo)])
        if rechte_wirken():
            gesperrt = Path(self.datei("gesperrt.txt"))
            os.chmod(gesperrt, 0)
            self.addCleanup(os.chmod, gesperrt, 0o644)
            nein("datei_unlesbar", [str(gesperrt)])
        ziel = self.datei("ziel.txt")
        link = self.fremder_ordner() / "link.txt"
        link.symlink_to(ziel)
        if getattr(os, "O_NOFOLLOW", 0):
            nein("datei_symlink", [str(link)])
        with mock.patch.object(aussen, "ERGEBNIS_MAX_BYTES", 3):
            nein("ergebnis_zu_gross", [self.datei("gross.txt", b"vier")])
        antwort = nein("ergebnis_scan", [self.datei("log.txt", f"Pfad {fremder_pfad()}\n".encode())])
        self.assertEqual(antwort["daten"]["treffer"], [{"datei": "log.txt", "arten": ["absoluter_pfad"]}])
        antwort = nein("ergebnis_scan", [self.datei("k.txt", schluessel_text().encode())])
        self.assertNotIn(schluessel_text(), json.dumps(antwort))
        # Aufgelöster Ort in der Firma nur unter werkstatt/ oder produkte/; nichts, was nach Geheimnis aussieht
        anker = self.home / "laufzeit" / "pruefung" / "anker"
        anker.mkdir(parents=True)
        (anker / "a1.txt").write_text("Anker\n", encoding="utf-8")
        (self.home / "notiz.txt").write_text("n\n", encoding="utf-8")
        antwort = nein("datei_in_der_firma", [str(anker / "a1.txt")])
        self.assertEqual(antwort["daten"]["erlaubt"], ["werkstatt", "produkte"])
        nein("datei_in_der_firma", [str(self.home / "notiz.txt")])
        nein("datei_in_der_firma", [str(self.home / "werkstatt" / ".." / "notiz.txt")])
        umweg = self.fremder_ordner() / "umweg.txt"
        umweg.symlink_to(anker / "a1.txt")
        nein("datei_in_der_firma", [str(umweg)])
        relativ_aus_firma = os.path.relpath(anker / "a1.txt")
        nein("datei_in_der_firma", [relativ_aus_firma])
        hart = self.home / "werkstatt" / "S-1" / "x.txt"  # harter Link aus der Werkstatt auf den Anker: besteht realpath, nicht aber die Zahl der Links
        os.link(anker / "a1.txt", hart)
        self.assertEqual(nein("datei_hardlink", [str(hart)])["daten"]["datei"], "x.txt")
        hart.unlink()
        nein("datei_geheim", [self.datei("id.pem", b"x")])
        nein("datei_geheim", [self.datei("server.key", b"x")])
        nein("datei_geheim", [self.datei("ID.PEM", b"x")])
        geheim = self.fremder_ordner() / ".ssh"
        geheim.mkdir()
        (geheim / "id_ed25519").write_bytes(b"x")
        nein("datei_geheim", [str(geheim / "id_ed25519")])
        paket = aussen.ordner("AS-1") / "paket" / "README.md"
        alt = paket.read_bytes()
        paket.write_bytes(b"anders\n")
        nein("paket_veraendert", [self.datei("ok.txt")])
        paket.write_bytes(alt)
        # Aus der Werkstatt ist erlaubt.
        erlaubt = self.home / "werkstatt" / "S-1" / "ergebnis.txt"
        erlaubt.write_text("Ergebnis\n", encoding="utf-8")
        daten = self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", "AS-1", [str(erlaubt)]))
        self.assertEqual([d["datei"] for d in daten["dateien"]], ["ergebnis.txt"])
        antwort = self.nein(self.mensch(aussen.abschliessen_mensch, "gruender", "AS-1", notiz="noch einmal"), "status_falsch")
        self.assertEqual(antwort["daten"]["status"], "abgeschlossen")
        self.nein(self.mensch(aussen.ablehnen_mensch, "gruender", "AS-1", "zu spät"), "status_falsch")

    def test_firma_in_anderer_schreibung(self):
        """Auf macOS und Windows ist die Firma in anderer Schreibung derselbe Ordner. Die Plattform erkennt sie am Ordner, nicht am Text des Pfads."""
        anker = self.home / "laufzeit" / "pruefung" / "anker"
        anker.mkdir(parents=True)
        (anker / "a1.txt").write_text("Anker\n", encoding="utf-8")
        anders = str(anker / "a1.txt").swapcase()
        if not os.path.exists(anders):  # Dateisystem unterscheidet Groß- und Kleinschreibung: der andere Text nennt keine Datei, nichts wird abgelegt
            self.nein(self.mensch(aussen.abschliessen_mensch, "gruender", "AS-1", [anders]), "datei_fehlt")
            self.assertFalse((aussen.ordner("AS-1") / "ergebnis").exists())
            return
        self.nein(self.mensch(aussen.abschliessen_mensch, "gruender", "AS-1", [anders]), "datei_in_der_firma")
        self.assertFalse((aussen.ordner("AS-1") / "ergebnis").exists())
        erlaubt = self.home / "werkstatt" / "S-1" / "ergebnis.txt"
        erlaubt.write_text("Ergebnis\n", encoding="utf-8")
        daten = self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", "AS-1", [str(erlaubt).swapcase()]))
        self.assertEqual([d["datei"] for d in daten["dateien"]], ["ERGEBNIS.TXT"])

    def test_ablehnen(self):
        self.nein(self.mensch(aussen.ablehnen_mensch, "gruender", "AS-1"), "pflichtfeld_leer:grund")
        self.nein(self.mensch(aussen.ablehnen_mensch, "gruender", "AS-1", "g" * 4001), "text_zu_lang:grund")
        self.nein(self.mensch(aussen.ablehnen_mensch, "gruender", "AS-5", "Grund"), "aussenschritt_unbekannt")
        self.assertEqual(self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", "AS-1", "Merkwort-Grund-7"))["status"], "abgelehnt")
        zeile = self.zeile("AS-1")
        self.assertEqual((zeile["status"], zeile["grund"], zeile["mensch"]), ("abgelehnt", "Merkwort-Grund-7", "gruender"))
        nachweis = self.letzter("aussen.ablehnen")
        self.assertEqual(len(nachweis["daten"]["grund_sha256"]), 64)
        self.assertNotIn("Merkwort-Grund-7", json.dumps(nachweis, ensure_ascii=False))
        self.nein(self.mensch(aussen.abschliessen_mensch, "gruender", "AS-1", notiz="n"), "status_falsch")
        self.nein(self.mensch(aussen.beginnen_mensch, "gruender", "AS-1"), "status_falsch")
        self.nein(self.mensch(aussen.ablehnen_mensch, "gruender", "AS-1", "noch einmal"), "status_falsch")
        self.assertEqual(self.nachrichten("AS-1"), [{"von": "mensch:gruender", "an": "stabs-agent", "code": "auftrag_an", "decke": "auto"}])

    def test_abschliessen_nur_notiz_und_decke_auto(self):
        daten = self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", "AS-1", notiz="Indexiert"))
        self.assertEqual((daten["ergebnis_ordner"], daten["dateien"]), ("", []))
        self.assertFalse((aussen.ordner("AS-1") / "ergebnis").exists())
        self.assertEqual(self.nachrichten("AS-1"), [{"von": "mensch:gruender", "an": "stabs-agent", "code": "auftrag_an", "decke": "auto"}])
        feature =self.feature_bereit(self.ziel)
        entwurf = self.story_entwurf(feature)
        self.ok(self.anlegen("a1-po", entwurf, zweck="Am Entwurf"))
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", "AS-2", notiz="ok"))
        self.assertEqual(self.nachrichten("AS-2"), [{"von": "mensch:gruender", "an": "a1-po", "code": "auftrag_an", "decke": "auto"}])
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(entwurf, "s1", "Test grün", "urteil"))
            self.ok(backlog.bereit_setzen(entwurf))
        self.assertEqual(self.eintrag(entwurf)["status"], "bereit")
        self.ok(self.anlegen("a1-po", entwurf, zweck="An bereit"))
        self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", "AS-3", "nein"))
        self.assertEqual(self.nachrichten("AS-3")[0]["decke"], "auto")


class Ergebnis(AussenTest):
    def test_abschliessen_legt_ergebnis_ab(self):
        story, _ = self.story_gezogen("a1-autor-1")
        antwort = self.ok(self.anlegen("a1-autor-1", story, paket=self.paket(story)))
        self.assertIn("bericht_abgeben", antwort["hinweis"])
        audio, text = self.datei("folge-1.mp3", b"ID3 Audio"), self.datei("folge-1.txt", "Transkript\n".encode())
        daten = self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", "AS-1", [audio, text], "Länge 18 min, Merkwort-Notiz-7"))
        self.assertEqual((daten["status"], daten["ergebnis_ordner"]), ("abgeschlossen", "laufzeit/aussen/AS-1/ergebnis"))
        ablage = aussen.ordner("AS-1") / "ergebnis"
        for quelle in (audio, text):
            ziel = ablage / Path(quelle).name
            self.assertEqual(ziel.read_bytes(), Path(quelle).read_bytes())
            self.assertEqual(self.ausfuehrbar(ziel), 0)
        zeile = self.zeile("AS-1")
        self.assertEqual(zeile["status"], "abgeschlossen")
        self.assertEqual([(d["datei"], len(d["sha256"])) for d in json.loads(zeile["ergebnis"])], [("folge-1.mp3", 64), ("folge-1.txt", 64)])
        nachweis = self.letzter("aussen.abschliessen")
        self.assertEqual(nachweis["agent"], "mensch:gruender")
        self.assertEqual(nachweis["daten"]["dateien"], json.loads(zeile["ergebnis"]))
        self.assertEqual(len(nachweis["daten"]["notiz_sha256"]), 64)
        kette = kern.nachweis_pfad().read_text(encoding="utf-8")
        self.assertNotIn("Merkwort-Notiz-7", kette)
        for pfad in (str(Path(audio).parent), str(Path(audio).resolve().parent), str(self.home)):
            self.assertNotIn(pfad, kette)
            self.assertNotIn(pfad, json.dumps(zeile, ensure_ascii=False))
        self.assertEqual(self.nachrichten("AS-1"), [{"von": "mensch:gruender", "an": "a1-autor-1", "code": "info.system.notice", "decke": "ask"}])

    def test_ohne_aussenschritt_bleiben_auftraege_gleich(self):
        story, _ = self.story_gezogen("a1-autor-1")
        with kern.lesen() as db:
            self.assertEqual(aussen.hinweis(db, story), "")
        self.ok(self.anlegen("a1-autor-1", story))
        with kern.lesen() as db:
            self.assertEqual(aussen.hinweis(db, story), "", "solange er offen ist")
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", "AS-1", notiz="fertig"))
        with kern.lesen() as db:
            text = aussen.hinweis(db, story)
        self.assertIn("AS-1", text)
        self.assertIn("aussenschritt_zeigen", text)

    def test_ziehen_verweigert_bei_offenem_aussenschritt(self):
        story, _ = self.story_gezogen("a1-autor-1")
        self.ok(self.anlegen("a1-autor-1", story))
        ablauf = kern.zeit_lesen(self.eintrag(story)["claim_ablauf"])
        with mock.patch.object(kern, "jetzt", return_value=ablauf + timedelta(minutes=1)):
            with self.als("a1-autor-2"):
                antwort = self.nein(backlog.ziehen(story), "aussenschritt_offen")
            self.assertEqual(antwort["daten"]["aussenschritt"], "AS-1")
            self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", "AS-1", "geht ohne"))
            with self.als("a1-autor-2"):  # 0.13.0, Block 1: Der Claim ruhte beim Warten und gilt nach dem Ende wieder (aussen._claim_nach_warten).
                self.nein(backlog.ziehen(story), "bereits_gezogen")
        neu = kern.zeit_lesen(self.eintrag(story)["claim_ablauf"])
        with mock.patch.object(kern, "jetzt", return_value=neu + timedelta(minutes=1)), self.als("a1-autor-2"):
            self.ok(backlog.ziehen(story))

    def test_abnahme_wartet_auf_aussenschritt(self):
        """Blinde Prüfung 0.11.0 (B2), Eintrag 052, Punkt 8: Ein offener Außenschritt hält auch die Abnahme an, an der Story (T-PO, sonst spulte sie den
        Hauptzweig vor) und am Feature (E-PO), angefragt wie offen begonnen. Nach dem Abschluss oder der Ablehnung geht die Abnahme."""
        story = self.story_berichtet()
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))
        self.ok(self.anlegen("a1-po", story, art="review", zweck="Security-Review von außen"))
        with self.als("a1-po"):
            antwort = self.nein(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)), "aussenschritt_offen")
        self.assertEqual(antwort["daten"]["aussenschritt"], "AS-1")
        self.ok(self.mensch(aussen.beginnen_mensch, "gruender", "AS-1"))
        with self.als("a1-po"):
            self.nein(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)), "aussenschritt_offen")
        self.assertEqual(self.eintrag(story)["status"], "geprueft_aussen")
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", "AS-1", notiz="keine Befunde"))
        with self.als("a1-po"):
            self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))
        feature = self.eintrag(story)["parent"]
        self.ok(self.anlegen("einheit-a-po", feature, art="probe", zweck="Docker-Probe der Anleitung"))
        with self.als("einheit-a-po"):
            self.assertEqual(self.nein(backlog.abnehmen(feature), "aussenschritt_offen")["daten"]["aussenschritt"], "AS-2")
        self.assertEqual(self.eintrag(feature)["status"], "bereit")
        self.ok(self.mensch(aussen.ablehnen_mensch, "sparring", "AS-2", "nicht nötig"))
        with self.als("einheit-a-po"):
            self.ok(backlog.abnehmen(feature, messungen=self.feature_messungen(feature)))

    def test_ziel_und_epic_abnahme_wartet_auf_aussenschritt(self):
        """Prüfung der Korrekturen 0.11.0, Eintrag 052, Punkt 8: Auch Gruender und das Sparring nehmen ein Epic oder Ziel nicht ab, solange daran ein
        Außenschritt offen ist, angefragt wie begonnen. Nach dem Abschluss oder der Ablehnung geht die Abnahme."""
        ziel = self.ziel_bereit()
        epic = self.ok(self.mensch(backlog.epic_anlegen_mensch, "gruender", ziel, "Epic", "Kunden", "Nutzen", "Lücke", "hoch",
                                   [{"schluessel": "e1", "messbar": "da", "pruefart": "urteil"}]))["id"]
        feature = self.feature_bereit(epic)
        with kern.transaktion() as db:  # Den Weg der Story bis zur Abnahme des Features prüft test_abnahme_wartet_auf_aussenschritt.
            db.execute("UPDATE eintraege SET status = 'abgenommen', abgenommen_von = 'einheit-a-po' WHERE id = ?", (feature,))
        self.ok(self.anlegen("einheit-a-po", epic, art="messung", zweck="SEO-Daten zum Epic"))
        antwort = self.nein(self.mensch(backlog.ziel_abnehmen_mensch, "gruender", epic), "aussenschritt_offen")
        self.assertEqual(antwort["daten"]["aussenschritt"], "AS-1")
        self.ok(self.mensch(aussen.beginnen_mensch, "gruender", "AS-1"))
        self.nein(self.mensch(backlog.ziel_abnehmen_mensch, "sparring", epic), "aussenschritt_offen")
        self.assertEqual(self.eintrag(epic)["status"], "bereit")
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", "AS-1", notiz="Position 3"))
        self.ziel_messen(epic)  # 0.16.6, Befund 11
        self.assertEqual(self.ok(self.mensch(backlog.ziel_abnehmen_mensch, "gruender", epic))["status"], "abgenommen")
        self.ok(self.anlegen("stabs-agent", ziel, art="review", zweck="Review des Ziels von außen"))
        self.assertEqual(self.nein(self.mensch(backlog.ziel_abnehmen_mensch, "gruender", ziel), "aussenschritt_offen")["daten"]["aussenschritt"], "AS-2")
        self.assertEqual(self.eintrag(ziel)["status"], "bereit")
        self.ok(self.mensch(aussen.ablehnen_mensch, "sparring", "AS-2", "nicht nötig"))
        self.ziel_messen(ziel)  # 0.16.6, Befund 11
        self.assertEqual(self.ok(self.mensch(backlog.ziel_abnehmen_mensch, "sparring", ziel))["status"], "abgenommen")

    def test_scan_der_sicherung_bleibt_leer(self):
        story, _ = self.story_gezogen("a1-autor-1")
        self.ok(self.anlegen("a1-autor-1", story, paket=self.paket(story)))
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", "AS-1", [self.datei("bericht.md", b"# Bericht\n")]))
        self.assertEqual(sicherung.scan_dateien(kern.laufzeit() / "aussen"), [])


class Intern(AussenTest):
    def test_anlegen_intern_ohne_identitaet(self):
        """0.13.0, Block 7: Die Plattform legt einen Außenschritt in einer offenen Transaktion an, ohne Agentenidentität, Anlegerecht und Paket. Er zählt nicht
        gegen die Grenze je Ziel und Art (S-442), ein offener mit gleichem Bezug und Kriterium ist ein Duplikat, und den Abschluss erfährt der E-PO der Einheit, am Ziel der Stab."""
        feature_id = self.feature_bereit()
        ziel = self.eintrag(feature_id)["parent"]
        kern.konfiguration_setzen(**{aussen.OFFEN_SCHLUESSEL: 5})
        for i in range(5):
            self.ok(self.anlegen("stabs-agent", ziel, zweck=f"Zweck {i}"))
        self.nein(self.anlegen("stabs-agent", ziel, zweck="einer zu viel"), "zu_viele_offen")
        verworfen = self.ziel_bereit()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (verworfen,))
        with self.als("gibt-es-nicht"), kern.transaktion() as db:
            am_feature = aussen.anlegen_intern(db, "messung", feature_id, "Ladezeit messen", "Wert", kriterium=f"{feature_id}:f2", faellig="PL-1/E1")
            am_ziel = aussen.anlegen_intern(db, "messung", ziel, "x" * (aussen.TEXT_MAX + 50), "Wert", kriterium=f"{ziel}:k1", faellig="PL-1/E2")
            doppelt = aussen.anlegen_intern(db, "messung", feature_id, "anders", "Wert", kriterium=f"{feature_id}:f2", faellig="PL-2/E1")
            ohne = [aussen.anlegen_intern(db, "messung", bezug, "z", "e", kriterium=f"{bezug}:k1") for bezug in ("F-99", verworfen)]
        self.assertEqual((am_feature, am_ziel, doppelt, ohne), ({"id": "AS-6", "neu": True}, {"id": "AS-7", "neu": True}, {"id": "AS-6", "neu": False}, [None, None]))
        zeile = self.zeile("AS-6")
        self.assertEqual((zeile["von"], zeile["bediener"], zeile["paket"], zeile["paket_dateien"], zeile["status"], zeile["kriterium"], zeile["faellig"]),
                         ("planung", "gruender", "", "[]", "anfrage", f"{feature_id}:f2", "PL-1/E1"))
        self.assertEqual(len(self.zeile("AS-7")["zweck"]), aussen.TEXT_MAX)
        nachweis = self.letzter("aussen.anlegen_intern")
        self.assertEqual((nachweis["agent"], nachweis["daten"]), ("planung", {"id": "AS-7", "art": "messung", "bezug": ziel, "bediener": "gruender",
                                                                             "kriterium": f"{ziel}:k1", "faellig": "PL-1/E2", "wirkung": "keine"}))
        with self.assertRaises(ValueError):  # Fehler im Aufrufer, kein Fall für einen Menschen
            with kern.transaktion() as db:
                aussen.anlegen_intern(db, "messung", feature_id, "z", "e", von="a1-po", kriterium="x")
        self.nein(self.anlegen("stabs-agent", ziel, zweck="immer noch zu viel"), "zu_viele_offen")
        with self.als("a1-po"):
            zeilen = self.ok(backlog.lesen_voll(feature_id))["aussenschritte"]
        self.assertEqual([(z["id"], z["kriterium"], z["faellig"]) for z in zeilen], [("AS-6", f"{feature_id}:f2", "PL-1/E1")])
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", "AS-6", notiz="1,4 s"))
        self.ok(self.mensch(aussen.ablehnen_mensch, "sparring", "AS-7", "nicht nötig"))
        self.assertEqual([(n["an"], n["decke"]) for n in self.nachrichten("AS-6") + self.nachrichten("AS-7")], [("einheit-a-po", "auto"), ("stabs-agent", "auto")])


class Takt(LauferTest, AussenTest):
    def setUp(self):
        super().setUp()
        self.budget()

    def arbeit_an(self, gegenstand):
        arbeit, uebersprungen = takt.faellige_arbeit()
        return [a for a in arbeit if a["gegenstand"] == gegenstand], [u for u in uebersprungen if u["gegenstand"] == gegenstand]

    def test_takt_wartet_auf_aussenschritt(self):
        story, _ = self.story_gezogen("a1-autor-1")
        arbeit, _ = self.arbeit_an(story)
        self.assertEqual([(a["art"], a["agent"]) for a in arbeit], [("umsetzung", "a1-autor-1")], "ohne Außenschritt weckt der Takt den Claim-Inhaber")
        self.ok(self.anlegen("a1-autor-1", story))
        arbeit, uebersprungen = self.arbeit_an(story)
        self.assertEqual(arbeit, [])
        self.assertEqual(uebersprungen, [{"gegenstand": story, "grund": "aussenschritt", "aussenschritt": "AS-1"}])
        self.ok(self.mensch(aussen.beginnen_mensch, "gruender", "AS-1"))
        self.assertEqual(self.arbeit_an(story)[0], [], "auch in_arbeit wartet die Story")
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", "AS-1", notiz="fertig"))
        arbeit, uebersprungen = self.arbeit_an(story)
        self.assertEqual([(a["art"], a["agent"]) for a in arbeit], [("umsetzung", "a1-autor-1")])
        self.assertIn("AS-1", arbeit[0]["auftrag"])
        self.assertIn("aussenschritt_zeigen", arbeit[0]["auftrag"])
        self.assertEqual(uebersprungen, [])

    def test_takt_zaehlt_nach_dem_warten_neu(self):
        story, _ = self.story_gezogen("a1-autor-1")
        zustand = self.arbeit_an(story)[0][0]["zustand"]
        with kern.transaktion() as db:
            db.execute("INSERT INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, ?, 2, 0)", (f"umsetzung::{story}", zustand))
        self.ok(self.anlegen("a1-autor-1", story))
        daten = self.ok(takt.einmal())
        self.assertNotIn(story, [g["gegenstand"] for g in daten["gestartet"]])
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM takt_versuche WHERE schluessel = ?", (f"umsetzung::{story}",)).fetchone())
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", "AS-1", notiz="fertig"))
        arbeit, _ = self.arbeit_an(story)
        self.assertEqual(len(arbeit), 1)
        self.assertFalse(arbeit[0].get("steht"))
        self.assertNotIn(f"umsetzung::{story}", takt.ohne_wirkung())

    def test_takt_nach_abgelaufenem_claim(self):
        story, _ = self.story_gezogen("a1-autor-1")
        self.ok(self.anlegen("a1-autor-1", story))
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", "AS-1", notiz="fertig"))
        ablauf = kern.zeit_lesen(self.eintrag(story)["claim_ablauf"])
        with mock.patch.object(kern, "jetzt", return_value=ablauf + timedelta(minutes=1)):
            arbeit, _ = self.arbeit_an(story)
        self.assertEqual(len(arbeit), 1)
        self.assertEqual(arbeit[0]["art"], "umsetzung")
        self.assertIn(arbeit[0]["agent"], ("a1-autor-1", "a1-autor-2"))
        self.assertTrue(arbeit[0]["auftrag"].startswith(takt._auftrag_ut(story)))
        with kern.lesen() as db:
            self.assertTrue(arbeit[0]["auftrag"].endswith(aussen.hinweis(db, story)))
        self.assertIn("AS-1", arbeit[0]["auftrag"])

    def test_takt_feature_abnahme_wartet(self):
        self.budget(einheit="pruefzelle")
        feature = self.feature_bereit()
        self.story_abgenommen(feature)
        arbeit, _ = self.arbeit_an(feature)
        self.assertEqual([a["art"] for a in arbeit], ["feature_abnahme"])
        self.ok(self.anlegen("einheit-a-po", feature, art="probe", zweck="Docker-Probe der Anleitung"))
        arbeit, uebersprungen = self.arbeit_an(feature)
        self.assertEqual(arbeit, [])
        self.assertEqual(uebersprungen, [{"gegenstand": feature, "grund": "aussenschritt", "aussenschritt": "AS-1"}])
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", "AS-1", [self.datei("probe.log", b"ok\n")]))
        self.assertEqual([a["art"] for a in self.arbeit_an(feature)[0]], ["feature_abnahme"])
        self.assertEqual(self.nachrichten("AS-1")[0]["decke"], "auto", "an einem Feature weckt nur der Eingang")

    def test_wartezeit_gebucht(self):
        story, _ = self.story_gezogen("a1-autor-1")
        self.ok(self.anlegen("a1-autor-1", story))
        self.ok(takt.einmal())
        with kern.lesen() as db:
            self.assertIsNotNone(db.execute("SELECT 1 FROM wartezeiten WHERE gegenstand = ? AND grund = 'aussenschritt'", (story,)).fetchone())

    def test_zurueckgeben_mit_offenem_aussenschritt(self):
        """Zurückgeben bleibt erlaubt. Der Außenschritt bleibt an der Story und geht an den nächsten Claim-Inhaber.
        0.13.0, Block 1 (e052-35): Die Rückgabe in der Wartezeit setzt keine Rückgabe-Marke; der Takt vergibt die Story nach dem Abschluss selbst, auch wieder an
        den T-UT, der zurückgab. Die Nachricht an ihn hat darum Decke ask und weckt keinen zweiten Lauf.
        S-468 (H-37, E1 des Gründers 03.12.): geänderte Testerwartung. Die Rückgabe in der Wartezeit zählt jetzt als Runde (vorher `warte_rueckgaben` 1)."""
        story, _ = self.story_gezogen("a1-autor-1")
        self.ok(self.anlegen("a1-autor-1", story))
        with self.als("a1-autor-1"):
            self.ok(backlog.zurueckgeben(story, "brauche das Ergebnis, mache danach nicht weiter"))
        zeile = self.zeile("AS-1")
        self.assertEqual((zeile["status"], zeile["bezug"]), ("anfrage", story))
        arbeit, uebersprungen = self.arbeit_an(story)
        self.assertEqual(arbeit, [])
        self.assertEqual(uebersprungen[0]["grund"], "aussenschritt")
        with self.als("a1-autor-2"):
            self.nein(backlog.ziehen(story), "aussenschritt_offen")
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", "AS-1", [self.datei("folge.txt", b"Text\n")]))
        self.assertEqual(self.nachrichten("AS-1"), [{"von": "mensch:gruender", "an": "a1-autor-1", "code": "info.system.notice", "decke": "ask"}])
        self.assertNotIn(("eingang", "a1-autor-1"), [(a["art"], a["agent"]) for a in takt.faellige_arbeit()[0]], "OFFEN.md, e052-35 (erledigt mit Block 1)")
        arbeit, _ = self.arbeit_an(story)
        self.assertEqual([(a["art"], a["agent"], a.get("aussen")) for a in arbeit], [("umsetzung", "a1-autor-1", ["AS-1"])],
                         "ohne Rückgabe-Marke bekommt sie wieder der erste T-UT, einmal ohne Versuchszähler")
        self.assertIn("AS-1", arbeit[0]["auftrag"])
        self.assertEqual((self.eintrag(story)["runde"], self.eintrag(story)["warte_rueckgaben"]), (2, 0))
        self.assertEqual(backlog.gezaehlte_runden(self.eintrag(story)), 2, "S-468 (H-37): die Rückgabe im Warten zählt als Runde")
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(story))
            eintrag = self.ok(backlog.lesen_voll(story))
        self.assertEqual([(z["id"], z["status"], z["dateien"]) for z in eintrag["aussenschritte"]], [("AS-1", "abgeschlossen", ["folge.txt"])])


# --- 0.13.0, Block 4: Der Architekt bedient (Mandat 0.5, Eintrag 058) ------------

ARCHITEKT = "unternehmensarchitekt"
REPO = Path(__file__).resolve().parents[2]


class Architekt(AussenTest):
    """Richtung Gruender (2026-11-13): „vier Arten, auch ablehnen. werkzeug, messung, review, probe; beginnen, abschließen und ablehnen, auch im beauftragten Lauf;
    nie bei Merge, Go oder Budget, das prüft der Code; täglich ein Protokoll in Gruenders Eingang.“"""

    def setUp(self):
        super().setUp()
        self.ziel = self.ziel_bereit()

    def schritt(self, art="probe", zweck="Docker-Probe der Anleitung", erwartet="Log der Probe", bezug=None):
        return self.ok(self.anlegen("stabs-agent", bezug or self.ziel, zweck=zweck, art=art, erwartet=erwartet))["id"]

    def architekt_datei(self, name="probe.log", inhalt=b"Probe gruen\n", ordner="probe"):
        pfad = self.home / "werkstatt" / "architekt" / ordner / name
        pfad.parent.mkdir(parents=True, exist_ok=True)
        pfad.write_bytes(inhalt)
        return f"werkstatt/architekt/{ordner}/{name}"

    def test_architekt_beginnt_und_schliesst_probe_ab(self):
        kennung = self.schritt()
        datei = self.architekt_datei()
        with self.als(ARCHITEKT):  # im beauftragten Lauf (COASE_RUN gesetzt)
            daten = self.ok(aussen.aussenschritt_beginnen(kennung))
            self.assertEqual(daten["status"], "in_arbeit")
            zeile = self.zeile(kennung)
            self.assertEqual((zeile["status"], zeile["bedient_von"], zeile["mensch"]), ("in_arbeit", ARCHITEKT, None))
            self.assertEqual(self.letzter("aussen.beginnen")["agent"], ARCHITEKT)
            daten = self.ok(aussen.aussenschritt_abschliessen(kennung, [datei], "Probe grün, 3 Schritte"))
        self.assertEqual((daten["status"], daten["ergebnis_ordner"]), ("abgeschlossen", f"laufzeit/aussen/{kennung}/ergebnis"))
        ablage = aussen.ordner(kennung) / "ergebnis" / "probe.log"
        self.assertEqual(ablage.read_bytes(), b"Probe gruen\n")
        self.assertEqual(self.ausfuehrbar(ablage), 0)
        zeile = self.zeile(kennung)
        self.assertEqual((zeile["status"], zeile["bedient_von"], zeile["mensch"], zeile["notiz"]), ("abgeschlossen", ARCHITEKT, None, "Probe grün, 3 Schritte"))
        nachweis = self.letzter("aussen.abschliessen")
        self.assertEqual((nachweis["agent"], nachweis["daten"]["dateien"]), (ARCHITEKT, json.loads(zeile["ergebnis"])))
        self.assertEqual(self.nachrichten(kennung), [{"von": ARCHITEKT, "an": "stabs-agent", "code": "auftrag_an", "decke": "auto"}])
        with self.als(ARCHITEKT):
            self.nein(aussen.aussenschritt_abschliessen(kennung, notiz="noch einmal"), "status_falsch")
        # In der Session mit Gruender (ohne COASE_RUN) ebenso, und ohne Beginnen direkt abschließen
        zweiter = self.schritt(zweck="Zweite Probe der Anleitung")
        with self.als_sitzung(ARCHITEKT):
            self.ok(aussen.aussenschritt_abschliessen(zweiter, notiz="läuft"))
        self.assertEqual(self.zeile(zweiter)["bedient_von"], ARCHITEKT)
        self.assertEqual(sicherung.scan_dateien(kern.laufzeit() / "aussen"), [])

    def test_architekt_lehnt_messung_ab(self):
        kennung = self.schritt(art="messung", zweck="Ladezeit der Startseite messen", erwartet="Wert in Sekunden")
        with self.als(ARCHITEKT):
            self.nein(aussen.aussenschritt_ablehnen(kennung, " "), "pflichtfeld_leer:grund")
            self.assertEqual(self.ok(aussen.aussenschritt_ablehnen(kennung, "Merkwort-Grund-8: Seite noch nicht online"))["status"], "abgelehnt")
            self.nein(aussen.aussenschritt_ablehnen(kennung, "noch einmal"), "status_falsch")
            self.nein(aussen.aussenschritt_beginnen(kennung), "status_falsch")
        zeile = self.zeile(kennung)
        self.assertEqual((zeile["status"], zeile["bedient_von"], zeile["mensch"], zeile["grund"]),
                         ("abgelehnt", ARCHITEKT, None, "Merkwort-Grund-8: Seite noch nicht online"))
        nachweis = self.letzter("aussen.ablehnen")
        self.assertEqual(nachweis["agent"], ARCHITEKT)
        self.assertNotIn("Merkwort-Grund-8", kern.nachweis_pfad().read_text(encoding="utf-8"))
        self.assertEqual([n["von"] for n in self.nachrichten(kennung)], [ARCHITEKT])
        # Auch eine Messung, die die Plattform anlegt („misst der Architekt“, Block 7): Die Nachricht geht an den Stab (Ziel ohne Einheit).
        with kern.transaktion() as db:
            intern = aussen.anlegen_intern(db, "messung", self.ziel, "misst der Architekt: Seitenaufrufe", "Zahl", kriterium=f"{self.ziel}:k1", faellig="PL-1/E1")
        with self.als(ARCHITEKT):
            self.ok(aussen.aussenschritt_abschliessen(intern["id"], notiz="1200 Aufrufe", status="erfuellt", wert="1200"))  # 0.15.0, Baustein c
        self.assertEqual(self.nachrichten(intern["id"]), [{"von": ARCHITEKT, "an": "stabs-agent", "code": "auftrag_an", "decke": "auto"}])

    def test_architekt_sonstiges_verweigert(self):
        sonstiges = self.schritt(art="sonstiges", zweck="Vertrag beim Anbieter kündigen")
        datei = self.architekt_datei()
        with self.als(ARCHITEKT):
            for antwort in (aussen.aussenschritt_beginnen(sonstiges), aussen.aussenschritt_abschliessen(sonstiges, [datei], "erledigt"),
                            aussen.aussenschritt_ablehnen(sonstiges, "nicht nötig")):
                daten = self.nein(antwort, "nicht_architekt_art")["daten"]
                self.assertEqual((daten["art"], daten["erlaubt"]), ("sonstiges", ["werkzeug", "messung", "review", "probe"]))
                self.assertIn("--mensch gruender", daten["ersatz"])
        zeile = self.zeile(sonstiges)
        self.assertEqual((zeile["status"], zeile["bedient_von"]), ("anfrage", ""))
        self.assertFalse((aussen.ordner(sonstiges) / "ergebnis").exists())
        with mock.patch.object(aussen, "ARTEN", (*aussen.ARTEN, "go")):  # eine künftige Art, etwa go: die Liste ist eine Positivliste
            # 0.13.0, Block 9: Ein go-Schritt braucht ein Paket (go_ohne_paket). Prüfung zu 0.13.0 (R4-3): Das Paket stammt aus dem Arbeitsbaum einer Story
            # des Bezugs; das Ziel hier hat keine. Für die Positivliste reicht ein go-Schritt ohne Paket, direkt angelegt (sonst unverändert).
            with kern.transaktion() as db:
                go = aussen.anlegen_intern(db, "go", self.ziel, "Freigabe der Etappe einholen", "Log der Probe", kriterium=f"{self.ziel}:k1")["id"]
            with self.als(ARCHITEKT):
                self.nein(aussen.aussenschritt_beginnen(go), "nicht_architekt_art")
        self.ok(self.mensch(aussen.beginnen_mensch, "gruender", sonstiges))  # Gruender bedient weiter jede Art

    def test_architekt_budget_oder_go_im_zweck_wird_nur_protokolliert(self):
        """S-444 (A-k5, R-26): Bis dahin verweigerte jedes dieser Wörter (ausserhalb_mandat). Jetzt steht der Treffer nur in der Kette; die Grenze hängt an
        Daten (tests/test_mandat_verben.py). Die genannte Freigabe bleibt eine Grenze."""
        import freigabe
        for nummer, (zweck, erwartet, feld, wort) in enumerate((
                ("Go für die Veröffentlichung einholen", "Ja oder Nein", "zweck", "go"), ("Go-Live der Seite prüfen", "Log", "zweck", "go"),
                ("Branch nach dem Merge prüfen", "Log", "zweck", "merge"), ("Probe der Anleitung", "Stand ist gemergt", "erwartet", "merge"),
                ("Zielbudget gegen die Rechnung messen", "Betrag", "zweck", "budget"), ("SEO-Daten holen", "Budget-Freigabe", "erwartet", "budget"))):
            with self.subTest(zweck=zweck, erwartet=erwartet):
                kennung = self.schritt(art="messung", zweck=f"{zweck} {nummer}", erwartet=erwartet)
                with self.als(ARCHITEKT):
                    self.ok(aussen.aussenschritt_beginnen(kennung))
                    treffer = self.letzter("aussen.beginnen")["daten"]["wortfilter"]
                    self.assertIn({"feld": feld, "wort": wort}, treffer)
                    self.assertNotIn(zweck, json.dumps(treffer, ensure_ascii=False))
                    self.ok(aussen.aussenschritt_ablehnen(kennung, "Probe"))
        # Freigaben: Der Zweck nennt eine Freigabe der Art budget (gleich in welchem Status), oder eine offene Freigabe der Art aktion nennt den Außenschritt.
        with self.als("stabs-agent"):
            budget = self.ok(freigabe.freigabe_anfragen("budget", "Topf betrieb für A", "Probe", "keines", "ablehnen", "Vorlage",
                                                        {"ebene": "einheit", "id": "A", "topf": "betrieb", "betrag": 10}))["id"]
            kosten = self.ok(freigabe.freigabe_anfragen("kosten", "Kurs", "Probe", "keines", "ablehnen", "Vorlage", {"eur_je_usd": 0.9}))["id"]
        mit_budget = self.schritt(zweck=f"Probe nach {budget}")
        mit_kosten = self.schritt(zweck=f"Probe nach {kosten}")
        an_aktion = self.schritt(zweck="Probe der Anleitung, Teil 2")
        with self.als("stabs-agent"):
            aktion = self.ok(freigabe.freigabe_anfragen("aktion", f"{an_aktion} ausführen lassen", "Probe", "keines", "ablehnen", "Vorlage", {"frei": "ja"}))["id"]
        with self.als(ARCHITEKT):
            daten = self.nein(aussen.aussenschritt_beginnen(mit_budget), "ausserhalb_mandat")["daten"]
            self.assertEqual((daten["freigabe"], daten["freigabe_art"]), (budget, "budget"))
            daten = self.nein(aussen.aussenschritt_ablehnen(an_aktion, "nein"), "ausserhalb_mandat")["daten"]
            self.assertEqual((daten["freigabe"], daten["freigabe_art"]), (aktion, "aktion"))
            self.ok(aussen.aussenschritt_beginnen(mit_kosten))  # eine Freigabe der Art kosten berührt kein Budget im Sinne des Mandats
            self.ok(aussen.aussenschritt_ablehnen(mit_kosten, "Probe"))
        with self.als(None):
            self.ok(freigabe.ablehnen(aktion, "sparring", "nicht nötig"))
        with self.als(ARCHITEKT):  # die Freigabe ist entschieden, der Außenschritt hängt nicht mehr an ihr
            self.ok(aussen.aussenschritt_beginnen(an_aktion))

    def test_architekt_datei_ausserhalb_werkstatt_architekt_verweigert(self):
        kennung = self.schritt()
        story_datei = self.home / "werkstatt" / "S-1" / "web" / "x.txt"
        story_datei.parent.mkdir(parents=True)
        story_datei.write_text("x\n", encoding="utf-8")
        anker = self.home / "laufzeit" / "pruefung" / "anker"
        anker.mkdir(parents=True)
        (anker / "a1.txt").write_text("Anker\n", encoding="utf-8")
        fremd = self.fremder_ordner()
        (fremd / "f.txt").write_text("fremd\n", encoding="utf-8")
        basis = self.home / "werkstatt" / "architekt"
        (basis / "probe").mkdir(parents=True)
        (basis / "probe" / "link.txt").symlink_to(fremd / "f.txt")
        (basis / "weg").symlink_to(fremd, target_is_directory=True)
        os.link(anker / "a1.txt", basis / "probe" / "hart.txt")
        (basis / "probe" / "id.pem").write_text("Zertifikat\n", encoding="utf-8")
        (basis / "probe" / "ordner").mkdir()

        def nein(dateien, grund):
            with self.als(ARCHITEKT):
                antwort = self.nein(aussen.aussenschritt_abschliessen(kennung, dateien, "n"), grund)
            self.assertEqual(self.zeile(kennung)["status"], "anfrage")
            self.assertFalse((aussen.ordner(kennung) / "ergebnis").exists())
            return antwort

        nein(["werkstatt/S-1/web/x.txt"], "datei_ausserhalb")
        nein(["werkstatt/architekt"], "datei_ausserhalb")
        nein(["produkte/web/x.txt"], "datei_ausserhalb")
        for angabe in (str(fremd / "f.txt"), str(basis / "probe" / "x.txt"), "werkstatt/architekt/../S-1/web/x.txt", "~/x.txt", "werkstatt/architekt/x/.git/HEAD",
                       "werkstatt/architekt/x/.GIT/HEAD", "werkstatt//architekt/x.txt"):
            with self.subTest(angabe=angabe):
                nein([angabe], "datei_ungueltig")
        self.assertEqual(nein(["werkstatt/architekt/probe/link.txt"], "datei_symlink")["daten"]["datei"], "link.txt")
        self.assertEqual(nein(["werkstatt/architekt/weg/f.txt"], "datei_symlink")["daten"]["datei"], "werkstatt/architekt/weg")
        self.assertEqual(nein(["werkstatt/architekt/probe/hart.txt"], "datei_hardlink")["daten"]["datei"], "hart.txt")
        nein(["werkstatt/architekt/probe/fehlt.txt"], "datei_fehlt")
        nein(["werkstatt/architekt/probe/id.pem"], "datei_geheim")
        nein(["werkstatt/architekt/probe/ordner"], "datei_keine_datei")
        with self.als(ARCHITEKT):
            self.nein(aussen.aussenschritt_abschliessen(kennung, [1], "n"), "dateien_ungueltig")
            self.nein(aussen.aussenschritt_abschliessen(kennung, [], " "), "ergebnis_fehlt")
            with mock.patch.object(aussen, "MIT_DIR_FD", False):  # ohne Öffnen relativ zum Ordner (Windows): fail-closed
                self.nein(aussen.aussenschritt_abschliessen(kennung, [self.architekt_datei()], "n"), "ohne_dir_fd")
            self.ok(aussen.aussenschritt_abschliessen(kennung, [self.architekt_datei()], "n"))
        self.assertEqual((fremd / "f.txt").read_text(encoding="utf-8"), "fremd\n")

    def test_anderer_agent_bedient_nicht(self):
        kennung = self.schritt()
        datei = self.architekt_datei()
        for agent in ("stabs-agent", "a1-po", "a1-autor-1", "einheit-a-po", "a1-teamcoach", "qs-pruefer-1", "fehlerinjektion-1"):
            with self.subTest(agent=agent), self.als(agent):
                for antwort in (aussen.aussenschritt_beginnen(kennung), aussen.aussenschritt_abschliessen(kennung, [datei], "n"),
                                aussen.aussenschritt_ablehnen(kennung, "nein")):
                    self.assertIn("--mensch gruender", self.nein(antwort, "nur_architekt")["daten"]["ersatz"])
        with self.als("fremd"):
            self.nein(aussen.aussenschritt_beginnen(kennung), "unbekannte_identitaet")
        self.assertEqual((self.zeile(kennung)["status"], self.zeile(kennung)["bedient_von"]), ("anfrage", ""))
        with self.als(ARCHITEKT):  # Anlegen bleibt dem Architekten verwehrt (Eintrag 052)
            self.nein(aussen.aussenschritt_anlegen("probe", self.ziel, "z", "e", wirkung="keine"), "anlegen_nicht_erlaubt")

    def test_bedient_von_gesetzt(self):
        import cli
        erster, zweiter, dritter = (self.schritt(zweck=f"Probe {n}") for n in range(3))
        self.ok(self.mensch(aussen.beginnen_mensch, "gruender", erster))
        self.assertEqual((self.zeile(erster)["bedient_von"], self.zeile(erster)["mensch"]), ("gruender", "gruender"))
        with self.als(ARCHITEKT):  # Gruender hat begonnen, der Architekt schließt ab: `mensch` bleibt Gruender, `bedient_von` wird der Architekt
            self.ok(aussen.aussenschritt_abschliessen(erster, notiz="fertig"))
        self.assertEqual((self.zeile(erster)["bedient_von"], self.zeile(erster)["mensch"]), (ARCHITEKT, "gruender"))
        self.ok(self.mensch(aussen.ablehnen_mensch, "sparring", zweiter, "nicht nötig"))
        self.assertEqual((self.zeile(zweiter)["bedient_von"], self.zeile(zweiter)["mensch"]), ("sparring", "sparring"))
        with self.als(ARCHITEKT):
            self.ok(aussen.aussenschritt_beginnen(dritter))
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", dritter, notiz="Gruender schließt ab"))
        self.assertEqual((self.zeile(dritter)["bedient_von"], self.zeile(dritter)["mensch"]), ("gruender", "gruender"))
        with self.als("a1-po"):
            liste = {z["id"]: z["bedient_von"] for z in self.ok(aussen.aussenschritte_liste(""))["aussenschritte"]}
            lesen = {z["id"]: z["bedient_von"] for z in self.ok(backlog.lesen_voll(self.ziel))["aussenschritte"]}
        self.assertEqual(liste, {erster: ARCHITEKT, zweiter: "sparring", dritter: "gruender"})
        self.assertEqual(lesen, liste)
        text = cli._aussen_text(self.ok(self.mensch(aussen.zeigen_mensch, erster)))
        self.assertIn(f"Bedient von: {ARCHITEKT}", text)
        self.assertIn("Abgelehnt (sparring)", cli._aussen_text(self.ok(self.mensch(aussen.zeigen_mensch, zweiter))))

    def test_mandat_architekt_bedienrecht(self):
        """Das Bedienrecht der vier Arten aus Mandat 0.5 steht wörtlich im Mandat, dazu die Grenze der Planfreigabe bis Betrag. Den Versions-Pin zwischen
        Agentendatei und Mandat prüft die Linter-Regel LR7 (S-684: vorher je Mandatsversion umbenannt, test_mandat_pin_0_5 bis test_mandat_pin_0_8)."""
        mandat = (REPO / "mandates" / "unternehmensarchitekt.md").read_text(encoding="utf-8")
        for wort in ("--dauerauftrag DA-n", "planfreigabe_pruefen", "Ziele, Budgets, Merges, Ausnahmen und Go bleiben bei Gruender"):
            self.assertIn(wort, " ".join(mandat.split()))
        richtung = ("„Mandat Architekt 0.5: vier Arten, auch ablehnen. werkzeug, messung, review, probe; beginnen, abschließen und ablehnen, auch im beauftragten "
                    "Lauf; nie bei Merge, Go oder Budget, das prüft der Code; täglich ein Protokoll in Gruenders Eingang.“")
        self.assertIn(richtung, " ".join(mandat.split()))
        for wort in ("aussenschritt_beginnen", "aussenschritt_abschliessen", "aussenschritt_ablehnen", "werkstatt/architekt/", "nicht_architekt_art",
                     "ausserhalb_mandat", "058"):
            self.assertIn(wort, mandat)
        regeln = " ".join(profile_regeln())
        for text in ("aussenschritt_beginnen", "werkstatt/architekt/", "Nie bei Merge, Go oder Budget"):
            self.assertIn(text, regeln)


def profile_regeln():
    import profile
    return profile.PROFILE["architekt"]["regeln"]


# --- 0.13.0, Block 4 (Lücke o): Ergebnis in den Arbeitsbaum übernehmen ------------

GIT_ICH = ["-c", "user.name=Probe", "-c", "user.email=probe@example.invalid", "-c", "commit.gpgsign=false"]
AUDIO = bytes(range(256)) * 3 + b"\x00\x00\xff\xfe\r\n\r\nID3"  # NUL, kein UTF-8, CRLF
TRANSKRIPT = "Transkript\r\nzweite Zeile mit Umlaut ä\n".encode("utf-8")


class BaumTest(AussenTest):
    """Story mit Arbeitsbaum und dem abgeschlossenen Außenschritt AS-1; ohne eigene Tests."""

    def git(self, ordner, *teile):
        umgebung = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"}
        fertig = subprocess.run(["git", "-C", str(ordner), *teile], capture_output=True, env=umgebung, stdin=subprocess.DEVNULL)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        return fertig.stdout

    def setUp(self):
        super().setUp()
        repo = self.home / "produkte" / "web"
        (repo / "docs").mkdir(parents=True)
        (repo / "docs" / "alt.txt").write_bytes(b"alt\n")
        (repo / "README.md").write_text("Probe\n", encoding="utf-8")
        (repo / ".gitignore").write_text("*.log\n", encoding="utf-8")
        self.git(repo, "init", "--quiet", "-b", "main")
        self.git(repo, "add", "-A")
        self.git(repo, *GIT_ICH, "commit", "--quiet", "-m", "Start")
        self.story, self.fence = self.story_gezogen("a1-autor-1")
        with self.als("a1-autor-1"):
            self.baum = self.home / self.ok(backlog.arbeitsbaum_anlegen(self.story, self.fence, "web"))["ordner"]
        self.ok(self.anlegen("a1-autor-1", self.story))
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", "AS-1", [self.datei("folge.mp3", AUDIO), self.datei("folge.txt", TRANSKRIPT)], "Länge 18 min"))

    def ziel(self, *teile):
        return "/".join(("werkstatt", self.story, "web", *teile))

    def uebernehmen(self, ziel, datei="folge.mp3", agent="a1-autor-1", fence=None, kennung="AS-1", story=None):
        with self.als(agent):
            return aussen.aussen_uebernehmen(kennung, datei, story or self.story, self.fence if fence is None else fence, ziel)

    def uebernahmen(self):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT * FROM aussen_uebernahmen ORDER BY rowid"))


class Uebernehmen(BaumTest):
    def test_uebernehmen_bytegenau_mit_pruefsumme(self):
        daten = self.ok(self.uebernehmen(self.ziel("podcast", "folge-1.mp3")))
        ziel = self.baum / "podcast" / "folge-1.mp3"
        self.assertEqual(ziel.read_bytes(), AUDIO)
        self.assertEqual(stat.S_IMODE(os.stat(ziel).st_mode), 0o644)
        summe = hashlib.sha256(AUDIO).hexdigest()
        self.assertEqual((daten["id"], daten["bytes"], daten["sha256"], daten["ersetzt"], daten["ziel"]),
                         ("AU-1", len(AUDIO), summe, False, self.ziel("podcast", "folge-1.mp3")))
        self.assertIn(f"`commit_erstellen` mit eintrag_id {self.story}, produkt web", daten["hinweis"])  # 0.15.0, Baustein b (B9)
        self.assertNotIn("git -C", daten["hinweis"])
        ergebnis = {e["datei"]: e for e in json.loads(self.zeile("AS-1")["ergebnis"])}
        self.assertEqual(ergebnis["folge.mp3"]["sha256"], summe)
        zeile = self.uebernahmen()[0]
        self.assertEqual({k: zeile[k] for k in ("id", "aussenschritt", "datei", "story", "ziel", "bytes", "sha256", "agent")},
                         {"id": "AU-1", "aussenschritt": "AS-1", "datei": "folge.mp3", "story": self.story, "ziel": self.ziel("podcast", "folge-1.mp3"),
                          "bytes": len(AUDIO), "sha256": summe, "agent": "a1-autor-1"})
        nachweis = self.letzter("aussen.uebernehmen")
        self.assertEqual((nachweis["agent"], nachweis["daten"]["sha256"], nachweis["daten"]["ziel"], nachweis["daten"]["ersetzt"]),
                         ("a1-autor-1", summe, self.ziel("podcast", "folge-1.mp3"), False))
        self.assertNotIn(str(self.home), kern.nachweis_pfad().read_text(encoding="utf-8"))
        # Eine versionierte Datei, die seit dem HEAD unverändert ist, darf er überschreiben; dieselben Bytes noch einmal auch.
        self.assertTrue(self.ok(self.uebernehmen(self.ziel("docs", "alt.txt"), "folge.txt"))["ersetzt"])
        self.assertEqual((self.baum / "docs" / "alt.txt").read_bytes(), TRANSKRIPT)
        self.ok(self.uebernehmen(self.ziel("docs", "alt.txt"), "folge.txt"))
        # Seit dem HEAD geändert (jetzt das Transkript), neu und unversioniert oder ignoriert: nie überschreiben
        (self.baum / "docs" / "neu.txt").write_bytes(b"eigene Arbeit\n")
        (self.baum / "docs" / "lauf.log").write_bytes(b"ignoriert\n")
        for teile in (("docs", "alt.txt"), ("docs", "neu.txt"), ("docs", "lauf.log")):
            with self.subTest(ziel=teile):
                self.nein(self.uebernehmen(self.ziel(*teile)), "ziel_geaendert")
        self.assertEqual(((self.baum / "docs" / "neu.txt").read_bytes(), (self.baum / "docs" / "lauf.log").read_bytes()), (b"eigene Arbeit\n", b"ignoriert\n"))
        self.assertEqual(len(self.uebernahmen()), 3)
        self.assertEqual([p.name for p in (self.baum / "docs").iterdir() if p.name.endswith(".tmp")], [], "keine Reste")

    def test_uebernehmen_ohne_claim_verweigert(self):
        ziel = self.ziel("folge.mp3")
        for agent, grund in (("a1-autor-2", "nicht_dein_claim"), ("a1-po", "nur_umsetzer"), ("a1-teamcoach", "nur_umsetzer"), (ARCHITEKT, "nur_umsetzer"),
                             ("q1-controller-1", "nur_umsetzer")):
            with self.subTest(agent=agent):
                self.nein(self.uebernehmen(ziel, agent=agent), grund)
        self.assertEqual(self.nein(self.uebernehmen(ziel, fence=self.fence + 1), "fence_veraltet")["daten"]["aktuell"], self.fence)
        self.nein(self.uebernehmen(ziel, fence=True), "fence_veraltet")
        ablauf = kern.zeit_lesen(self.eintrag(self.story)["claim_ablauf"])
        with mock.patch.object(kern, "jetzt", return_value=ablauf + timedelta(minutes=1)):
            self.nein(self.uebernehmen(ziel), "claim_abgelaufen")
        self.nein(self.uebernehmen(ziel, story="S-99"), "eintrag_unbekannt")
        self.nein(self.uebernehmen(ziel, story=self.eintrag(self.story)["parent"]), "keine_story")
        self.nein(self.uebernehmen(ziel, datei="fehlt.mp3"), "datei_unbekannt")
        self.nein(self.uebernehmen(ziel, kennung="AS-9"), "aussenschritt_unbekannt")
        offen = self.ok(self.anlegen("a1-autor-1", self.story, zweck="Zweiter Schritt"))["id"]
        self.assertEqual(self.nein(self.uebernehmen(ziel, kennung=offen), "status_falsch")["daten"]["status"], "anfrage")
        self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", offen, "nicht nötig"))
        fremd = self.ok(self.anlegen("stabs-agent", self.ziel_bereit(), zweck="Anderes Ziel"))["id"]
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", fremd, [self.datei("folge.mp3", AUDIO)]))
        self.nein(self.uebernehmen(ziel, kennung=fremd), "bezug_fremd")
        for falsch, grund in ((f"werkstatt/S-99/web/x.mp3", "ziel_ausserhalb"), (f"werkstatt/{self.story}/web", "ziel_ausserhalb"),
                              (str(self.baum / "x.mp3"), "ziel_ungueltig"), (self.ziel("..", "..", "x.mp3"), "ziel_ungueltig"),
                              (self.ziel("a b.mp3"), "ziel_dateiname"), (self.ziel(".env"), "ziel_dateiname"), (self.ziel("x.tmp"), "ziel_dateiname"),
                              (self.ziel("x.pem"), "ziel_geheim"), (self.ziel("certs.key", "a.mp3"), "ziel_geheim"),
                              (f"werkstatt/{self.story}/anders/x.mp3", "arbeitsbaum_fehlt")):
            with self.subTest(ziel=falsch):
                self.nein(self.uebernehmen(falsch), grund)
        self.assertEqual(self.uebernahmen(), [])
        self.assertFalse((self.baum / "folge.mp3").exists())
        with mock.patch.object(aussen, "MIT_DIR_FD", False):
            self.nein(self.uebernehmen(ziel), "ohne_dir_fd")
        self.ok(self.uebernehmen(ziel))

    def test_uebernehmen_veraendertes_ergebnis_verweigert(self):
        ablage = aussen.ordner("AS-1") / "ergebnis"
        ziel = self.ziel("folge.mp3")
        (ablage / "folge.mp3").write_bytes(AUDIO + b"x")
        self.assertEqual(self.nein(self.uebernehmen(ziel), "ergebnis_veraendert")["daten"]["datei"], "folge.mp3")
        (ablage / "folge.mp3").write_bytes(AUDIO[:-1] + b"X")  # gleiche Größe, anderer Inhalt
        self.nein(self.uebernehmen(ziel), "ergebnis_veraendert")
        (ablage / "folge.mp3").unlink()
        fremd = Path(self.datei("folge.mp3", AUDIO))
        (ablage / "folge.mp3").symlink_to(fremd)  # Symlink mit den richtigen Bytes dahinter
        self.nein(self.uebernehmen(ziel), "ergebnis_veraendert")
        (ablage / "folge.mp3").unlink()
        os.link(fremd, ablage / "folge.mp3")  # harter Link mit den richtigen Bytes
        self.nein(self.uebernehmen(ziel), "ergebnis_veraendert")
        (ablage / "folge.mp3").unlink()
        (ablage / "folge.mp3").write_bytes(AUDIO)
        self.ok(self.uebernehmen(ziel))
        self.assertEqual(len(self.uebernahmen()), 1)

    def test_uebernehmen_ziel_symlink_oder_git_verweigert(self):
        fremd = self.fremder_ordner()
        (fremd / "draussen.txt").write_bytes(b"draussen\n")
        (self.baum / "weg").symlink_to(fremd, target_is_directory=True)
        (self.baum / "docs" / "zeiger.mp3").symlink_to(fremd / "draussen.txt")
        (self.baum / "docs" / "ordner.mp3").mkdir()
        for ziel, grund in ((self.ziel(".git", "hooks", "post-checkout"), "ziel_ungueltig"), (self.ziel("docs", ".GIT", "x.mp3"), "ziel_ungueltig"),
                            (self.ziel("weg", "x.mp3"), "ziel_symlink"), (self.ziel("weg", "neu", "x.mp3"), "ziel_symlink"),
                            (self.ziel("docs", "zeiger.mp3"), "ziel_symlink"), (self.ziel("docs", "ordner.mp3"), "ziel_keine_datei")):
            with self.subTest(ziel=ziel):
                self.nein(self.uebernehmen(ziel), grund)
        self.assertEqual(sorted(p.name for p in fremd.iterdir()), ["draussen.txt"])
        self.assertEqual((fremd / "draussen.txt").read_bytes(), b"draussen\n")
        self.assertTrue((self.baum / "docs" / "zeiger.mp3").is_symlink())
        # Ein Symlink an der Stelle des Arbeitsbaums selbst: dann ist es kein Arbeitsbaum der Story mehr
        (self.home / "werkstatt" / self.story / "zweig").symlink_to(self.baum, target_is_directory=True)
        self.nein(self.uebernehmen(f"werkstatt/{self.story}/zweig/x.mp3"), "arbeitsbaum_fehlt")
        self.assertFalse((self.baum / "x.mp3").exists())
        self.assertEqual(self.uebernahmen(), [])

    def test_uebernehmen_nach_fertigem_bericht_verweigert(self):
        self.ok(self.uebernehmen(self.ziel("folge.mp3")))
        self.git(self.baum, "add", "-A")
        self.git(self.baum, *GIT_ICH, "commit", "--quiet", "-m", "Folge")
        with self.als("a1-autor-1"):
            self.ok(backlog.bericht_abgeben(self.story, self.fence, "fertig", ["folge.mp3"]))
        self.nein(self.uebernehmen(self.ziel("folge.txt"), "folge.txt"), "bericht_bereits_fertig")
        self.assertFalse((self.baum / "folge.txt").exists())
        self.assertEqual(len(self.uebernahmen()), 1)

    def test_uebernehmen_rueckweg_nach_fehler(self):
        """Scheitert etwas nach dem Ersetzen (Nachweis, Nachlesen), kommt der alte Stand zurück: eine neue Datei fällt weg, eine ersetzte bekommt ihre Bytes
        wieder. Keine Zeile in `aussen_uebernahmen`."""
        echt_nachweis, echt_lesen = kern.nachweis, aussen._datei_lesen

        def nachweis(art, *args, **kwargs):
            if art == "aussen.uebernehmen":
                raise RuntimeError("Probe")
            return echt_nachweis(art, *args, **kwargs)

        def lesen(pfad, name, grenze, art, *args, **kwargs):
            return b"anders" if art == "ziel" else echt_lesen(pfad, name, grenze, art, *args, **kwargs)

        with mock.patch.object(kern, "nachweis", side_effect=nachweis):
            self.nein(self.uebernehmen(self.ziel("neu", "folge.mp3")), "interner_fehler")
            self.nein(self.uebernehmen(self.ziel("docs", "alt.txt"), "folge.txt"), "interner_fehler")
        self.assertFalse((self.baum / "neu" / "folge.mp3").exists())
        self.assertEqual((self.baum / "docs" / "alt.txt").read_bytes(), b"alt\n")
        with mock.patch.object(aussen, "_datei_lesen", side_effect=lesen):  # nur das Nachlesen am Ziel liest falsch, eine neue Datei liest es sonst nicht
            self.nein(self.uebernehmen(self.ziel("neu", "folge.mp3")), "nachlesen_abweichung")
        self.assertFalse((self.baum / "neu" / "folge.mp3").exists())
        self.assertEqual([p.name for p in (self.baum / "neu").iterdir()], [], "auch keine Datei .tmp")
        self.assertEqual(self.uebernahmen(), [])
        self.ok(self.uebernehmen(self.ziel("neu", "folge.mp3")))

    def test_vorfall_s133_as26_bytegenau_im_arbeitsbaum(self):
        """Wiederholungstest Vorfall S-133/AS-26: Der Umsetzer konnte die Dateien aus dem Ergebnis eines Außenschritts nicht in seinen Arbeitsbaum kopieren
        (binär, ohne Shell). Mit `aussen_uebernehmen` liegen beide Dateien bytegenau dort, git sieht genau diese Bytes, und der Commit geht."""
        for datei, ziel in (("folge.mp3", self.ziel("podcast", "folge.mp3")), ("folge.txt", self.ziel("podcast", "folge.txt"))):
            self.ok(self.uebernehmen(ziel, datei))
        ergebnis = {e["datei"]: e["sha256"] for e in json.loads(self.zeile("AS-1")["ergebnis"])}
        for datei, inhalt in (("folge.mp3", AUDIO), ("folge.txt", TRANSKRIPT)):
            pfad = self.baum / "podcast" / datei
            self.assertEqual(pfad.read_bytes(), inhalt)
            self.assertEqual(hashlib.sha256(pfad.read_bytes()).hexdigest(), ergebnis[datei])
        self.git(self.baum, "add", "podcast")
        self.git(self.baum, *GIT_ICH, "commit", "--quiet", "-m", "Podcast aus AS-1")
        self.assertEqual(self.git(self.baum, "cat-file", "blob", "HEAD:podcast/folge.mp3"), AUDIO)
        self.assertEqual(self.git(self.baum, "status", "--porcelain"), b"")
        self.assertEqual([(z["datei"], z["sha256"]) for z in self.uebernahmen()], [(d, ergebnis[d]) for d in ("folge.mp3", "folge.txt")])


class Namenssperre(BaumTest):
    """S-1579 (OPL-447): Ein Ergebnis von außen legt keine Datei an, die Claude Code als Anweisung lädt (`guard.NAMENSSPERRE`), in keiner Schreibweise, einzeln
    nicht und nicht aus einem Archiv. Punktnamen (.claude, .mcp.json) fängt schon DATEINAME (`ziel_dateiname`), die übrigen `ziel_namenssperre`."""

    def holen(self, ziel, datei="folge.mp3", kennung="AS-1", auspacken=False):
        with self.als("a1-autor-1"):
            return aussen.aussen_uebernehmen(kennung, datei, self.story, self.fence, ziel, auspacken=auspacken)

    def archiv_schritt(self, *pfade):
        """Ein abgeschlossener Schritt mit einem zip aus diesen Pfaden; liefert die Kennung."""
        puffer = io.BytesIO()
        with zipfile.ZipFile(puffer, "w") as z:
            for pfad in pfade:
                z.writestr(pfad, b"Inhalt von aussen\n")
        kennung = self.ok(self.anlegen("a1-autor-1", self.story, zweck="Archiv " + " ".join(pfade)))["id"]
        self.ok(self.mensch(aussen.abschliessen_mensch, "gruender", kennung, [self.datei("baum.zip", puffer.getvalue())], "Archiv"))
        return kennung

    def stand(self):
        return {p.relative_to(self.baum).as_posix(): (p.read_bytes() if p.is_file() else None) for p in sorted(self.baum.rglob("*"))}

    def verweigert(self, vorher, antwort, name):
        self.nein(antwort, "ziel_dateiname" if name.startswith(".") else "ziel_namenssperre")
        self.assertEqual(self.stand(), vorher, "nichts geschrieben, auch kein Ordner")
        self.assertEqual(self.uebernahmen(), [], "nichts gebucht")
        self.assertIsNone(self.letzter("aussen.uebernehmen"))

    def schreibweisen(self):
        for name in guard.NAMENSSPERRE:
            for schreibweise in (name, name.upper(), name.title()):
                yield schreibweise

    def test_namenssperre_einzeln_unterordner_und_schreibweise(self):
        vorher = self.stand()
        for name in self.schreibweisen():
            for teile in ((name,), ("neu", "tief", name), (name, "x.txt")):
                with self.subTest(teile=teile):
                    self.verweigert(vorher, self.holen(self.ziel(*teile)), name)

    def test_namenssperre_im_archiv_verweigert_das_ganze_archiv(self):
        for name in ("CLAUDE.md", "claude.local.md", "Agents.MD"):
            for pfad in (name, f"sub/{name}", f"{name}/x.txt"):
                with self.subTest(pfad=pfad):
                    kennung = self.archiv_schritt("a-gut.txt", pfad)
                    vorher = self.stand()
                    self.verweigert(vorher, self.holen(self.ziel("paket"), "baum.zip", kennung, auspacken=True), name)

    def test_namenssperre_im_zielordner_des_archivs(self):
        kennung = self.archiv_schritt("gut.txt")
        vorher = self.stand()
        for name in ("CLAUDE.md", "agents.md"):
            with self.subTest(name=name):
                self.verweigert(vorher, self.holen(self.ziel(name), "baum.zip", kennung, auspacken=True), name)

    def test_namenssperre_laesst_normale_dateien_bytegleich_durch(self):
        """Positivtest: einzeln und aus einem Archiv, auch Namen, die nur ähnlich heißen."""
        for teile in (("podcast", "folge.mp3"), ("docs", "CLAUDE.md.txt"), ("docs", "mein-agents.md")):
            with self.subTest(teile=teile):
                self.ok(self.holen(self.ziel(*teile)))
                self.assertEqual(self.baum.joinpath(*teile).read_bytes(), AUDIO)
        kennung = self.archiv_schritt("sub/notiz.md")
        self.ok(self.holen(self.ziel("paket"), "baum.zip", kennung, auspacken=True))
        self.assertEqual((self.baum / "paket" / "sub" / "notiz.md").read_bytes(), b"Inhalt von aussen\n")


class Protokoll(LauferTest, AussenTest):
    """Richtung Gruender (2026-11-13): „täglich ein Protokoll in Gruenders Eingang“. Je Kalendertag (UTC) eine Nachricht über den Vortag, nur mit Bedienungen."""

    def setUp(self):
        super().setUp()
        self.budget()
        self.ziel = self.ziel_bereit()

    def an_gruender(self):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT von, an, code, decke, vorgang, inhalt FROM nachrichten WHERE an = 'gruender' AND vorgang LIKE 'aussen_protokoll:%' "
                                          "ORDER BY rowid"))

    def marke(self, tag):
        with kern.lesen() as db:
            zeile = db.execute("SELECT anzahl, gemeldet FROM takt_versuche WHERE schluessel = ?", (f"aussen_protokoll:{tag}",)).fetchone()
        return zeile["anzahl"] if zeile else None

    def schritt(self, art, zweck):
        return self.ok(self.anlegen("stabs-agent", self.ziel, art=art, zweck=zweck, erwartet="Ergebnis"))["id"]

    def test_tagesprotokoll_einmal_nur_bei_bedienung(self):
        tag = datetime(2026, 11, 13, 10, 0, tzinfo=timezone.utc)

        def um(zeit):
            return mock.patch.object(kern, "jetzt", return_value=zeit)

        with um(tag):
            probe, messung, review = self.schritt("probe", "Probe der Anleitung"), self.schritt("messung", "Ladezeit messen"), self.schritt("review", "Review")
            with self.als(ARCHITEKT):
                self.ok(aussen.aussenschritt_beginnen(probe))
                self.ok(aussen.aussenschritt_abschliessen(probe, notiz="grün"))
                self.nein(aussen.aussenschritt_beginnen("AS-99"), "aussenschritt_unbekannt")  # Weigerungen stehen nicht im Protokoll
            self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", review, "nicht nötig"))  # Bedienungen von Gruender auch nicht
            self.assertEqual(takt._aussen_protokoll(), [], "der laufende Tag kommt erst am Folgetag")
        self.assertIsNone(self.marke("2026-11-13"))
        self.assertEqual([self.marke(f"2026-11-{t:02d}") for t in range(6, 13)], [0] * 7, "ohne Bedienung nur die Marke, auch beim ersten Mal")
        self.assertEqual(self.an_gruender(), [])
        with um(tag + timedelta(hours=14)):  # 2026-11-14 00:00 UTC
            with self.als(ARCHITEKT):
                self.ok(aussen.aussenschritt_ablehnen(messung, "Seite noch nicht online"))  # gehört schon zum 14.
            self.assertEqual(takt._aussen_protokoll(), ["2026-11-13"])
            self.assertEqual(takt._aussen_protokoll(), [], "einmal je Tag")
        nachrichten = self.an_gruender()
        self.assertEqual(len(nachrichten), 1)
        n = nachrichten[0]
        self.assertEqual((n["von"], n["code"], n["decke"], n["vorgang"]), ("takt", "info.system.notice", "auto", "aussen_protokoll:2026-11-13"))
        for teil in (f"{probe} (probe) beginnen zu {self.ziel}", f"{probe} (probe) abschliessen zu {self.ziel}", "2026-11-13 (UTC)"):
            self.assertIn(teil, n["inhalt"])
        self.assertNotIn(review, n["inhalt"])
        self.assertNotIn(messung, n["inhalt"])
        self.assertEqual(self.marke("2026-11-13"), 2)
        nachweis = self.letzter("takt.aussen_protokoll")
        self.assertEqual((nachweis["agent"], nachweis["daten"]["tag"], nachweis["daten"]["anzahl"], nachweis["daten"]["aussenschritte"]),
                         ("takt", "2026-11-13", 2, [probe]))
        with self.als(None):
            self.ok(launcher.oeffnen("gruender"))  # `./firma start` löscht Marken, diese nicht
        self.assertEqual(self.marke("2026-11-13"), 2)
        with um(tag + timedelta(hours=20)):
            self.assertEqual(takt._aussen_protokoll(), [])
        with um(tag + timedelta(days=3)):  # 2026-11-16: Der Takt stand am 15. still; er holt den 14. nach, der 15. ist ohne Bedienung
            self.assertEqual(takt._aussen_protokoll(), ["2026-11-14"])
        self.assertEqual((self.marke("2026-11-14"), self.marke("2026-11-15")), (1, 0))
        self.assertIn(f"{messung} (messung) ablehnen zu {self.ziel}", self.an_gruender()[1]["inhalt"])
        self.assertEqual(len(self.an_gruender()), 2)
        with um(tag + timedelta(days=20)):  # Marken vor dem Fenster fallen
            self.assertEqual(takt._aussen_protokoll(), [])
        self.assertIsNone(self.marke("2026-11-13"))
        self.assertEqual(self.marke("2026-12-02"), 0)
        self.assertNotIn("aussen_protokoll:2026-12-02", takt.ohne_wirkung())

    def test_tagesprotokoll_im_durchgang(self):
        gestern = kern.jetzt() - timedelta(days=1)
        with mock.patch.object(kern, "jetzt", return_value=gestern):
            kennung = self.schritt("probe", "Probe der Anleitung")
            with self.als(ARCHITEKT):
                self.ok(aussen.aussenschritt_ablehnen(kennung, "nicht nötig"))
        self.assertIn("aussen_protokoll:", takt.BLEIBEN)
        self.ok(takt.einmal())
        self.ok(takt.einmal())
        nachrichten = self.an_gruender()
        self.assertEqual([n["vorgang"] for n in nachrichten], [f"aussen_protokoll:{gestern.date().isoformat()}"])
        self.assertIn(f"{kennung} (probe) ablehnen zu {self.ziel}", nachrichten[0]["inhalt"])
