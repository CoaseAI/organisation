"""Ein Aufruf je Handlung der CLI (`./firma`), mit Argumenten, die bis zur Funktion kommen, und `_handlungen()`, die Handlungen des Parsers. Hilfsdatei ohne
Tests (S-685): Vorher standen beide in der Testdatei, die heute plattformen/tests/test_kern_identitaet.py heißt; sie stehen hier, damit kein Testmodul ein anderes Testmodul dafür
importieren muss. Jede neue Handlung des Parsers braucht hier eine Zeile (Checked by: plattformen/tests/test_kern_identitaet.py,
CliOhneMensch.test_jede_handlung_der_cli_ist_eingeordnet_und_haelt_ihre_klasse, und plattformen/tests/test_b_k1_ablaufgraph.py,
Probeaufruf.test_jede_handlung_der_cli_ausser_den_lesenden_wird_verweigert). Importiert kein Testmodul; `cli` erst beim Aufruf, wenn `hilfe` den Ordner der
Plattformen in den Suchpfad gesetzt hat."""
import argparse


def _handlungen():
    """Jede Handlung, die der Parser kennt: `<befehl>` oder `<befehl>.<aktion>` (bei wahlfreier Aktion beides)."""
    import cli
    unter = next(a for a in cli._parser()._actions if isinstance(a, argparse._SubParsersAction))
    handlungen = set()
    for name, teil in unter.choices.items():
        aktion = next((a for a in teil._actions if a.dest == "aktion"), None)
        if aktion is None or aktion.nargs == "?":
            handlungen.add(name)
        if aktion is not None:
            handlungen |= {f"{name}.{wahl}" for wahl in aktion.choices}
    return handlungen


