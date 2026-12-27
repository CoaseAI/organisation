"""Abnahme zu Baustein 2 von 0.14.0, Teil 8 (Teil K4): echte Kette mit Altbestand.

Gruenders Entscheidung (14.11., „6. so“): Alte Zeilen der Hash-Kette bleiben unverändert. „Null unbekannt“ gilt streng ab dem Grenzeintrag. Für die Zeit davor gibt
es eine abgeleitete Sicht und einen Korrektureintrag, der nur anhängt.

Ablauf wie in der echten Firma: eine Kette in Fassung 1 im Stil von 0.13.0 (Rückfall-Zeilen, Mensch-Zeilen, Sperren, Läufe aus Takt und Stab, Sitzung,
Sicherung), dann das Update auf Fassung 2 in seiner echten Reihenfolge (`bootstrap.erzeugen` neu, `sicherung.update` alt, Grenzeintrag mit dem nächsten
Eintrag), dann die Korrektur über `./firma nachweis korrektur`, dann `./firma pruefen --nachweis`.
"""
import contextlib
import io
import json
import os
import subprocess
import sys
import tarfile
import time
import unittest

from hilfe import PLATTFORMEN_ORDNER, FirmaTest

import cli
import kern
import nachweis

ARCHITEKT_WORT, ARCHITEKT_MELDUNG, NICHT_ZUGEORDNET = "architekt_wrapper_gruender_wort", "architekt_wrapper_meldung", "nicht_zugeordnet"


def alt(art, daten=None, agent="stabs-agent", run="", ergebnis="DECIDED"):
    """Eine Zeile der Fassung 1, so wie `kern.nachweis` in 0.13.0 sie schrieb (kern.py:648-664 im Tag org-v0.13.0)."""
    with kern.transaktion() as db:
        letzter = kern._letzter_eintrag()
        eintrag = {"seq": letzter["seq"] + 1 if letzter else 1, "ts": kern.jetzt_iso(), "agent": agent, "run": run, "instanz": "I-9" if run else "", "art": art,
                   "ergebnis": ergebnis, "daten": daten or {}, "vorher": letzter["hash"] if letzter else kern.GENESIS}
        eintrag["hash"] = kern._hash_von(eintrag)
        kern._eintrag_schreiben(db, eintrag)
    return eintrag


