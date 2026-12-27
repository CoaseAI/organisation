"""S-692 (Z-38 A-k6, Feature F-178, k1; Träger R-35, k6-Zwischen, C-09 Teil 1): Kriterienänderung 3, Zwischenfreigaben der Art kriterium durch den Architekten
mit Prüfbericht.

Eine Freigabe der Art kriterium an einer Story (Entscheidung E1: nur Story) in einem freigegebenen Ziel geht an den Architekten statt an den Gründer
(`menschwarten`, `an` architekt: 0 Anfragen beim Gründer). Der Architekt erteilt sie nur auf dem Weg von S-691: Zustimmung des E-PO und `planung.pruefung`
bestanden zum Plan-Hash nach der Änderung, vier Ketteneinträge und Fortschreibung. Eingeschaltet endet für diese Fälle sein Weg ohne Prüfbericht; das Terminal
des Gründers bleibt Notweg und steht in der Kette als `zwischenfreigabe: gruender` (Entscheidung E2). Grundlage ist R-35, ein eigener Schalter des Gründers
(`planpruefung.zwischen_schalter`, ohne Migration in `kriterien_k6_schalter`), ausgeliefert aus; er wirkt nur zusammen mit dem Schalter von S-691. Eingeschaltet
wird nur in der Fixture über den Weg des Gründers. Der Planprüfer gilt in der Fixture wie in den Tests der Vorgänger (`test_s691_kriterien_k6.Aufbau`)."""
import contextlib
import json
import os
import unittest
from unittest import mock

import test_s691_kriterien_k6 as k6  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal
from test_handlung_weg import architekt

import backlog
import freigabe
import handlung_weg
import kern
import menschwarten
import planpruefung

GRUND = "Mandatsfreigabe R-35, Zwischenfreigaben"
ERSETZEN = {"messbar": "Ladezeit unter 2 s", "pruefart": "zahl"}


class Aufbau(k6.Aufbau):
    """Freigegebene Planung wie in S-691. Beide Schalter bleiben aus, bis ein Test sie über den Weg des Gründers einschaltet."""

    def zwischen_ein(self):
        with self.als(None):
            return self.ok(planpruefung.zwischen_einschalten_mensch("gruender", GRUND))["id"]

    def zwischen_aus(self):
        with self.als(None):
            return self.ok(planpruefung.zwischen_ausschalten_mensch("gruender", "Befund"))["id"]

    def zwischen(self):
        with kern.lesen() as db:
            return planpruefung.zwischen_schalter(db)

    def wartet(self, kennung):
        """Auf wen die Freigabe in „wartet auf Mensch“ wartet, je Eintrag."""
        with kern.lesen() as db:
            return [e["an"] for e in menschwarten.liste(db) if e["art"] == "freigabe" and e["kennung"] == kennung]

    def beim_gruender(self):
        """A4: die Einträge in „wartet auf Mensch“ mit `an` gruender, die Freigaben der Art kriterium sind."""
        with kern.lesen() as db:
            kriterium = {z["id"] for z in db.execute("SELECT id FROM freigaben WHERE art = 'kriterium'")}
            return [e for e in menschwarten.liste(db) if e["art"] == "freigabe" and e["an"] == "gruender" and e["kennung"] in kriterium]

    def bereit(self, **antrag):
        """Beide Schalter an, Antrag an einem Kriterium der Story, der E-PO stimmt zu. Liefert (Antrag, Freigabe der Art kriterium)."""
        self.zwischen_ein()
        return self.bereit_zur_erteilung(**antrag)

    def erteilung(self, kennung):
        """Der Ketteneintrag der Erteilung (DECIDED)."""
        return [e for e in self.kette() if e["art"] == "freigabe.erteilen" and e["ergebnis"] == "DECIDED" and e["daten"].get("id") == kennung][-1]

    def gruender_erteilt(self, kennung):
        with self.als(None):
            return freigabe.erteilen(kennung, "gruender")

    def freigabe_status(self, kennung):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM freigaben WHERE id = ?", (kennung,)).fetchone()["status"]


