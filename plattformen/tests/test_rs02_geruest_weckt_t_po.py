"""RS-02a (k3, Bau-Welle 2 aus dem Refinement T-101): Nach `./firma produkt abgleichen <produkt>` (`integration.geruest_holen_mensch`) bekommt jeder T-PO aus
`integration._empfaenger`, dessen Team eine Story im Status gezogen oder in Arbeit mit Arbeitsbaum `werkstatt/<story>/<produkt>` hat, den Hinweis mit dem
weckenden Code `bus.meldung_code(an)` (= `auftrag_an`), Vorgang das Produkt, Text unverändert. E-PO, Stab und T-POs ohne solche Story bekommen weiter
`info.system.notice`. Der Nachweis `integration.geruest_geholt` nennt beide Listen (`geweckt`, `zur_kenntnis`).

Jeder Test ist am Stand vor RS-02a rot: Dort ging jede Nachricht als `info.system.notice` hinaus, und der Nachweis kannte `geweckt` und `zur_kenntnis` nicht."""
from test_zustimmung import GIT_ICH as ZGIT_ICH, ZustimmungTest

import bus
import integration
import kern

NACHWEIS = "integration.geruest_geholt"
STORY = "S-7"


class Grundlage(ZustimmungTest):
    def geruest_weiter(self, version="0.12.0"):
        """Wie `test_integration.Abgleich.geruest_weiter`: ein neuer Commit im Gerüst mit gehobener Version."""
        org = self.geruest / "model" / "organisation.yaml"
        self.schreiben(self.geruest, {"plattformen/README.md": f"# Plattformen {version}\n",
                                      "model/organisation.yaml": org.read_text(encoding="utf-8").replace('"0.11.0"', f'"{version}"')})
        self.git(self.geruest, "add", "-A")
        self.git(self.geruest, *ZGIT_ICH, "commit", "--quiet", "-m", f"Gerüst {version}")
        return self.git(self.geruest, "rev-parse", "HEAD")

    def holen(self):
        with self.als(None):
            return self.ok(integration.geruest_holen_mensch("gruender", "organisation"))

    def story(self, status, team="O1", kennung=STORY):
        jetzt = kern.jetzt_iso()
        with kern.transaktion() as db:
            db.execute("INSERT INTO eintraege (id, ebene, fuer_wen, was, wozu, konsequenz, qualitaet, einheit, team, status, ersteller, erstellt, geaendert, runde) "
                       "VALUES (?, 'story', 'Gruender', 'Version', 'Organisation', 'keine', 'hoch', 'O', ?, ?, 'o1-po', ?, ?, 1)",
                       (kennung, team, status, jetzt, jetzt))

    def arbeitsbaum(self, kennung=STORY):
        baum = self.home / "werkstatt" / kennung / "organisation"
        self.git(self.repo, "worktree", "add", "--quiet", "-b", f"story/{kennung}", str(baum), "main")
        return baum

    def nachrichten(self):
        with kern.lesen() as db:
            return {z["an"]: dict(z) for z in db.execute("SELECT * FROM nachrichten WHERE vorgang = 'organisation' ORDER BY rowid")}

    def weckende(self, kennungen):
        with kern.lesen() as db:
            return bus.weckende(db, kennungen)


