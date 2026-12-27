"""U3a (Festlegung (b) des Architekten): Die Prüfung pytest aus der Wurzel sammelt keine Python-Datei unter plattformen/linux_tests/, gleich nach welchem Muster
von `python_files` (`test_*.py` und `*_test.py`). Die Linux-Testdateien laufen nur im Linux-Rest-Lauf (plattformen/linux_rest/linux_rest_lauf.py, org-linux),
der diese Datei nie lädt. Ausdrücklich als Argument genannte Dateien sammelt pytest trotzdem (Grenze in der Story U3a).
Checked by: plattformen/tests/test_mac_liste.py."""
collect_ignore_glob = ["*.py"]