class S692Schalter(Aufbau):
    def test_s692_aus_bleibt_aus(self):
        """Ausgeliefert (keine Zeile des Schalters) ist die Befugnis nicht erreichbar, auch bei eingeschaltetem k6: Die Freigabe wartet auf den Gründer, der
        Architekt erteilt ohne Prüfbericht nicht (`pruefung_fehlt`, wie mit S-691), und die Kette trägt keine Zwischenfreigabe."""
        self.assertIsNone(self.zwischen())
        kennung, freigabe_id = self.bereit_zur_erteilung()
        self.assertEqual(self.wartet(freigabe_id), ["gruender"])
        self.assertEqual([e["kennung"] for e in self.beim_gruender()], [freigabe_id])
        self.nicht_erteilt(freigabe_id, "pruefung_fehlt")
        self.assertEqual(self.wartet(freigabe_id), ["gruender"])
        self.ok(self.bericht(kennung))
        self.ok(self.architekt_erteilt(freigabe_id))
        self.assertNotIn("zwischenfreigabe", self.erteilung(freigabe_id)["daten"])

    def test_s692_aus_ohne_k6_wie_bisher(self):
        """Beide Schalter aus: Die Freigabe zum Ersetzen wartet auf den Gründer, und der Architekt erteilt auf Gruenders Wort im Chat wie bisher (E16-03)."""
        self.assertIsNone(self.zwischen())
        kennung = self.beantragt(**ERSETZEN)["id"]
        freigabe_id = self.ok(self.zustimmen(kennung))["freigabe"]
        self.assertEqual(self.wartet(freigabe_id), ["gruender"])
        self.ok(self.architekt_erteilt(freigabe_id))
        self.assertEqual(self.version(self.alt), 2)
        self.assertNotIn("zwischenfreigabe", self.erteilung(freigabe_id)["daten"])

    def test_s692_kein_agentenweg_setzt_den_schalter(self):
        """Weder der Weg des Architekten (Chat, Dauerauftrag, Vollmacht) noch die Stab-Sitzung, ein Agent der Firma, das Sparring oder ein Wert in der
        Konfiguration schalten die Zwischenfreigabe ein oder aus."""
        for aufruf in (planpruefung.zwischen_einschalten_mensch, planpruefung.zwischen_ausschalten_mensch):
            for art in ("chat", "dauerauftrag", "vollmacht"):
                with self.subTest(aufruf=aufruf.__name__, art=art), kern.im_kontext(architekt(art)):
                    self.nein(aufruf("gruender", GRUND), "nur_gruender_terminal")
            for agent in ("stabs-agent", "unternehmensarchitekt", "einheit-a-po", k6.PRUEFER):
                with self.subTest(aufruf=aufruf.__name__, agent=agent), self.als(agent):
                    self.nein(aufruf("gruender", GRUND), "nur_gruender_terminal")
            with self.als_sitzung("stabs-agent"), mock.patch.dict(os.environ, {"COASE_SITZUNG": "s-1"}):
                self.nein(aufruf("gruender", GRUND), "nur_gruender_terminal")
            with self.als(None):
                self.nein(aufruf("sparring", GRUND), "nur_gruender_terminal")
        kern.konfiguration_setzen(zwischenfreigabe="an", k6_zwischen="an", zwischen_schalter="an")
        self.assertIsNone(self.zwischen())
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM kriterien_k6_schalter WHERE id LIKE 'K6Z-%'").fetchone()[0], 0)
        self.assertEqual([e for e in self.kette() if e["art"] == "planpruefer.k6_zwischen_einschalten" and e["ergebnis"] == "DECIDED"], [])

    def test_s692_gruender_schaltet_ein_und_aus(self):
        """Nur der Gründer im eigenen Terminal schaltet, mit Grund; der Grund steht nicht in der Kette. Die beiden Schalter sind getrennt: Der Schalter der
        Zwischenfreigabe schaltet k6 nicht ein, und k6 liest seine Zeilen nicht. Ein Stand, der nicht genau `an` ist, gilt als aus."""
        kennung = self.zwischen_ein()
        self.assertEqual(self.zwischen(), kennung)
        self.assertTrue(kennung.startswith("K6Z-"))
        self.assertIsNone(self.schalter(), "k6 bleibt aus")
        eintrag = self.letzter("planpruefer.k6_zwischen_einschalten")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["id"], eintrag["daten"]["stand"]), ("mensch:gruender", kennung, "an"))
        self.assertNotIn(GRUND, json.dumps(eintrag["daten"], ensure_ascii=False))
        k6_kennung = self.einschalten()
        self.assertEqual((self.schalter(), self.zwischen()), (k6_kennung, kennung))
        self.zwischen_aus()
        self.assertIsNone(self.zwischen())
        self.assertEqual(self.schalter(), k6_kennung, "k6 bleibt an")
        self.assertEqual(self.letzter("planpruefer.k6_zwischen_ausschalten")["agent"], "mensch:gruender")
        for grund in ("", "  ", None):
            with self.subTest(grund=grund), self.als(None):
                self.nein(planpruefung.zwischen_einschalten_mensch("gruender", grund), "pflichtfeld_leer:grund")
        self.zwischen_ein()
        for stand in ("AN", "an ", "ein", ""):
            with self.subTest(stand=stand):
                self.sql("INSERT INTO kriterien_k6_schalter (id, stand, grund, mensch, ts) VALUES (?, ?, 'g', 'gruender', ?)", f"K6Z-9{len(stand)}{stand.strip()}",
                         stand, kern.jetzt_iso())
                self.assertIsNone(self.zwischen())
                self.assertEqual(self.schalter(), k6_kennung)

    def test_s692_ohne_k6_wirkt_der_weg_nicht(self):
        """A5: Schalter an, der Schalter aus S-691 aus. Die Freigabe bleibt beim Gründer, und der Weg des Architekten ohne Prüfbericht endet trotzdem
        (Entscheidung E2: `pruefung_fehlt`). Das Terminal des Gründers bleibt Notweg und ist in der Kette kenntlich."""
        self.zwischen_ein()
        self.assertIsNone(self.schalter())
        kennung = self.beantragt(**ERSETZEN)["id"]
        freigabe_id = self.ok(self.zustimmen(kennung))["freigabe"]
        self.assertEqual(self.wartet(freigabe_id), ["gruender"])
        antwort = self.nicht_erteilt(freigabe_id, "pruefung_fehlt")
        self.assertEqual((antwort["daten"]["grundlage"], antwort["daten"]["k6"]), ("k6_zwischen", "aus"))
        self.ok(self.gruender_erteilt(freigabe_id))
        self.assertEqual(self.version(self.alt), 2)
        erteilung = self.erteilung(freigabe_id)
        self.assertEqual((erteilung["agent"], erteilung["daten"]["zwischenfreigabe"]), ("mensch:gruender", "gruender"))

    def test_s692_ohne_planpruefer_wirkt_der_weg_nicht(self):
        """Beide Schalter an, aber der Planprüfer gilt nicht: Die Freigabe wartet auf den Gründer, der Architekt erteilt nicht (`pruefung_fehlt`)."""
        _, freigabe_id = self.bereit()
        self.assertEqual(self.wartet(freigabe_id), ["architekt"])
        with mock.patch.object(planpruefung, "eingeschaltet", lambda db: False):
            self.assertEqual(self.wartet(freigabe_id), ["gruender"])
            self.nicht_erteilt(freigabe_id, "pruefung_fehlt")