# (Art, daten, agent, run, ergebnis, erwartete Regel oder Klasse der Korrektur). Kommentar: welche Stelle in 0.13.0 so schrieb.
ALTBESTAND = [
    ("kern.sperre_nehmen", {"agent": "takt", "gegenstand": "takt", "run": "takt"}, "stabs-agent", "", "DECIDED", "sperre_takt"),  # takt.py:1352 unter launchd
    ("launcher.lauf_angenommen", {"run": "L-1", "agent": "a1-autor-1", "instanz": "I-1", "tiefe": 0}, "stabs-agent", "", "DECIDED", "launcher_fuer_starter"),
    ("kern.sperre_nehmen", {"agent": "a1-autor-1", "gegenstand": "S-1", "run": "L-1"}, "stabs-agent", "", "DECIDED", "sperre_lauf"),  # launcher.py:639
    ("launcher.budget_warnung", {"einheit": "A", "topf": "betrieb"}, "stabs-agent", "", "DECIDED", "launcher_fuer_starter"),  # launcher.py:378
    ("backlog.bericht_abgeben", {"id": "S-1"}, "a1-autor-1", "L-1", "DECIDED", "agent_im_lauf"),  # MCP-Server des Laufs
    ("guard.sperre", {"regel": "pfad", "werkzeug": "Bash", "sha256": "0" * 64}, "a1-autor-1", "L-1", "REFUSED", "agent_im_lauf"),  # guard.py:1119
    ("launcher.lauf", {"run": "L-1", "agent": "a1-autor-1", "instanz": "I-1", "is_error": False}, "a1-autor-1", "", "DECIDED", "launcher_im_namen_des_agenten"),
    ("buchung.lauf_buchen", {"run": "L-1", "agent": "a1-autor-1", "topf": "betrieb", "kosten_usd": 0.1, "modelle": []}, "stabs-agent", "", "DECIDED", "buchung_fuer_starter"),
    ("kern.sperre_loesen", {"agent": "a1-autor-1", "gegenstand": "S-1"}, "stabs-agent", "", "DECIDED", "sperre_lauf"),  # launcher.py:704, Lauf aus der Begleitzeile
    ("kern.sperre_loesen", {"agent": "takt", "gegenstand": "takt"}, "stabs-agent", "", "DECIDED", "sperre_takt"),  # takt.py:1420
    ("takt.einmal", {"gestartet": 1, "uebersprungen": 0, "verben_geschlossen": 0}, "takt", "", "DECIDED", "fester_name"),  # takt.py:1423
    # Der Stab startet aus seinem Lauf L-2 einen Lauf: Der Starter ist belegt.
    ("launcher.lauf_angenommen", {"run": "L-3", "agent": "a1-po", "instanz": "I-3", "tiefe": 1}, "stabs-agent", "L-2", "DECIDED", "launcher_fuer_starter"),
    ("kern.sperre_nehmen", {"agent": "a1-po", "gegenstand": "auftrag:abc", "run": "L-3"}, "stabs-agent", "L-2", "DECIDED", "sperre_lauf"),
    ("launcher.lauf", {"run": "L-3", "agent": "a1-po", "instanz": "I-3", "is_error": False}, "a1-po", "L-2", "DECIDED", "launcher_im_namen_des_agenten"),
    ("kern.sperre_loesen", {"agent": "a1-po", "gegenstand": "auftrag:abc"}, "stabs-agent", "L-2", "DECIDED", "sperre_lauf"),
    # Sitzung (sitzung.py:85, :69, :150, :152)
    ("kern.sperre_nehmen", {"agent": "sitzung", "gegenstand": "T-1", "run": "T-1"}, "stabs-agent", "", "DECIDED", "sperre_sitzung"),
    ("sitzung.beitrag", {"id": "T-1", "agent": "a1-po", "runde": 1, "nachricht": "N-1", "laenge": 10, "sha256": "1" * 64}, "a1-po", "", "DECIDED",
     "sitzung_im_namen_des_agenten"),
    ("sitzung.beendet", {"id": "T-1", "ende": "fertig", "runden": 1, "teilnehmer": ["a1-po"]}, "sitzung", "", "DECIDED", "fester_name"),
    ("kern.sperre_loesen", {"agent": "sitzung", "gegenstand": "T-1"}, "stabs-agent", "", "DECIDED", "sperre_sitzung"),
    # Mensch-Zeilen: drei über den Wrapper, eine ohne Korrektur, eine verweigerte über die Hülle, eine aus `./firma stop`
    ("freigabe.erteilen", {"id": "A-1", "art": "budget"}, "mensch:gruender", "", "DECIDED", ARCHITEKT_WORT),
    ("aussen.beginnen", {"id": "AS-1"}, "mensch:gruender", "", "DECIDED", ARCHITEKT_MELDUNG),
    ("planung.starten", {"id": "P-1"}, "mensch:gruender", "", "DECIDED", NICHT_ZUGEORDNET),
    ("backlog.ziel_anlegen_mensch", {"id": "Z-1"}, "mensch:gruender", "", "DECIDED", "mensch_nur_umgebung"),
    ("aussen.beginnen_mensch", {"grund": "nur_mensch_im_eigenen_terminal"}, "mensch:gruender", "", "REFUSED", "huelle_mensch_behauptet"),  # kern.py:988
    ("launcher.stoppen", {"beendet": [], "noch_aktiv": []}, "mensch:terminal", "", "DECIDED", "mensch_nur_umgebung"),  # launcher.py:713
    # Rückfall: Folge eines Menschenwegs, Session im Firmenordner, fester Name bei REFUSED auf dem Standard
    ("planung.abgeschlossen", {"id": "P-1"}, "stabs-agent", "", "DECIDED", "rueckfall_stab"),  # planung.py:739
    ("backlog.eintrag_anlegen", {"id": "S-9"}, "stabs-agent", "", "DECIDED", "rueckfall_stab"),
    ("sicherung.sichern", {"grund": "safe_state_nicht_erreicht"}, "stabs-agent", "", "REFUSED", "rueckfall_stab"),
    # Interaktive Sitzung des Architekten (launcher.py:755-767) und eine Zeile, die 0.13.0 so nie schrieb
    ("backlog.befund", {"id": "B-1"}, "unternehmensarchitekt", "", "DECIDED", "agent_in_sitzung"),
    ("probe.fremd", {}, "", "", "DECIDED", "ohne_regel"),
    # Die Sicherung vor dem Update; ihr Kopf ist die Zeile davor (sicherung.py:302-325)
    ("sicherung.sichern", {"archiv": "firma-20261114T120000Z.tar.gz", "sha256": "2" * 64, "dateien": 3}, "sicherung", "", "DECIDED", "fester_name"),
]
ERWARTET_ABGELEITET = {"sperre_takt": 2, "sperre_lauf": 4, "sperre_sitzung": 2, "launcher_fuer_starter": 3, "buchung_fuer_starter": 1,
                       "launcher_im_namen_des_agenten": 2, "sitzung_im_namen_des_agenten": 1, "fester_name": 3, "agent_im_lauf": 2, "agent_in_sitzung": 1}
