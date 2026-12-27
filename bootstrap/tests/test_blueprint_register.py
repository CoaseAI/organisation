"""Blueprint v0.1 (S-74, S-114): Das Register templates/blueprint-v0.1 enthält 4 von 4 Arten und stimmt mit dem Gerüst überein
(0 fehlend, 0 unbekannt, 0 ohne Zweck, 0 ohne Quelle, 0 ohne Version). Der Zweck steht wörtlich in der Quelle. Nur lesend, kein Netz."""
import unittest

import yaml

from bootstrap_hilfe import REPO

BP = REPO / "templates" / "blueprint-v0.1"
ARTEN = {"rollen": "rollen.yaml", "plattformen": "plattformen.yaml", "regeln": "regeln.yaml", "prozesse": "prozesse.yaml"}
FELDER = ("zweck", "quelle", "version")


def _yaml(pfad):
    return yaml.safe_load(pfad.read_text(encoding="utf-8"))


def _laden(name):
    return _yaml(BP / name)


def _dateinamen(ordner, endung):
    return {p.stem for p in (REPO / ordner).glob(f"*{endung}")}


def _modellversion():
    return str(_yaml(REPO / "model" / "organisation.yaml")["version"])


def _ids(eintraege):
    return [e["id"] for e in eintraege]


def _leere_felder(eintraege, name):
    """Liste der Einträge, denen zweck, quelle oder version fehlt oder leer ist."""
    return sorted(f"{name}:{e.get('id')}:{f}" for e in eintraege for f in FELDER if not str(e.get(f) or "").strip())


def _erste_zeile_nach_h1(pfad):
    return pfad.read_text(encoding="utf-8").splitlines()[0].removeprefix("# ").strip()


class BlueprintRegisterTest(unittest.TestCase):
    def test_vier_von_vier_arten(self):
        for art, datei in ARTEN.items():
            self.assertTrue((BP / datei).is_file(), datei)
            self.assertEqual(_laden(datei)["art"], art)

    def _abgleich(self, register, gerueset, name):
        self.assertEqual(len(register), len(set(register)), f"{name}: Doppel im Register")
        self.assertEqual(sorted(set(gerueset) - set(register)), [], f"{name}: fehlt im Register")
        self.assertEqual(sorted(set(register) - set(gerueset)), [], f"{name}: unbekannt im Gerüst")

    def _belegt(self, eintraege, name, zweck_der_quelle):
        """0 ohne Zweck, 0 ohne Quelle, 0 ohne Version; Quelle existiert, Version = Modellversion, Zweck wörtlich aus der Quelle."""
        self.assertEqual(_leere_felder(eintraege, name), [], f"{name}: Feld fehlt oder leer")
        for e in eintraege:
            self.assertTrue((REPO / e["quelle"]).is_file(), f"{name}:{e['id']}: Quelle fehlt: {e['quelle']}")
            self.assertEqual(str(e["version"]), _modellversion(), f"{name}:{e['id']}: Version")
            self.assertEqual(e["zweck"], zweck_der_quelle(e), f"{name}:{e['id']}: Zweck weicht von der Quelle ab")

    def test_rollen(self):
        r = _laden("rollen.yaml")
        self._abgleich(_ids(r["blueprints"]), _dateinamen("model/blueprints", ".yaml"), "blueprints")
        self._abgleich(_ids(r["agenten"]), _dateinamen("model/agents", ".yaml"), "agenten")
        zweck_bp = {e["id"]: _yaml(REPO / "model" / "blueprints" / f"{e['id']}.yaml")["zweck"] for e in r["blueprints"]}
        self._belegt(r["blueprints"], "blueprints", lambda e: zweck_bp[e["id"]])

        def zweck_agent(e):
            bp = _yaml(REPO / e["quelle"])["blueprint"].split("@")[0]
            return zweck_bp[bp]

        self._belegt(r["agenten"], "agenten", zweck_agent)

    def test_plattformen(self):
        modell = _yaml(REPO / "model" / "platforms.yaml")
        reg = _laden("plattformen.yaml")["plattformen"]
        self._abgleich(_ids(reg), [p["id"] for p in modell["platforms"]], "plattformen")
        phase0 = {p["id"]: p["phase0"] for p in modell["platforms"]}
        self._belegt(reg, "plattformen", lambda e: phase0[e["id"]])

    def test_regeln(self):
        x = _yaml(REPO / "model" / "policies" / "unumstoesslich.yaml")["regeln"]
        uv = _yaml(REPO / "model" / "policies" / "unvereinbarkeiten.yaml")["policies"]
        self.assertEqual(len([r for r in uv if r["id"].startswith("UV")]), 9, "UV1–UV9")
        reg = _laden("regeln.yaml")["unumstoesslich"]
        self._abgleich(_ids(reg), [r["id"] for r in x] + [r["id"] for r in uv], "regeln")
        text = {r["id"]: r["regel"] for r in x + uv}
        self._belegt(reg, "regeln", lambda e: text[e["id"]])

    def test_prozesse(self):
        gerueset = _dateinamen("playbooks", ".md") - {"README"}
        reg = _laden("prozesse.yaml")["playbooks"]
        self._abgleich(_ids(reg), gerueset, "prozesse")
        self._belegt(reg, "prozesse", lambda e: _erste_zeile_nach_h1(REPO / e["quelle"]))

    def test_negativ_fehlender_eintrag_wird_erkannt(self):
        with self.assertRaises(AssertionError):
            self._abgleich(["a"], ["a", "b"], "probe")

    def test_negativ_leeres_feld_wird_erkannt(self):
        self.assertEqual(_leere_felder([{"id": "a", "zweck": " ", "quelle": "x"}], "probe"),
                         ["probe:a:version", "probe:a:zweck"])

    def test_s671_befund_1_playbook_des_architekten_im_register(self):
        """S-671, Befund 1: playbooks/architekt.md (S-671) steht im Register der Prozesse, genau einmal, mit Quelle, Überschrift als Zweck und Modellversion.
        Am Stand vor der Nachbesserung fehlt die Zeile, darum war test_prozesse rot („prozesse: fehlt im Register“, ['architekt'])."""
        pfad = "playbooks/architekt.md"
        self.assertTrue((REPO / pfad).is_file(), pfad)
        treffer = [e for e in _laden("prozesse.yaml")["playbooks"] if e["id"] == "architekt"]
        self.assertEqual(len(treffer), 1, "architekt genau einmal im Register")
        [eintrag] = treffer
        self.assertEqual(eintrag["quelle"], pfad)
        self.assertEqual(eintrag["zweck"], _erste_zeile_nach_h1(REPO / pfad))
        self.assertEqual(eintrag["zweck"], "Playbook des Architekten")
        self.assertEqual(str(eintrag["version"]), _modellversion())


if __name__ == "__main__":
    unittest.main()