class S692Weg(Aufbau):
    def test_s692_zwischenfreigabe_geht_an_den_architekten(self):
        """k1: Eine Zwischenfreigabe der Art kriterium in einem freigegebenen Ziel wartet auf den Architekten: 0 Anfragen beim Gründer. Nach dem Ausschalten
        wartet dieselbe offene Freigabe wieder auf den Gründer (die restriktive Seite gewinnt, ohne Migration)."""
        _, freigabe_id = self.bereit()
        self.assertEqual(self.wartet(freigabe_id), ["architekt"])
        self.assertEqual(self.beim_gruender(), [])
        with kern.lesen() as db:
            self.assertIn(freigabe_id, [e["kennung"] for e in menschwarten.liste(db, an="unternehmensarchitekt")])
            self.assertNotIn(freigabe_id, [e["kennung"] for e in menschwarten.liste(db, an="gruender")])
        self.zwischen_aus()
        self.assertEqual(self.wartet(freigabe_id), ["gruender"])
        self.assertEqual([e["kennung"] for e in self.beim_gruender()], [freigabe_id])

    def test_s692_feature_kriterium_bleibt_beim_gruender(self):
        """Entscheidung E1: nur Story. Die Freigabe zu einem Feature-Kriterium wartet auch mit beiden Schaltern auf den Gründer."""
        self.zwischen_ein()
        self.einschalten()
        with self.als("einheit-a-po"):
            oben = self.ok(backlog.kriterium_aendern_beantragen(self.feature, self.f1, k6.SCHAERFEN, "urteil", "schärfer"))
        self.assertEqual(self.wartet(oben["freigabe"]), ["gruender"])

    def test_s692_architekt_erteilt_mit_zustimmung_und_bestandener_pruefung(self):
        """k1: Der Architekt erteilt mit Zustimmung des E-PO und `planung.pruefung` bestanden zum Plan-Hash nach der Änderung. Genau vier Ketteneinträge
        (Prüfung, Zustimmung des E-PO, Erteilung des Architekten, Fortschreibung), jeder mit Plan-Hash vorher und nachher; die Fortschreibung schreibt die
        Plattform (S-691). Zu keinem Zeitpunkt wartet eine Anfrage beim Gründer."""
        kennung, freigabe_id = self.bereit()
        stand = self.stand(kennung)
        self.assertEqual(self.beim_gruender(), [])
        bericht = self.ok(self.bericht(kennung))
        self.assertEqual(self.beim_gruender(), [])
        self.ok(self.architekt_erteilt(freigabe_id))
        self.assertEqual(self.beim_gruender(), [])
        self.assertEqual(self.freigabe_status(freigabe_id), "erteilt")
        self.assertEqual(self.version(self.alt), 2)
        self.assertEqual(self.plan_hash(), stand["nachher"])
        kette = self.k6_kette(kennung, freigabe_id)
        self.assertEqual(sorted(e["art"] for e in kette), sorted(k6.K6_ARTEN))
        for e in kette:
            with self.subTest(art=e["art"]):
                self.assertEqual((e["daten"]["plan_hash_vorher"], e["daten"]["plan_hash_nachher"]), (stand["vorher"], stand["nachher"]))
        je_art = {e["art"]: e for e in kette}
        self.assertEqual(je_art["backlog.kriterium_zustimmen"]["agent"], "einheit-a-po")
        self.assertEqual(je_art["planung.pruefung"]["daten"]["id"], bericht["id"])
        erteilung = je_art["freigabe.erteilen"]
        self.assertEqual((erteilung["agent"], erteilung["daten"]["grundlage"], erteilung["daten"]["pruefung"], erteilung["daten"]["zwischenfreigabe"]),
                         ("unternehmensarchitekt", "k6", bericht["id"], "architekt"))
        self.assertEqual(je_art["planung.freigabe_fortgeschrieben"]["art_akteur"], "plattform")
        zeilen = self.fortschreibungen()
        self.assertEqual([(z["antrag"], z["freigabe"], z["pruefung"], z["plan_hash_neu"]) for z in zeilen],
                         [(kennung, freigabe_id, bericht["id"], stand["nachher"])])

    def test_s692_gruender_terminal_bleibt_notweg(self):
        """Entscheidung E2: Das Terminal des Gründers erteilt ohne Prüfbericht; die Kette macht es als Erteilung des Gründers kenntlich. Ohne Prüfbericht keine
        Fortschreibung."""
        _, freigabe_id = self.bereit()
        self.ok(self.gruender_erteilt(freigabe_id))
        self.assertEqual(self.version(self.alt), 2)
        erteilung = self.erteilung(freigabe_id)
        self.assertEqual((erteilung["agent"], erteilung["daten"]["zwischenfreigabe"]), ("mensch:gruender", "gruender"))
        self.assertNotIn("grundlage", erteilung["daten"])
        self.assertEqual(self.fortschreibungen(), [])

    def test_s692_negativ_stab_sitzung_ohne_pruefbericht(self):
        """Entscheidung E2: Notweg ist nur das Terminal; aus der Stab-Sitzung verweigert die Plattform (`nur_gruender_terminal`)."""
        _, freigabe_id = self.bereit()
        with mock.patch.object(kern, "entscheidungsweg", return_value="stab_sitzung"):
            antwort = self.nein(self.gruender_erteilt(freigabe_id), "nur_gruender_terminal")
        self.assertEqual((antwort["daten"]["grundlage"], antwort["daten"]["weg"]), ("k6_zwischen", "stab_sitzung"))
        self.assertEqual(self.version(self.alt), 1)
        self.assertEqual(self.freigabe_status(freigabe_id), "offen")