class Wecken(Grundlage):
    def test_rs02a_k3_t_po_mit_gezogener_story_bekommt_weckenden_code(self):
        self.story("gezogen")
        self.arbeitsbaum()
        self.geruest_weiter()
        daten = self.holen()
        n = self.nachrichten()
        self.assertEqual(sorted(n), ["einheit-o-po", "o1-po", "stabs-agent"])
        self.assertEqual((n["o1-po"]["code"], n["o1-po"]["vorgang"], n["o1-po"]["von"]), (bus.AUFTRAG, "organisation", "mensch:gruender"))
        self.assertEqual(bus.meldung_code("o1-po"), bus.AUFTRAG)
        self.assertEqual(self.weckende(daten["nachrichten"]), [n["o1-po"]["id"]], "nur die Nachricht an den T-PO weckt")
        self.assertEqual(n["o1-po"]["inhalt"], n["einheit-o-po"]["inhalt"], "Text unverändert, für alle gleich")
        self.assertIn("`einarbeiten_anfordern` mit produkt organisation und quelle geruest", n["o1-po"]["inhalt"])
        nachweis = self.letzter(NACHWEIS)["daten"]
        self.assertEqual((nachweis["geweckt"], nachweis["zur_kenntnis"]), (["o1-po"], ["einheit-o-po", "stabs-agent"]))
        self.assertEqual(nachweis["nachrichten"], daten["nachrichten"])

    def test_rs02a_k3_t_po_mit_story_in_arbeit_bekommt_weckenden_code(self):
        self.story("in_arbeit")
        self.arbeitsbaum()
        self.geruest_weiter()
        daten = self.holen()
        n = self.nachrichten()
        self.assertEqual(n["o1-po"]["code"], bus.AUFTRAG)
        self.assertEqual(self.weckende(daten["nachrichten"]), [n["o1-po"]["id"]])
        self.assertEqual(self.letzter(NACHWEIS)["daten"]["geweckt"], ["o1-po"])


class ZurKenntnis(Grundlage):
    def pruefen_alle_zur_kenntnis(self):
        daten = self.holen()
        n = self.nachrichten()
        self.assertEqual(sorted(n), ["einheit-o-po", "o1-po", "stabs-agent"])
        self.assertEqual({z["code"] for z in n.values()}, {"info.system.notice"})
        self.assertEqual(self.weckende(daten["nachrichten"]), [], "keine weckt")
        nachweis = self.letzter(NACHWEIS)["daten"]
        self.assertEqual((nachweis["geweckt"], nachweis["zur_kenntnis"]), ([], ["o1-po", "einheit-o-po", "stabs-agent"]))

    def test_rs02a_k3_negativ_ohne_story_nur_info(self):
        self.arbeitsbaum()  # ein Arbeitsbaum ohne Story in der Datenbank
        self.geruest_weiter()
        self.pruefen_alle_zur_kenntnis()

    def test_rs02a_k3_negativ_story_nicht_aktiv_nur_info(self):
        self.story("abgenommen")
        self.arbeitsbaum()
        self.geruest_weiter()
        self.pruefen_alle_zur_kenntnis()

    def test_rs02a_k3_negativ_gezogen_ohne_arbeitsbaum_nur_info(self):
        self.story("gezogen")
        self.arbeitsbaum("S-8")  # der Arbeitsbaum einer anderen Story
        self.geruest_weiter()
        self.pruefen_alle_zur_kenntnis()

    def test_rs02a_k3_negativ_story_eines_fremden_teams_weckt_den_t_po_nicht(self):
        """Die aktive Story gehört Team A1, das organisation nicht nennt: a1-po steht nicht in `_empfaenger`, o1-po hat keine aktive Story."""
        self.story("gezogen", team="A1")
        self.arbeitsbaum()
        self.geruest_weiter()
        self.pruefen_alle_zur_kenntnis()

    def test_rs02a_k3_negativ_e_po_und_stab_nie_geweckt(self):
        self.story("gezogen")
        self.arbeitsbaum()
        self.geruest_weiter()
        self.holen()
        n = self.nachrichten()
        self.assertEqual((n["einheit-o-po"]["code"], n["stabs-agent"]["code"]), ("info.system.notice", "info.system.notice"))
        self.assertTrue(bus.nur_kenntnis(n["einheit-o-po"]["code"]) and bus.nur_kenntnis(n["stabs-agent"]["code"]))
        self.assertNotIn("einheit-o-po", self.letzter(NACHWEIS)["daten"]["geweckt"])
        self.assertNotIn("stabs-agent", self.letzter(NACHWEIS)["daten"]["geweckt"])
