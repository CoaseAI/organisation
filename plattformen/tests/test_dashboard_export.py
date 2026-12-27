"""Story S-87 (k14): Dashboard als JSON exportieren, geprüft gegen das Schema im Repo, mit Negativfall."""
import json
from unittest import mock

from test_cli import CliTest

import dashboard
import kern


class DashboardExport(CliTest):
    def schema(self):
        return json.loads(dashboard.SCHEMA_PFAD.read_text(encoding="utf-8"))

    def test_export_gueltig_gegen_schema(self):
        daten = json.loads(dashboard.export_json())
        self.assertEqual(dashboard.schema_fehler(daten, self.schema()), [])
        self.assertIn(daten["ampel"].split(":")[0], ("GRÜN", "GELB", "ROT"))
        self.assertIsInstance(daten["backlog"], list)

    def test_cli_json(self):
        code, text = self.rufe("dashboard", "--json")
        self.assertEqual(code, 0, text)
        daten = json.loads(text)
        self.assertEqual(dashboard.schema_fehler(daten, self.schema()), [])
        self.assertEqual(daten["version"], str(kern.modell().get("organisation", {}).get("version", "")))

    def test_negativfall_fehlendes_feld_und_falscher_typ(self):
        daten = json.loads(dashboard.export_json())
        del daten["kette"]
        daten["stop"] = "ja"
        daten["summen"]["laeufe"] = "viele"
        fehler = dashboard.schema_fehler(daten, self.schema())
        self.assertIn("$.kette: fehlt", fehler)
        self.assertIn("$.stop: erwartet boolean", fehler)
        self.assertIn("$.summen.laeufe: erwartet integer", fehler)

    def test_negativfall_export_verweigert_bei_kaputten_daten(self):
        kaputt = dict(dashboard.stand())
        kaputt["einwaende_offen"] = "x"
        with self.assertRaises(kern.Verweigert) as ctx:
            dashboard.export_json(kaputt)
        self.assertEqual(ctx.exception.grund, "export_schema_verletzt")
        with mock.patch.object(dashboard, "stand", return_value=kaputt):
            code, text = self.rufe("dashboard", "--json")
        self.assertEqual(code, 1)
        self.assertIn("REFUSED export_schema_verletzt", text)