class S692Negativ(Aufbau):
    """Die Negativfälle aus k1 (zielentwurf:490-500), je ein Test; die Weigerung kommt jeweils von der Plattform, die Freigabe bleibt offen."""

    def test_s692_negativ_ohne_zustimmung_des_e_po(self):
        kennung, freigabe_id = self.bereit()
        self.ok(self.bericht(kennung))
        self.sql("UPDATE kriterium_antraege SET e_po = '' WHERE id = ?", kennung)
        self.nicht_erteilt(freigabe_id, "zustimmung_e_po_fehlt")

    def test_s692_negativ_ohne_pruefbericht(self):
        _, freigabe_id = self.bereit()
        self.nicht_erteilt(freigabe_id, "pruefung_fehlt")
        self.assertEqual(self.wartet(freigabe_id), ["architekt"])

    def test_s692_negativ_pruefbericht_zu_anderem_plan_hash(self):
        kennung, freigabe_id = self.bereit()
        self.ok(self.bericht(kennung))
        self.sql("UPDATE eintraege SET braucht = 'anders' WHERE id = ?", self.story)
        self.nicht_erteilt(freigabe_id, "pruefung_anderer_plan")

    def test_s692_negativ_erteilung_ohne_bestandene_pruefung(self):
        """k1, Negativtest: Liegt zum Plan-Hash nach der Änderung ein nicht bestandener Bericht vor, verweigert die Erteilung (`pruefung_nicht_bestanden`).
        Den zweiten Bericht gibt eine zweite gültige Identität ab: Je Plan-Hash, Eingabepaket und Prüfer gibt es nur einen (wie
        `test_planpruefung.Pruefvermerk.test_von_zwei_gueltigen_berichten_gilt_der_nicht_bestandene`)."""
        kennung, freigabe_id = self.bereit()
        bericht = self.ok(self.bericht(kennung))
        self.sql("INSERT INTO planpruefer_identitaeten (agent, erteilt) VALUES ('a1-autor-2', ?)", kern.jetzt_iso())
        self.sql("INSERT INTO planpruefungen (id, planung, plan_hash, eingabe_sha256, bericht, bericht_sha256, urteil, wer, ts) SELECT 'PP-900', planung, "
                 "plan_hash, eingabe_sha256, bericht, bericht_sha256, 'nicht_bestanden', 'a1-autor-2', ts FROM planpruefungen WHERE id = ?", bericht["id"])
        self.sql("INSERT INTO planpruefung_antraege (pruefung, antrag) VALUES ('PP-900', ?)", kennung)
        self.nicht_erteilt(freigabe_id, "pruefung_nicht_bestanden")

    def test_s692_negativ_kriterium_eines_nicht_freigegebenen_ziels(self):
        """Ein Ziel, das nicht freigegeben ist, bleibt beim Gründer; der Architekt erteilt nicht (`ziel_nicht_freigegeben`)."""
        kennung, freigabe_id = self.bereit()
        self.ok(self.bericht(kennung))
        self.sql("UPDATE eintraege SET status = 'entwurf' WHERE id = ?", self.ziel)
        self.assertEqual(self.wartet(freigabe_id), ["gruender"])
        self.nicht_erteilt(freigabe_id, "ziel_nicht_freigegeben")