# nicht belegbar: die Zeile ohne Korrektur, die Hülle, `mensch:terminal`, drei Rückfall-Zeilen, die fremde Zeile, nicht_zugeordnet, und `sicherung.update` beim Update
ERWARTET_NICHT_BELEGBAR = {"mensch_nur_umgebung": 3, "huelle_mensch_behauptet": 1, "rueckfall_stab": 3, "ohne_regel": 1, f"korrektur:{NICHT_ZUGEORDNET}": 1}
# Starter ohne `run`: L-1 aus dem Takt (Annahme, Warnung, Sperre nehmen und lösen, Lauf, Buchung)
ERWARTET_OFFEN = {"fuer_wen.identitaet": 6, "fuer_wen.herkunft": 6}


class Altbestand(FirmaTest):
    def setUp(self):
        super().setUp()
        self.zeilen = []
        for art, daten, agent, run, ergebnis, _ in ALTBESTAND:
            if art == "sicherung.sichern" and agent == "sicherung":
                self.manifest(self.zeilen[-1], "firma-20261114T120000Z.tar.gz")
                daten = {**daten, "hash_kopf": self.zeilen[-1]["hash"]}
            self.zeilen.append(alt(art, daten, agent, run, ergebnis))
        self.seq = {klasse: z["seq"] for z, (*_, klasse) in zip(self.zeilen, ALTBESTAND) if klasse in (ARCHITEKT_WORT, ARCHITEKT_MELDUNG, NICHT_ZUGEORDNET)}
        kette = kern.kette_pruefen()
        self.assertTrue(kette["ok"], kette)
        self.kopf_vorher, self.anzahl_vorher = kette["kopf"], kette["eintraege"]
        self.bytes_vorher = kern.nachweis_pfad().read_bytes()
        self.assertTrue(all(e.get("v") is None for e in self.kette()), "Fassung 1")
        self.assertIsNone(kern.grenze())

    def manifest(self, kopfzeile, name, hash_kopf=None):
        """Ein Archiv wie `sicherung.sichern`: `manifest.json` als erstes Glied, mit Kopf und Zahl der Einträge zu diesem Zeitpunkt."""
        ablage = self.home / "sicherung"
        ablage.mkdir(exist_ok=True)
        roh = json.dumps({"format": 1, "hash_kopf": hash_kopf or kopfzeile["hash"], "eintraege": kopfzeile["seq"], "pruefsummen": {}}).encode("utf-8")
        with tarfile.open(ablage / name, "w:gz") as archiv:
            info = tarfile.TarInfo("manifest.json")
            info.size, info.mtime = len(roh), int(time.time())
            archiv.addfile(info, io.BytesIO(roh))

    def update(self):
        """Das Update von 0.13.0 in seiner echten Reihenfolge (k0140-5): erzeugen im neuen Code ohne Grenze, `sicherung.update` im alten Prozess (Fassung 1)."""
        with kern.im_kontext(kern.plattform_kontext("bootstrap")):
            kern.nachweis("bootstrap.erzeugen", {"anlass": "update", "version": "0.14.0"}, akteur="bootstrap", grenze_schreiben=False)
        return alt("sicherung.update", {"alt": "a" * 40, "neu": "b" * 40}, "mensch:gruender")

    def csv(self, *zeilen, kopf="seq,klasse"):
        datei = self.home / f"korrektur-{len(list(self.home.glob('korrektur-*.csv'))) + 1}.csv"
        datei.write_text("\n".join([kopf, *zeilen]) + "\n", encoding="utf-8")
        return str(datei)

    def rufe(self, *argumente, mensch=True):
        ausgabe = io.StringIO()
        with (self.als(None) if mensch else contextlib.nullcontext()), contextlib.redirect_stdout(ausgabe):
            code = cli.main(list(argumente))
        text = ausgabe.getvalue()
        return code, text.split("\n", 1)[0], json.loads(text.split("\n", 1)[1]) if "\n" in text.strip() else {}

    def korrektur_csv(self):
        return self.csv(*(f"{self.seq[k]},{k}" for k in (ARCHITEKT_WORT, ARCHITEKT_MELDUNG, NICHT_ZUGEORDNET)))

    def test_update_korrektur_pruefen(self):
        """Abnahmetest 8: Zahlen je Regel vor der Grenze, null unbekannt ab der Grenze, derselbe Kopf bis zur Grenze, alte Zeilen Byte für Byte gleich."""
        update = self.update()
        code, kopf, daten = self.rufe("nachweis", "korrektur", "--datei", self.korrektur_csv(), "--grund", "Zuordnung der Wrapper-Zeilen des Architekten",
                                      "--mensch", "gruender")
        self.assertEqual((code, kopf), (0, f"DECIDED {daten['seq']}"), daten)
        self.assertEqual((daten["anzahl"], daten["neu"], daten["klassen"]), (3, True, {ARCHITEKT_MELDUNG: 1, ARCHITEKT_WORT: 1, NICHT_ZUGEORDNET: 1}))
        grenze = kern.grenze()
        self.assertEqual(grenze, update["seq"] + 1, "der Grenzeintrag kommt mit dem ersten Eintrag eines neuen Prozesses, hier der Korrektur")
        korrektur = self.kette()[-1]
        self.assertEqual((korrektur["art"], korrektur["seq"], korrektur["agent"], korrektur["art_akteur"], korrektur["beleg"]),
                         (nachweis.KORREKTUR_ART, grenze + 1, "mensch:gruender", "mensch", "tty"))
        self.assertEqual(korrektur["daten"]["liste"], [
            {"seq": self.seq[ARCHITEKT_WORT], "wer": "unternehmensarchitekt", "fuer": "mensch:gruender", "herkunft": "chat", "klasse": ARCHITEKT_WORT},
            {"seq": self.seq[ARCHITEKT_MELDUNG], "wer": "unternehmensarchitekt", "fuer": "mensch:gruender", "herkunft": "frueheres_wort_oder_dauerauftrag", "klasse": ARCHITEKT_MELDUNG},
            {"seq": self.seq[NICHT_ZUGEORDNET], "wer": "nicht_belegbar", "fuer": "nicht_belegbar", "herkunft": "nicht_belegbar", "klasse": NICHT_ZUGEORDNET}])
        self.assertEqual(korrektur["daten"]["sha256"], nachweis._liste_hash(korrektur["daten"]["liste"]))
        roh = json.dumps(korrektur, ensure_ascii=False)
        self.assertNotIn(str(self.home), roh, "kein Pfad, auch nicht der CSV-Datei")
        self.assertNotIn("korrektur-", roh)

        code, kopf, daten = self.rufe("pruefen", "--nachweis", "--kopf-vorher", self.kopf_vorher)
        self.assertEqual((code, kopf), (0, "DECIDED"), daten)
        self.assertEqual([e["pruefung"] for e in daten["ergebnisse"]], ["kette", "nachweis"])
        z = daten["nachweis"]
        vor, ab = z["vor_grenze"], z["ab_grenze"]
        self.assertEqual(z["grenze"], grenze)
        self.assertEqual(vor["abgeleitet"], ERWARTET_ABGELEITET)
        self.assertEqual((vor["korrigiert"], vor["korrigiert_je_klasse"]), (2, {ARCHITEKT_WORT: {"freigabe.erteilen": 1}, ARCHITEKT_MELDUNG: {"aussen.beginnen": 1}}))
        self.assertEqual((vor["nicht_belegbar"], vor["nicht_belegbar_je_regel"]), (sum(ERWARTET_NICHT_BELEGBAR.values()), ERWARTET_NICHT_BELEGBAR))
        self.assertEqual(vor["fassung_2"], 1, "bootstrap.erzeugen beim Update steht vor der Grenze")
        self.assertEqual(vor["offen_je_feld"], ERWARTET_OFFEN)
        self.assertEqual(vor["zeilen"], grenze - 1)
        self.assertEqual(sum(vor["abgeleitet"].values()) + vor["korrigiert"] + vor["nicht_belegbar"] + vor["fassung_2"], vor["zeilen"], "die Töpfe teilen die Zeilen auf")
        self.assertEqual((ab["zeilen"], ab["unbekannt"], ab["liste"]), (2, 0, []), "Grenzeintrag und Korrektur, gezählt vor dem eigenen cli.pruefen: null unbekannt")
        self.assertEqual(nachweis.unbekannt_ab_grenze(), [])
        self.assertEqual(z["kopf"]["vorher"], {"kopf": self.kopf_vorher, "seq": self.anzahl_vorher, "gleich": True})
        self.assertEqual((z["kopf"]["bis"], z["kopf"]["kopf"], z["kopf"]["verkettet"]), (grenze - 1, update["hash"], True))
        self.assertEqual(z["kopf"]["sicherung"], {"archiv": "firma-20261114T120000Z.tar.gz", "eintraege": self.anzahl_vorher - 1, "gleich": True})
        self.assertTrue(z["ok"])
        info = next(e for e in daten["ergebnisse"] if e["pruefung"] == "nachweis")["info"]
        for teil in (f"Grenze {grenze}", "ab der Grenze 2 Zeilen, 0 unbekannt", "korrigiert 2", "nicht belegbar 9", "sperre_lauf 4", f"Kopf bis {grenze - 1}"):
            self.assertIn(teil, info)

        self.assertTrue(kern.nachweis_pfad().read_bytes().startswith(self.bytes_vorher), "alte Zeilen Byte für Byte unverändert")
        self.assertEqual(self.kette()[self.anzahl_vorher - 1]["hash"], self.kopf_vorher, "derselbe Kopf vor und nach dem Update")
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_auskunft_je_alter_zeile_mit_regel_und_grund(self):
        """`auskunft` liefert für jede alte Zeile `quelle` abgeleitet, korrigiert oder nicht_belegbar mit Regel und Fundstelle; jedes `nicht_belegbar` hat einen Grund."""
        self.update()
        with self.als(None):
            self.ok(nachweis.korrektur_mensch("gruender", self.korrektur_csv(), "Zuordnung"))
        kette = self.kette()
        s = nachweis.sicht(kette)
        grenze = kern.grenze()
        for e, (art, _, agent, _, _, erwartet) in zip(kette, ALTBESTAND):
            with self.subTest(seq=e["seq"], art=art):
                a = nachweis.auskunft(e, s)
                self.assertEqual(a, nachweis.auskunft(e), "mit und ohne Index dasselbe")
                self.assertEqual(nachweis.auskunft_luecken(e, s), [], "nie unbekannt")
                self.assertIn(a["quelle"], nachweis.QUELLEN)
                self.assertEqual(a["regel"], erwartet if erwartet in nachweis.REGELN else f"korrektur:{erwartet}")
                self.assertTrue(a["fundstelle"])
                if erwartet in nachweis.REGELN:
                    self.assertEqual(a["quelle"], nachweis.REGELN[erwartet][0])
                    self.assertTrue(set(a["nicht_belegbar"].values()) <= {erwartet, "starter_nicht_belegt"}, a["nicht_belegbar"])
                for frage in nachweis.FRAGEN:
                    for name, wert in (a[frage].items() if isinstance(a[frage], dict) else (("", a[frage]),)):
                        if wert == nachweis.NICHT_BELEGBAR:
                            self.assertIn(f"{frage}.{name}", a["nicht_belegbar"], "nicht belegbar nur mit Grund")
                if agent:
                    self.assertEqual(a["wer"]["eingetragen"], agent, "der Wert der alten Zeile bleibt sichtbar")
        self.assertEqual(grenze, len(ALTBESTAND) + 3)
        nach_art = {(e["art"], e["seq"]): nachweis.auskunft(e, s) for e in kette[:len(ALTBESTAND)]}
        loesen = nach_art[("kern.sperre_loesen", 9)]
        self.assertEqual((loesen["wer"]["identitaet"], loesen["wie"]["lauf"], loesen["fuer_wen"]["identitaet"]), ("launcher", "L-1", "nicht_belegbar"),
                         "der Lauf kommt aus der Begleitzeile, der Starter aus dem Takt ist nicht belegt")
        vom_stab = nach_art[("launcher.lauf", 14)]
        self.assertEqual((vom_stab["wer"]["identitaet"], vom_stab["fuer_wen"], vom_stab["wie"]["lauf"], vom_stab["wie"]["prozess"]),
                         ("a1-po", {"identitaet": "stabs-agent", "eigenes_mandat": False, "herkunft": "lauf:L-2"}, "L-3", "launcher"))
        wort = nach_art[("freigabe.erteilen", self.seq[ARCHITEKT_WORT])]
        self.assertEqual((wort["quelle"], wort["wer"], wort["fuer_wen"]["identitaet"], wort["fuer_wen"]["herkunft"], wort["wie"]["beleg"], wort["korrektur"]["klasse"]),
                         ("korrigiert", {"identitaet": "unternehmensarchitekt", "art_akteur": "agent", "eingetragen": "mensch:gruender", "behauptet": "mensch:gruender"},
                          "mensch:gruender", "chat", "korrektur", ARCHITEKT_WORT), "die Korrektur gewinnt über die Regel mensch_nur_umgebung")
        huelle = nach_art[("aussen.beginnen_mensch", 24)]
        self.assertEqual((huelle["quelle"], huelle["wer"]["identitaet"], huelle["wer"]["behauptet"]), ("nicht_belegbar", "nicht_belegbar", "mensch:gruender"))
        takt = nach_art[("takt.einmal", 11)]
        self.assertEqual((takt["wer"]["art_akteur"], takt["fuer_wen"], takt["wie"]["prozess"]), ("plattform", {"identitaet": "takt", "eigenes_mandat": True, "herkunft": "takt"}, "takt"))

    def test_ab_der_grenze_bleibt_fassung_1_unbekannt_und_pruefen_wird_rot(self):
        """„Null unbekannt“ streng ab dem Grenzeintrag: Eine Zeile der Fassung 1 danach (ein Takt mit altem Code im Speicher, k0140-4) bekommt keine Sicht."""
        self.update()
        kern.nachweis("probe.danach")
        nachzuegler = alt("kern.sperre_nehmen", {"agent": "takt", "gegenstand": "takt", "run": "takt"})
        self.assertGreater(nachzuegler["seq"], kern.grenze())
        self.assertIn("wer.art_akteur", nachweis.auskunft_luecken(nachzuegler))
        self.assertNotIn("quelle", nachweis.auskunft(nachzuegler))
        code, kopf, daten = self.rufe("pruefen", "--nachweis")
        self.assertEqual((code, kopf), (1, "REFUSED pruefung_fehlgeschlagen"))
        self.assertEqual(daten["nachweis"]["ab_grenze"]["unbekannt"], 1)
        self.assertEqual([p["seq"] for p in daten["nachweis"]["ab_grenze"]["liste"]], [nachzuegler["seq"]])
        self.assertIn(f"1 unbekannt: {nachzuegler['seq']} kern.sperre_nehmen", next(e for e in daten["ergebnisse"] if e["pruefung"] == "nachweis")["info"])
        self.assertEqual(self.letzter("cli.pruefen")["daten"]["pruefungen"], {"kette": True, "nachweis": False})
        with self.als(None):
            self.nein(nachweis.korrektur_mensch("gruender", self.csv(f"{nachzuegler['seq']},{NICHT_ZUGEORDNET}"), "Zuordnung"), "korrektur_ziel_ungueltig")

    def test_korrektur_idempotent_und_die_juengere_gewinnt(self):
        self.update()
        datei = self.korrektur_csv()
        erste = self.rufe("nachweis", "korrektur", "--datei", datei, "--grund", "Zuordnung", "--mensch", "gruender")[2]
        laenge = len(self.kette())
        zweite = self.rufe("nachweis", "korrektur", "--datei", datei, "--grund", "anderer Grund, dieselbe Liste", "--mensch", "gruender")[2]
        self.assertEqual((zweite["seq"], zweite["sha256"], zweite["neu"]), (erste["seq"], erste["sha256"], False))
        self.assertEqual(len(self.kette()), laenge, "keine zweite Zeile")
        seq = self.seq[NICHT_ZUGEORDNET]
        code, _, dritte = self.rufe("nachweis", "korrektur", "--datei", self.csv(f"{seq},{ARCHITEKT_WORT}"), "--grund", "nachgetragen", "--mensch", "gruender")
        self.assertEqual((code, dritte["neu"]), (0, True))
        a = nachweis.auskunft(self.kette()[seq - 1])
        self.assertEqual((a["quelle"], a["korrektur"], a["wer"]["identitaet"]), ("korrigiert", {"seq": dritte["seq"], "klasse": ARCHITEKT_WORT}, "unternehmensarchitekt"))
        z = nachweis.altbestand_zaehlen()
        self.assertEqual((z["vor_grenze"]["korrigiert"], z["korrekturen"]["eintraege"], z["ok"]), (3, [erste["seq"], dritte["seq"]], True))

    def test_korrektur_verweigert(self):
        self.update()
        seq = self.seq[ARCHITEKT_WORT]
        stab_zeile = self.zeilen[1]["seq"]
        faelle = [
            (self.csv(f"{stab_zeile},{ARCHITEKT_WORT}"), "korrektur_ziel_ungueltig", "nur Zeilen unter mensch:*"),
            (self.csv(f"{seq},architekt_irgendwie"), "korrektur_klasse_unbekannt", "nur die festen Klassen"),
            (self.csv(f"{seq},{ARCHITEKT_WORT}", f"{seq},{NICHT_ZUGEORDNET}"), "korrektur_seq_doppelt", "jede Zeile einmal"),
            (self.csv(f"{seq},{ARCHITEKT_WORT},Text aus dem Chat", kopf="seq,klasse,notiz"), "korrektur_datei_ungueltig", "keine weiteren Spalten"),
            (self.csv(f"{seq},{ARCHITEKT_WORT},Text aus dem Chat"), "korrektur_datei_ungueltig", "keine weiteren Spalten"),
            (self.csv(f"{len(self.kette()) + 5},{ARCHITEKT_WORT}"), "korrektur_ziel_ungueltig", "die Zeile gibt es nicht"),
            (self.csv(), "korrektur_leer", "leere Liste"),
            (str(self.home / "fehlt.csv"), "korrektur_datei_fehlt", "Datei fehlt"),
        ]
        laenge = len(self.kette())
        for datei, grund, warum in faelle:
            with self.subTest(warum=warum):
                code, kopf, _ = self.rufe("nachweis", "korrektur", "--datei", datei, "--grund", "Zuordnung", "--mensch", "gruender")
                self.assertEqual((code, kopf.split(" ")[1]), (1, grund))
        code, kopf, _ = self.rufe("nachweis", "korrektur", "--datei", self.korrektur_csv(), "--grund", "", "--mensch", "gruender")
        self.assertEqual(kopf, "REFUSED pflichtfeld_leer:grund")
        code, kopf, _ = self.rufe("nachweis", "korrektur", "--datei", self.korrektur_csv(), "--grund", "x" * 201, "--mensch", "gruender")
        self.assertEqual(kopf, "REFUSED grund_zu_lang")
        bootstrap = next(e for e in self.kette() if e["art"] == "bootstrap.erzeugen")
        with self.als(None):
            self.nein(nachweis.korrektur_mensch("gruender", self.csv(f"{bootstrap['seq']},{ARCHITEKT_WORT}"), "Zuordnung"), "korrektur_ziel_ungueltig")
        korrekturen = [e for e in self.kette()[laenge:] if e["art"] == nachweis.KORREKTUR_ART]
        self.assertEqual(korrekturen, [], "keine Weigerung schreibt eine Korrektur")
        self.assertTrue(all(e["ergebnis"] == "REFUSED" for e in self.kette()[laenge:] if e["art"] != kern.GRENZE_ART), "jede Weigerung steht in der Kette")

    def test_nur_der_mensch_im_terminal(self):
        """Ein Agent und der Wrapper ohne Terminal werden verweigert; `korrektur_anhaengen` prüft den Kontext selbst, auch ohne die CLI."""
        self.update()
        datei = self.korrektur_csv()
        with self.als("stabs-agent"):
            self.nein(nachweis.korrektur_mensch("gruender", datei, "Zuordnung"), "nur_mensch_im_eigenen_terminal")
            with self.assertRaises(kern.Verweigert) as fehler:
                nachweis.korrektur_anhaengen([{"seq": self.seq[ARCHITEKT_WORT], "klasse": ARCHITEKT_WORT}], "Zuordnung")
            self.assertEqual(fehler.exception.grund, "korrektur_nur_mensch")
        with self.als(None):
            with self.assertRaises(kern.Verweigert) as fehler:
                nachweis.korrektur_anhaengen([{"seq": self.seq[ARCHITEKT_WORT], "klasse": ARCHITEKT_WORT}], "Zuordnung")
            self.assertEqual(fehler.exception.grund, "korrektur_nur_mensch", "die CLI ohne mensch_pruefen ist kein Mensch")
        with self.als(None):
            marke = kern._TESTNAHT.set({"terminal": False})
            try:
                self.nein(nachweis.korrektur_mensch("gruender", datei, "Zuordnung"), "nur_mensch_im_eigenen_terminal")
            finally:
                kern._TESTNAHT.reset(marke)
        # Der Wrapper, mit dem der Architekt bis 0.13.0 als Gruender gehandelt hat, als echter Kindprozess ohne Terminal
        wrapper = ["env", "-u", "CLAUDECODE", "-u", "COASE_AGENT", "-u", "COASE_RUN", "-u", "COASE_INSTANZ", "-u", "COASE_HOME", f"COASE_HOME={self.home}",
                   sys.executable, str(PLATTFORMEN_ORDNER / "cli.py"), "nachweis", "korrektur", "--datei", datei, "--grund", "Zuordnung", "--mensch", "gruender"]
        fertig = subprocess.run(wrapper, capture_output=True, text=True, stdin=subprocess.DEVNULL, env={**os.environ, "CLAUDECODE": "1", "COASE_AGENT": "unternehmensarchitekt"})
        self.assertEqual(fertig.returncode, 1, fertig.stdout + fertig.stderr)
        self.assertIn("REFUSED nur_mensch_im_eigenen_terminal", fertig.stdout)
        self.assertEqual([e for e in self.kette() if e["art"] == nachweis.KORREKTUR_ART], [])

    def test_ungueltige_korrektur_macht_pruefen_rot(self):
        """Eine Zeile `nachweis.korrektur`, die nicht vom Menschen im Terminal stammt oder deren Prüfsumme nicht passt, gilt nicht und färbt `pruefen` rot."""
        self.update()
        liste = [{"seq": self.zeilen[1]["seq"], "wer": "unternehmensarchitekt", "fuer": "mensch:gruender", "herkunft": "chat", "klasse": ARCHITEKT_WORT}]
        with self.als("stabs-agent"):
            kern.nachweis(nachweis.KORREKTUR_ART, {"liste": liste, "sha256": nachweis._liste_hash(liste)})
        a = nachweis.auskunft(self.zeilen[1])
        self.assertEqual((a["quelle"], a["regel"]), ("abgeleitet", "launcher_fuer_starter"), "die Korrektur des Agenten gilt nicht")
        z = nachweis.altbestand_zaehlen()
        self.assertEqual((z["ok"], z["korrekturen"]["ungueltig"]), (False, [self.kette()[-1]["seq"]]))

    def test_kopf_anders_als_vorher_ist_rot(self):
        self.update()
        kern.nachweis("probe.danach")
        z = nachweis.altbestand_zaehlen("f" * 64)
        self.assertEqual((z["ok"], z["kopf"]["vorher"]["gleich"]), (False, False))
        self.manifest(self.zeilen[-1], "firma-20261114T130000Z.tar.gz", hash_kopf="e" * 64)
        z = nachweis.altbestand_zaehlen()
        self.assertEqual((z["ok"], z["kopf"]["sicherung"]), (False, {"archiv": "firma-20261114T130000Z.tar.gz", "eintraege": self.zeilen[-1]["seq"], "gleich": False}))

    def test_ohne_grenze_und_frische_kette(self):
        """Vor dem ersten Eintrag der Fassung 2 ist alles Altbestand und nichts rot; eine Kette, die mit Fassung 2 beginnt, hat keinen Altbestand."""
        z = nachweis.altbestand_zaehlen()
        self.assertEqual((z["grenze"], z["ok"], z["vor_grenze"]["zeilen"], z["ab_grenze"]["zeilen"], z["kopf"]["bis"]), (None, True, len(ALTBESTAND), 0, len(ALTBESTAND)))
        self.assertEqual(sum(z["vor_grenze"]["abgeleitet"].values()) + z["vor_grenze"]["nicht_belegbar"], len(ALTBESTAND))


