"""S-858 (wie U3a für plattformen/linux_tests/): Die Prüfung pytest aus der Wurzel sammelt keine Python-Datei unter plattformen/linux_systemd_tests/, gleich nach
welchem Muster von `python_files` (`test_*.py` und `*_test.py`). Die Testdatei darin läuft nur in der Prüfung org-linux-systemd (plattformen/linux_systemd/
linux_systemd_lauf.py) als Außenschritt probe am echten System, der diese Datei nie lädt. Ausdrücklich als Argument genannte Dateien sammelt pytest trotzdem.
Checked by: plattformen/tests/test_linux_systemd.py."""
collect_ignore_glob = ["*.py"]