class S692Befund(Aufbau):
    """Nachbesserung, Befund 2: Drei Negativtests aus `S692Negativ` prüften nur Weigerungen aus S-691 (`k6_erteilung_pruefen`) und blieben grün, wenn
    `zwischen_bereich` immer False lieferte. Hier je Fall dieselbe Weigerung im Weg von S-692: Die Freigabe liegt vor und nach der Weigerung beim Architekten,
    beim Gründer wartet keine Anfrage. Dass diese Prüfung an der Logik von S-692 hängt, zeigt `trennscharf`: Mit `zwischen_bereich` -> False läge dieselbe
    Freigabe beim Gründer."""

    def im_weg(self, freigabe_id):
        self.assertEqual(self.wartet(freigabe_id), ["architekt"])
        self.assertEqual(self.beim_gruender(), [])

    def trennscharf(self, freigabe_id):
        """Die Mutation aus dem Befund (`zwischen_bereich` -> False) macht `im_weg` rot."""
        with mock.patch.object(planpruefung, "zwischen_bereich", lambda db, antrag: False):
            self.assertEqual(self.wartet(freigabe_id), ["gruender"])
            self.assertEqual([e["kennung"] for e in self.beim_gruender()], [freigabe_id])

    def weigerung_im_weg(self, freigabe_id, code):
        self.im_weg(freigabe_id)
        self.nicht_erteilt(freigabe_id, code)
        self.im_weg(freigabe_id)
        self.trennscharf(freigabe_id)

    def test_s692_befund_negativ_ohne_zustimmung_des_e_po_im_weg(self):
        kennung, freigabe_id = self.bereit()
        self.ok(self.bericht(kennung))
        self.sql("UPDATE kriterium_antraege SET e_po = '' WHERE id = ?", kennung)
        self.weigerung_im_weg(freigabe_id, "zustimmung_e_po_fehlt")

    def test_s692_befund_negativ_pruefbericht_zu_anderem_plan_hash_im_weg(self):
        kennung, freigabe_id = self.bereit()
        self.ok(self.bericht(kennung))
        self.sql("UPDATE eintraege SET braucht = 'anders' WHERE id = ?", self.story)
        self.weigerung_im_weg(freigabe_id, "pruefung_anderer_plan")

    def test_s692_befund_negativ_erteilung_ohne_bestandene_pruefung_im_weg(self):
        kennung, freigabe_id = self.bereit()
        bericht = self.ok(self.bericht(kennung))
        self.sql("INSERT INTO planpruefer_identitaeten (agent, erteilt) VALUES ('a1-autor-2', ?)", kern.jetzt_iso())
        self.sql("INSERT INTO planpruefungen (id, planung, plan_hash, eingabe_sha256, bericht, bericht_sha256, urteil, wer, ts) SELECT 'PP-900', planung, "
                 "plan_hash, eingabe_sha256, bericht, bericht_sha256, 'nicht_bestanden', 'a1-autor-2', ts FROM planpruefungen WHERE id = ?", bericht["id"])
        self.sql("INSERT INTO planpruefung_antraege (pruefung, antrag) VALUES ('PP-900', ?)", kennung)
        self.weigerung_im_weg(freigabe_id, "pruefung_nicht_bestanden")