class FrischeKette(FirmaTest):
    def test_kein_altbestand(self):
        kern.nachweis("probe.eins")
        z = nachweis.altbestand_zaehlen()
        self.assertEqual((z["grenze"], z["ok"], z["vor_grenze"]["zeilen"], z["ab_grenze"], z["kopf"]), (0, True, 0, {"zeilen": 1, "unbekannt": 0, "quittiert": 0, "quittiert_liste": [], "liste": []},
                                                                                                       {"bis": 0, "kopf": kern.GENESIS, "ok": True}))
        with self.als(None):
            kern.mensch_pruefen("gruender")
            with self.assertRaises(kern.Verweigert) as fehler:
                nachweis.korrektur_anhaengen([{"seq": 1, "klasse": NICHT_ZUGEORDNET}], "Zuordnung")
        self.assertEqual(fehler.exception.grund, "korrektur_ziel_ungueltig")

    def test_defekte_kette_wird_nicht_gezaehlt(self):
        """Eine Zeile mitten in der Kette ist kein JSON: `pruefen` meldet das wie bisher unter `kette` und zählt nicht, statt mit einem internen Fehler abzubrechen."""
        for nummer in range(3):
            kern.nachweis("probe.eintrag", {"id": f"X-{nummer}"})
        pfad = kern.nachweis_pfad()
        zeilen = pfad.read_text(encoding="utf-8").split("\n")
        zeilen[1] = "{kaputt"
        pfad.write_text("\n".join(zeilen), encoding="utf-8")
        for argumente in (["pruefen", "--nachweis"], ["pruefen"]):
            ausgabe = io.StringIO()
            with self.subTest(argumente=argumente), self.als(None), contextlib.redirect_stdout(ausgabe):
                self.assertEqual(cli.main(argumente), 1)
            for teil in ("zeile 2: kein json", "nicht gezählt: Kette defekt"):
                self.assertIn(teil, ausgabe.getvalue())
            self.assertNotIn("interner_fehler", ausgabe.getvalue())


