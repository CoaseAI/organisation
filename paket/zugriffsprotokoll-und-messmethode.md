# Zugriffsprotokoll und Messmethode (Isolation der Probefirma)

Gilt für Bootstrap (`paket/firma_gruenden.py`) und Probefirma. Soll: **0 Zugriffe** auf den Pfad der laufenden Firma, **0 Dienste und Jobs**, **0 globale Konfiguration** der laufenden Firma.

## Was protokolliert wird

`firma_gruenden.py` führt ein Zugriffsprotokoll: ein Eintrag je Pfad, den es liest, schreibt oder ausführt (`--protokoll DATEI`, JSON-Zeilen mit `art` und `pfad`). Der Pfad der laufenden Firma wird nie erraten, der Prüfer übergibt ihn mit `--gesperrt` (mehrfach möglich, Pflicht). Ohne ihn verweigert der Bootstrap (`gesperrt_fehlt`).

## Drei Zahlen, jede Soll 0

| Zahl | Messung |
|---|---|
| `zugriffe` | Einträge des Protokolls unter einem gesperrten Pfad, plus Dateien im Ziel (ohne `.git`, `.venv`), die einen gesperrten Pfad als Text nennen, und zwar in beiden Schreibweisen: absolut und in Tilde-Form (`~/…` statt des Home-Ordners). |
| `dienste` | Menge der Einträge in `~/Library/LaunchAgents`, der Einträge unter `~/.config/systemd/user` (seit U9b (Umzug WSL): Dateien und symbolische Verweise, auch in Unterordnern wie `default.target.wants`, als `systemd:<Pfad>`) und der Zeilen von `crontab -l` nach dem Lauf minus Menge davor. Von Hand zählt der Prüfer vorher und nachher weiter den Windows-Taskplaner und Units an anderen Orten (`$XDG_CONFIG_HOME`, `~/.local/share/systemd/user`, `/etc/systemd/user`, flüchtige Units über `systemd-run --user`); er nennt sie im Ergebnis. |
| `globale_konfig` | Einträge des Protokolls unter `<gesperrt>/laufzeit` oder `<gesperrt>/.claude`. Der Name steht für die Konfiguration der laufenden Firma, nicht für globale Git- oder pip-Dateien des Kontos; diese misst die Zahl nicht (siehe Grenzen der Methode, N3). |

Ausgabe: je eine Zeile `zugriffe: N`, `dienste: N`, `globale_konfig: N`. Exit 0 nur, wenn der Bootstrap grün ist und alle drei 0 sind.

## Grenzen der Methode

- Das Protokoll erfasst die Zugriffe des Bootstraps selbst. Der Kindprozess `spawn.py` und seine Python-Kinder laufen mit einem Audit-Hook (`sys.addaudithook` über `sitecustomize` auf `PYTHONPATH`); er zählt open, listdir, scandir, chdir, Umbenennen/Löschen und Prozessstarts mit einem Pfad unter einem gesperrten Pfad und geht als `kind_zugriffe` in `zugriffe` ein. Gegenproben im Test: ein Kind, das den gesperrten Pfad öffnet oder listet (auch über einen Enkelprozess), ergibt ≥ 1; ein Kind ohne Zugriff 0. Nicht erfasst: Zugriffe von Nicht-Python-Prozessen (git), von denen nur der Start mit gesperrtem Pfad zählt; dazu die Spurensuche im Ziel. Kindprozesse laufen mit einer Umgebung ohne `COASE_*` und `CLAUDE_CODE_*`. Wer mehr will, legt `fs_usage` oder `strace` darunter und zählt dessen Treffer auf den Pfad zusätzlich (Außenmessung des Prüfers).
- Die Probefirma selbst (Agentenläufe) schreibt in ihrem Ziel; der Prüfer wiederholt `dienste` nach dem Ende der Probe.
- Der Bootstrap richtet nie einen Takt ein; die Vorlage `bootstrap/vorlagen/de.coaseai.firma.takt.plist` und die Units unter `bootstrap/vorlagen/linux/` werden nicht installiert (`dienste` belegt das).
- Das Paket enthält Standardwerte für den Firmenordner in `bootstrap/spawn.py`; `firma_gruenden.py` übergibt das Ziel immer ausdrücklich und liest sie nie.