class S692BefundTerminal(Aufbau):
    """Nachbesserung 2, Befund 1 und 3: Der Schalter der Zwischenfreigabe hatte keinen Terminal-Weg des Gründers (kein Verb unter `./firma planpruefer`, keine
    Zeile in `handlung_weg.CLI_NUR_GRUENDER`). Am Stand davor endet jeder Aufruf mit `invalid choice` (argparse, Exit 2), die Tests hier sind rot."""

    @contextlib.contextmanager
    def sitzung(self):
        """Die Session des Architekten: Claude Code außerhalb der Firma (wie `test_s691_kriterien_k6.S691Befunde.sitzung`)."""
        werte = {k: v for k, v in os.environ.items() if k not in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ", "COASE_SITZUNG")}
        with mock.patch.dict(os.environ, {**werte, "CLAUDECODE": "1"}, clear=True), kern.im_kontext(None):
            yield

    def architekt_befehl(self, aktion):
        with self.sitzung():
            return k6.befehl("planpruefer", aktion, "--grund", GRUND, "--als", "architekt", "--chat-klausel", "Schalte die Zwischenfreigabe ein.",
                             "--chat-zeit", kern.jetzt_iso(), "--chat-sitzung", "s-1")

    def test_s692_befund_1_verben_stehen_bei_cli_nur_gruender(self):
        """Befund 3: Beide Verben stehen in `handlung_weg.CLI_NUR_GRUENDER`, und der Parser kennt sie."""
        self.assertIn("planpruefer.k6-zwischen-einschalten", handlung_weg.CLI_NUR_GRUENDER)
        self.assertIn("planpruefer.k6-zwischen-ausschalten", handlung_weg.CLI_NUR_GRUENDER)
        with self.als(None):
            for aktion in ("k6-zwischen-einschalten", "k6-zwischen-ausschalten"):
                with self.subTest(aktion=aktion):
                    text = k6.befehl("planpruefer", aktion, "--mensch", "gruender")
                    self.assertTrue(text.startswith("REFUSED pflichtfeld_leer:grund"), text)
        self.assertIsNone(self.zwischen())

    def test_s692_befund_1_agentenweg_ueber_cli_verweigert_aus_bleibt_aus(self):
        """Befund 1 und 3, „aus bleibt aus“ über die CLI: Der Weg des Architekten über denselben Befehl verweigert `nur_gruender_terminal`, ein- wie
        ausschalten. Der Schalter bleibt aus, die Kette trägt kein DECIDED, und die Freigabe der Art kriterium wartet weiter auf den Gründer."""
        kennung, freigabe_id = self.bereit_zur_erteilung()
        for aktion in ("k6-zwischen-einschalten", "k6-zwischen-ausschalten"):
            with self.subTest(aktion=aktion):
                text = self.architekt_befehl(aktion)
                self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
                self.assertIsNone(self.zwischen())
        self.assertEqual([e for e in self.kette() if e["art"].startswith("planpruefer.k6_zwischen_") and e["ergebnis"] == "DECIDED"], [])
        self.assertEqual(self.wartet(freigabe_id), ["gruender"])
        self.nicht_erteilt(freigabe_id, "pruefung_fehlt")

    def test_s692_befund_1_gruender_schaltet_im_terminal(self):
        """Befund 1: Der Gründer schaltet im eigenen Terminal mit `./firma planpruefer k6-zwischen-einschalten|k6-zwischen-ausschalten --grund …`; das
        Einschalten ist seine Mandatsfreigabe R-35. Danach wartet die Zwischenfreigabe auf den Architekten (0 Anfragen beim Gründer), nach dem Ausschalten
        wieder auf den Gründer. k6 bleibt dabei unberührt."""
        _, freigabe_id = self.bereit_zur_erteilung()
        k6_kennung = self.schalter()
        self.assertEqual(self.wartet(freigabe_id), ["gruender"])
        with self.als(None):
            text = k6.befehl("planpruefer", "k6-zwischen-einschalten", "--grund", GRUND, "--mensch", "gruender")
        self.assertTrue(text.startswith("DECIDED"), text)
        kennung = self.zwischen()
        self.assertIsNotNone(kennung)
        self.assertTrue(kennung.startswith("K6Z-"))
        eintrag = self.letzter("planpruefer.k6_zwischen_einschalten")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["id"], eintrag["daten"]["stand"]), ("mensch:gruender", kennung, "an"))
        self.assertEqual(self.schalter(), k6_kennung, "k6 bleibt, wie er war")
        self.assertEqual(self.wartet(freigabe_id), ["architekt"])
        self.assertEqual(self.beim_gruender(), [])
        with self.als(None):
            text = k6.befehl("planpruefer", "k6-zwischen-ausschalten", "--grund", "Befund", "--mensch", "gruender")
        self.assertTrue(text.startswith("DECIDED"), text)
        self.assertIsNone(self.zwischen())
        self.assertEqual(self.letzter("planpruefer.k6_zwischen_ausschalten")["agent"], "mensch:gruender")
        self.assertEqual(self.schalter(), k6_kennung)
        self.assertEqual(self.wartet(freigabe_id), ["gruender"])


if __name__ == "__main__":
    unittest.main()