if __name__ == "__main__":
    unittest.main()


class ArchitektWeg(unittest.TestCase):
    """Richtung Gruender 14.11.: Der Architekt hängt die Korrektur auf Gruenders Wort im Chat an (`--als architekt --chat-klausel …`), nie unter einem Dauerauftrag."""

    def test_befugt_nur_mensch_im_terminal_oder_architekt_mit_chat(self):
        chat = {"art": "chat", "sitzung": "session_x", "zeit": "2026-11-15T09:00:00+01:00", "klausel": "Häng die Korrektur an.", "sha256": "0" * 64}
        architekt = {"agent": "unternehmensarchitekt", "art_akteur": "agent", "fuer": "mensch:gruender", "herkunft": "chat", "beleg": "umgebung", "auftrag": chat}
        self.assertTrue(nachweis._korrektur_befugt(architekt))
        self.assertTrue(nachweis._korrektur_befugt({"agent": "mensch:gruender", "art_akteur": "mensch", "beleg": "tty"}))
        self.assertFalse(nachweis._korrektur_befugt({**architekt, "herkunft": "dauerauftrag:DA-1", "auftrag": {"art": "dauerauftrag", "id": "DA-1"}}))
        self.assertFalse(nachweis._korrektur_befugt({**architekt, "auftrag": {**chat, "klausel": ""}}))
        self.assertFalse(nachweis._korrektur_befugt({**architekt, "fuer": "mensch:sparring"}))
        self.assertFalse(nachweis._korrektur_befugt({**architekt, "agent": "stabs-agent"}))
        self.assertFalse(nachweis._korrektur_befugt({"agent": "mensch:gruender", "art_akteur": "mensch", "beleg": "umgebung"}))