# Ein Aufruf je Handlung, mit Argumenten, die bis zur Funktion kommen.
AUFRUFE = {
    "stand": ("--json",), "retro.protokoll": ("T-1",),  # S-615
    "messregeln.pruefen": ("Z-1", "--wellen", "k1"),  # S-477
    "detail": ("2026-12-01#toolu_1",),  # S-616
    "status": (), "lage": (), "dashboard": (), "token": (), "kette": ("S-1",), "trace": ("V-1",),"pruefen": ("--nachweis",), "zustimmungen": (), "messlaeufe": (), "freigabe": (), "freigabe.liste": (), "planung.zeigen": (),
    "aussen.liste": (), "aussen.zeigen": ("AS-1",), "pruefumgebung.zeigen": (), "dauerauftrag.liste": (), "umgebung.pruefen": (),  # U1a (Umzug WSL)
    "lauf": ("a1-autor-1", "--auftrag", "x"), "takt": ("--einmal",), "waechter": (), "sitzung": ("T-1",), "stop": (), "sichern": (), "bericht": (), "austausch.senden": (), "austausch.holen": (),
    "freigabe.erteilen": ("A-1", "--mensch", "gruender"), "freigabe.ablehnen": ("A-1", "--mensch", "gruender"), "start": (), "stab": (), "architekt": (), "update": (),
    "nachweis.korrektur": ("--datei", "x.csv", "--grund", "g", "--mensch", "gruender"), "austausch.verbinden": ("x",),
    "ziel.anlegen": (), "ziel.epic": ("Z-1",), "ziel.abnehmen": ("Z-1",), "ziel.nachplanen": ("Z-1", "--grund", "g"),
    "ziel.eroeffnen": ("--thema", "t"), "ziel.beenden": ("ZV-1", "--grund", "g"),  # S-552
    "ziel.runde": ("Z-1",), "ziel.antworten": ("Z-1", "--nummer", "1", "--urteil", "zurueck"),  # S-553
    "ziel.teilfreigabe": ("A-1", "--frei", "k1", "--zurueck", "k2=g"),  # S-546
    "planung.starten": (), "planung.impuls": ("PL-1", "--grund", "g"), "planung.entfernen": ("PL-1", "--ziel", "Z-1"), "planung.go-vorab": ("PL-1", "--grund", "g"),
    "planung.go-vorab-widerrufen": ("PL-1", "--grund", "g"),
    "planung.go-vorab-schalten": ("go_vorab_bindung", "an", "--grund", "g"),  # S-711: nur der Gründer im eigenen Terminal
    "planung.go-vorab-widerrufen-architekt": ("PL-1", "--befund", "b"),  # S-711: nur der Architekt mit --als architekt
    "aussen.widerrufen-architekt": ("AS-1", "--befund", "b"),  # S-711: ebenso
    "planung.zurueckstellen": ("PL-1", "Z-1:k1", "--grund", "g"),  # 0.16.6, OPL-51
    "planung.zurueckstellung-zuruecknehmen": ("PL-1", "Z-1:k1", "--grund", "g"),  # Nachbesserung S-484: nur der Gründer im eigenen Terminal
    "story.fortsetzen": ("S-1", "--grund", "g"),
    "story.entsperren": ("S-1", "--grund", "g"),  # S-467 (Nachbesserung, Befund 3): nur der Architekt, nur mit Schalter
    "story.extern-abnehmen": ("S-1", "--ref", "abc1234", "--grund", "g"),  # E2b: nur der Gründer im eigenen Terminal
    "story-entsperren.einschalten": ("--grund", "g"), "story-entsperren.ausschalten": ("--grund", "g"),  # S-467: nur der Gründer im eigenen Terminal
    "aussen.beginnen": ("AS-1",), "aussen.abschliessen": ("AS-1", "--notiz", "n"), "aussen.ablehnen": ("AS-1", "--grund", "g"), "aussen.widerrufen": ("AS-1", "--grund", "g"),
    "aussen.ablegen": ("AS-1",), "verwerfen": ("S-1", "--grund", "g"), "pruefumgebung.bauen": (),
    "produkt.integrieren": ("S-1",), "produkt.uebernahme": ("Z-1",), "produkt.anlegen": ("p",), "produkt.regeln": ("p",), "produkt.abgleichen": ("p",),
    "produkt.vorspulen": ("p",),  # Notfallpatch 0.19.0-2: nur der Gründer im eigenen Terminal
    "sicherung.wiederherstellen": (),  # RS-04: nur der Gründer im eigenen Terminal
    "sicherung.umzug": (),  # U15b (Umzug WSL): nur der Gründer im eigenen Terminal (`handlung_weg.lesen_nur_terminal`)
    "team.anlegen": ("M2",), "team.einstellen": ("m2-x-1",), "team.ergaenzen": ("M2",), "plan": ("einheit", "A", "betrieb", "100"), "kosten": ("p", "fix", "1"), "eingang": (),
    "dauerauftrag.erteilen": ("--umfang", "verwerfen"), "dauerauftrag.widerrufen": ("DA-1", "--grund", "g"),
    "kriterium.ergebnis": ("S-1", "s1", "--status", "erfuellt", "--beleg", "b"),  # 0.15.0, Baustein c
    "verantwortung": ("--luecken",),  # 0.16.0, Baustein 1
    "architekt.lage": ("--json",), "einspielen": ("--ref", "x"),  # Patch 0.16.7, W5 und W6
    "wochenbudget.liste": (), "wochenbudget.setzen": ("O", "100"),  # 0.16.6, Teil 2
    "messlauf-container.einschalten": (), "messlauf-container.ausschalten": (),  # S-767
    "messlauf-fernvergabe.einschalten": (), "messlauf-fernvergabe.ausschalten": (),  # S-782: nur der Gründer im eigenen Terminal
    "rechner.setzen": ("main",), "rechner.zeigen": (),  # O168: setzen nur der Gründer im eigenen Terminal, zeigen liest
    "befund.schliessen": ("BF-1", "--beleg", "ML-1 x.py:1", "--grund", "g"),  # S-912 (BF-481): nur der Gründer im eigenen Terminal
    "buendel.uebernehmen": ("x.bundle", "0" * 40),  # BP2-S2.1 (S-1223): nur der Gründer im eigenen Terminal
    "auftrag_an": ("a1-po", "--datei", "x"),  # S-419
    "aussen.arbeitsplatz-erteilen": ("--schluessel", "0" * 64), "aussen.arbeitsplatz-widerrufen": ("AP-1",),  # S-441
    "aussen.arbeitsplatz-abschliessen": ("AS-1", "--sha256", "0" * 64),
    "aussen.live-abgleichen": ("AS-1",),  # S-1036 (K14)
    "werkstatt.raeumen": (),  # S-654
    "paketantrag": ("x.json", "--nach", "antrag_gestellt"),  # S-601
    "pruefvermerk.buchen": (),  # S-666
    "stab.rueckgabe": ("PL-1", "--grund", "g"), "stab.epic-anlegen": ("Z-1",), "stab.zweites-auge": ("DL-1", "--ergebnis", "e"),  # S-725: nur der Stab
    "stab.schalten": ("rueckgabe", "an", "--grund", "g"),  # S-725: nur der Gründer im eigenen Terminal
    "ziel.akteur": ("Z-1", "--schluessel", "k1", "--misst", "Architekt"),  # S-722 (b): Gründer im eigenen Terminal oder der Architekt mit --als architekt
    "aussen.kriterium-nachtragen": ("AS-1", "--kriterium", "Z-1:k1"), "aussen.zweck": ("AS-1", "--zweck", "z", "--impuls", "IM-1"),  # S-722: nur der Architekt
    "messakteur.schalten": ("ziel_akteur", "an", "--grund", "g"),  # S-722: nur der Gründer im eigenen Terminal
    "produkt.richten": ("p",),  # S-723 (a): nur im Werkzeugschritt des Architekten
    "werkzeugschritt.schalten": ("git_richten", "an", "--grund", "g"),  # S-723: nur der Gründer im eigenen Terminal
    "mandatsblock.einschalten": ("--grund", "Antrag A-1"), "mandatsblock.ausschalten": ("--grund", "g"),  # S-479: nur der Gründer im eigenen Terminal
    "k6.schalten": ("epic_e_po", "an", "--grund", "g"), "k6.zieltore": ("--prozess", "PZ-1", "--grund", "g"),  # S-693: nur der Gründer im eigenen Terminal
    "k9.schalten": ("story_besetzen", "an", "--grund", "g"), "k9.liste": (),  # S-817: schalten nur der Gründer im eigenen Terminal, liste liest nur
    "eingriff.melden": (),  # S-670
    "vollmacht.widerrufen": (),  # S-696, E16-15a
    "vollmacht.setzen": (),  # S-696, E16-15b
    "ticket.liste": (),  # S-577
    "ticket.einschalten": ("--recht", "beginnen", "--grund", "g"), "ticket.ausschalten": ("--recht", "beginnen", "--grund", "g"),  # S-569
    "p2.einschalten": ("--grund", "g"), "p2.ausschalten": ("--grund", "g"),  # S-564
    "p2.beitraege": ("einschalten", "--grund", "g"), "p2.impuls": ("einschalten", "--grund", "g"),  # S-564 (Rechte-Teil): nur der Gründer im eigenen Terminal
    "p2.pruefer-benennen": ("a1-autor-1",), "p2.pruefer-widerrufen": ("a1-autor-1",),  # S-565
    "planpruefer.einschalten": ("--grund", "g"), "planpruefer.ausschalten": ("--grund", "g"),  # S-486
    "planpruefer.benennen": ("a1-autor-1",), "planpruefer.widerrufen": ("a1-autor-1",),  # S-485
    "planpruefer.bedingungen": ("PL-1",), "planpruefer.auftrag": ("PL-1", "AU-1"),  # S-484
    "sandbox.messen": (),  # S-1461
    "dienstleister.liste": (), "dienstleister.kontakte": ("x", "--adresse", "a@example.org"),  # S-1495
    "planpruefer.werkzeug-einschalten": ("--grund", "g"), "planpruefer.werkzeug-ausschalten": ("--grund", "g"),  # S-485 (Rechte-Teil): nur der Gründer im eigenen Terminal
    "planpruefer.option-b-einschalten": ("--grund", "g"), "planpruefer.option-b-ausschalten": ("--grund", "g"),  # S-487
    "planpruefer.k6-einschalten": ("--grund", "g"), "planpruefer.k6-ausschalten": ("--grund", "g"),  # S-691 (R-35)
    "planpruefer.k6-zwischen-einschalten": ("--grund", "g"), "planpruefer.k6-zwischen-ausschalten": ("--grund", "g"),  # S-692 (R-35, k6-Zwischen)
    "planpruefer.ruecknahme-einschalten": ("--grund", "g"), "planpruefer.ruecknahme-ausschalten": ("--grund", "g"),  # E1-c2 (k11-33 Nr. 3): nur der Gründer im eigenen Terminal
    "planpruefer.probelauf-widerrufen": ("PPR-1", "--grund", "g"),  # S-1676: nur der Gründer im eigenen Terminal
    "planpruefer.b-setzen": ("Z-1", "--betrag", "100"),  # Nachbesserung S-483 (k7-Richtwert): nur der Gründer im eigenen Terminal
    "zielmittel.einschalten": ("G-35", "--grund", "g"), "zielmittel.ausschalten": ("G-35", "--grund", "g"),  # S-455
    "zielmittel-architekt.erhoehen": ("Z-1", "--topf", "betrieb", "--betrag", "180", "--regel", "k8-BD"),  # S-455 (Befund 4): nur der Architekt
    "zielmittel-architekt.blocken": ("Z-1", "--topf", "betrieb", "--regel", "R-28", "--grund", "g"),  # mit --als architekt und Chat, je hinter dem Schalter
    "ziel.anhalten": ("Z-1", "--grund", "g"), "ziel.fortsetzen": ("Z-1", "--grund", "g"),  # S-456
    "zielhalt.einschalten": ("--grund", "g"), "zielhalt.ausschalten": ("--grund", "g"),  # S-456: Schalter, nur der Gründer
    "adhoc.abschliessen": ("AH-1", "--beleg", "b"),  # S-590: Mensch als Eigner
    "adhoc.einschalten": ("--grund", "g"), "adhoc.ausschalten": ("--grund", "g"),  # S-590: nur der Gründer im eigenen Terminal
    "adhoc.ersetzen-einschalten": ("--grund", "g"), "adhoc.ersetzen-ausschalten": ("--grund", "g"),  # S-1664: ebenso
    "vollmacht.aussen-einschalten": ("--grund", "g"), "vollmacht.aussen-ausschalten": ("--grund", "g"),  # S-669: nur der Gründer im eigenen Terminal
    "vollmacht.beleg-einschalten": ("--grund", "g"), "vollmacht.beleg-ausschalten": ("--grund", "g"),  # S-667: nur der Gründer im eigenen Terminal
    "konsequenzimpuls.einschalten": ("--grund", "g"), "konsequenzimpuls.ausschalten": ("--grund", "g"),  # S-582 (Rechte-Teil): nur der Gründer im eigenen Terminal
    "anfrage.einschalten": ("eingang", "--grund", "g"), "anfrage.ausschalten": ("eingang", "--grund", "g"),  # S-1554: nur der Gründer im eigenen Terminal
    "anfrage.zurueckgehalten": (), "anfrage.lesen": ("TK-1",), "anfrage.verwerfen": ("TK-1", "--grund", "g"),  # S-1497: nur der Gründer
    "anfrage.kennzeichnen": ("TK-1",),  # S-1501: nur der Gründer
    "anfrage.antwort": ("TK-1",), "anfrage.freigeben": ("TK-1", "--summe", "0" * 64),  # S-1506: nur der Gründer
    "partner.einschalten": ("P-1", "--grund", "g"), "partner.ausschalten": ("P-1", "--grund", "g"),  # S-1630: nur der Gründer im eigenen Terminal
    "partner.vertrag": ("P-1", "--sha256", "0" * 64, "--datum", "2026-01-01"),  # S-1630
}
