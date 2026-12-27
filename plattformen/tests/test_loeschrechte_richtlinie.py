"""S-1368 (k1): Genau ein Profil trägt `Bash(rm:*)`, und die Sicherheitsrichtlinie Nr. 2 nennt dieses Profil (ADR 159)."""
import re
import unittest
from pathlib import Path

import hilfe  # noqa: F401  (setzt plattformen/ vor die Standardbibliothek, die ein eigenes Modul `profile` hat)
import profile

WURZEL = Path(__file__).resolve().parents[2]
RECHT = "Bash(rm:*)"


def richtlinie():
    return (WURZEL / "policies" / "security-policy.md").read_text(encoding="utf-8")


def nummer_2(text):
    zeilen = re.findall(r"^2\. .*$", text, re.MULTILINE)
    return zeilen[0] if len(zeilen) == 1 else ""


def befunde(profile_je_name, text):
    traeger = sorted(name for name, p in profile_je_name.items() if RECHT in p.get("bash", []))
    if len(traeger) != 1:
        return [f"profile_mit_rm: {traeger}"]
    if f"`{traeger[0]}`" not in nummer_2(text):
        return [f"richtlinie_nennt_profil_nicht: {traeger[0]}"]
    return []


class LoeschrechtInDerRichtlinie(unittest.TestCase):
    def test_genau_ein_profil_und_die_richtlinie_nennt_es(self):
        self.assertEqual(befunde(profile.PROFILE, richtlinie()), [])

    def test_negativ_zweites_profil_mit_rm(self):
        zwei = dict(profile.PROFILE)
        zwei["umsetzung_text"] = dict(zwei["umsetzung_text"], bash=[RECHT])
        self.assertEqual(befunde(zwei, richtlinie()), ["profile_mit_rm: ['umsetzung_code', 'umsetzung_text']"])

    def test_negativ_richtlinie_ohne_profilnamen_in_nr_2(self):
        ohne = richtlinie().replace("(Profil `umsetzung_code`) ", "")
        self.assertNotEqual(ohne, richtlinie())
        self.assertEqual(befunde(profile.PROFILE, ohne), ["richtlinie_nennt_profil_nicht: umsetzung_code"])

    def test_negativ_profilname_nur_ausserhalb_von_nr_2(self):
        verschoben = richtlinie().replace("(Profil `umsetzung_code`) ", "") + "\nProfil `umsetzung_code`\n"
        self.assertEqual(befunde(profile.PROFILE, verschoben), ["richtlinie_nennt_profil_nicht: umsetzung_code"])


if __name__ == "__main__":
    unittest.main()
