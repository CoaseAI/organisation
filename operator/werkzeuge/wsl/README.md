# Dauerbetrieb unter WSL: die Firma läuft ohne offenes Fenster (U7c)

U7c (Umzug WSL). Befund vom 11.12. auf Main (Windows 11, WSL2, Ubuntu): WSL beendet die Distribution etwa 20 Sekunden, nachdem der letzte Client von `wsl.exe` geschlossen wurde; der Takt (`coaseai-takt.service`, `bootstrap/vorlagen/linux/README.md`) liefe nur, solange ein Fenster offen ist. Entscheidung Gruender (10.12., Frage 7): Der Takt startet bei der Windows-Anmeldung über den Taskplaner, mit einem Wächter-Timer. Was erst auf Main gemessen wird, steht in `plattformen/OFFEN.md`, Abschnitt U7c; Aussagen mit **Annahme** sind dort noch nicht gemessen.

## Dateien

| Datei | Seite | Zweck |
|---|---|---|
| `coaseai-halter.xml` | Windows | Aufgabe `\coaseAI\Halter` im Taskplaner: bei deiner Anmeldung, danach je Minute, ohne Fenster, nur für dich, ohne Administratorrechte |
| `halter.ps1` | Windows | startet höchstens einen Halter `wsl.exe -d <Distro> --exec /bin/sleep infinity`; `-Einrichten` legt die Aufgabe an, `-Entfernen` löscht sie |

**Die Prüfung des Dauerbetriebs liegt allein in `./firma waechter`** (S-838): Der Wächter prüft in einem Aufruf als Liste mit Namen `herzschlag` (Is-alive) und `dauerbetrieb` (Halter und Takt; `plattformen/dauerbetrieb.py`). Es gibt genau eine Unit dafür, `coaseai-waechter.service` mit `coaseai-waechter.timer` (alle fünf Minuten, Vorlagen in `bootstrap/vorlagen/linux/`, Anleitung dort). Eigene Units und ein eigenes Skript für den Dauerbetrieb gibt es nicht mehr; die Prüfung läuft nur unter WSL (sonst `uebersprungen`).

**Wer neu startet.** Den Takt startet der Wächter in WSL neu (`systemctl --user start --no-block coaseai-takt.service`). Den Halter kann nur Windows neu starten, denn in der Distribution ist Interop aus (`wsl.conf`, Entscheidung Gruender, Frage 10): Das tut die Aufgabe, die je Minute wiederholt; der Wächter schreibt dazu nur die Zeilen `halter_fehlt` und `halter_neu`.

**Protokoll der Firma.** `laufzeit/dauerbetrieb.log`, nur angehängt, je Ereignis eine Zeile `<Zeit> <ereignis> <schluessel=wert> …`: `halter_neu`, `halter_fehlt`, `takt_neu_gestartet`, `takt_start_fehlgeschlagen`, `takt_angehalten`, `takt_nicht_enabled`, `dienst_unerreichbar`. Eine Zeile je Wechsel, nicht je Minute (Stand in `laufzeit/dauerbetrieb.json`); jeder Startversuch des Takts ist eine Zeile. Daneben das Journal: `journalctl --user -u coaseai-waechter`.

**Wann der Wächter den Takt startet.** Nur, wenn er nicht geladen ist und nicht gewollt steht: seit dem Start des Dienst-Managers nie gelaufen (etwa nach einem Neustart der Distribution) oder nach einem Absturz, den `Restart=on-failure` nicht aufgefangen hat (`failed`). Einen Takt, den du mit `systemctl --user stop coaseai-takt.service` angehalten hast (danach `inactive`, auch nach einem harten Stopp mit `Result=timeout`), lässt er stehen und schreibt einmal `takt_angehalten`; ebenso nach einem Ende mit Exit 0, das die Unit bewusst nicht neu startet.

**Grenzen.** Der Wächter fasst den Takt nicht an, solange `laufzeit/einspielen_takt.json` steht (`./firma einspielen` hat ihn angehalten und startet ihn selbst), wenn die Unit des Takts nicht `enabled` ist und wenn er gewollt steht (oben). Er verweigert außerhalb von WSL (`betriebsart_nicht_wsl`) und in einem Agentenlauf (`nur_dienst`). `nur_dienst` ist ein Hinweis aus der Umgebung, kein Beleg (wie `COASE_DIENST` in der Linux-Anleitung, Abschnitt 4): Er greift, wenn `COASE_AGENT` oder `COASE_RUN` gesetzt sind; wer sie entfernt, erreicht den Durchgang. Eine Befugnis entsteht dadurch nicht, denn der Durchgang ruft nur `systemctl --user show` und `start` für den Takt, und das kann, wer ihn ausführen kann, auch direkt. Halter und Wächter öffnen keinen Port und haben kein Netz: Der Halter ist `/bin/sleep`, der Wächter liest nur `/proc` und `laufzeit/` und ruft nur `systemctl --user` über den User-Bus. Für Agenten entsteht keine Befugnis: kein Verb, kein Werkzeug, kein Eintrag in der Nachweiskette.

## Einrichten

Nur du, im eigenen Terminal, in dieser Reihenfolge. Voraussetzung: `bootstrap/vorlagen/linux/README.md`, Abschnitte 1 bis 3 (wsl.conf, Linger, Units des Takts und des Wächters). **In WSL** brauchst du nichts Eigenes: Der Wächter (`systemctl --user enable --now coaseai-takt.service coaseai-waechter.timer`) prüft den Dauerbetrieb mit.

**In Windows**, in deiner eigenen PowerShell (nicht als Administrator): Kopiere `halter.ps1` und `coaseai-halter.xml` aus `\\wsl.localhost\<Distro>\<firma>\geruest\operator\werkzeuge\wsl\` in einen Ordner deines Windows-Benutzers, dann dort:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\halter.ps1 -Distro <Distro> -Einrichten
```

`<Distro>` ist der Name aus `wsl.exe -l -q` (nur Buchstaben, Ziffern, `.`, `_`, `-`). Das Skript legt sich unter `%LOCALAPPDATA%\coaseAI\` ab, trägt dich als Benutzer ein und startet die Aufgabe einmal. `-ExecutionPolicy Bypass` gilt nur für diesen Aufruf und für die Aufgabe, die Richtlinie des Rechners bleibt.

**Prüfen:**

- Windows: `Get-ScheduledTask -TaskPath '\coaseAI\' -TaskName Halter` meldet `Ready` oder `Running`; `Get-CimInstance Win32_Process -Filter "Name = 'wsl.exe'"` zeigt genau einen Prozess mit `--exec /bin/sleep infinity` je Distribution, auch nach einem zweiten `Start-ScheduledTask`.
- WSL: `systemctl --user list-timers coaseai-waechter.timer` nennt den nächsten Lauf; `laufzeit/dauerbetrieb.log` hat die Zeile `halter_neu`; `systemctl --user show -p ActiveState coaseai-takt.service` meldet `ActiveState=active`.

**Takt von Hand anhalten.** `systemctl --user stop coaseai-takt.service` (Linux-Anleitung, Abschnitte 4 und 5, und vor `./firma sicherung wiederherstellen --mensch gruender`) genügt: Der Wächter lässt den angehaltenen Takt stehen, bis du ihn mit `systemctl --user start coaseai-takt.service` wieder startest. Dauerhaft aus: `systemctl --user disable --now coaseai-takt.service`; dann meldet der Wächter einmal `takt_nicht_enabled` und startet nichts. `./firma einspielen` braucht nichts davon. Den Wächter selbst pausierst du mit `systemctl --user stop coaseai-waechter.timer` und startest ihn mit `systemctl --user start coaseai-waechter.timer` wieder.

## Entfernen (Rückweg)

Nur du, im eigenen Terminal.

**In Windows**, in deiner PowerShell:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$env:LOCALAPPDATA\coaseAI\halter.ps1" -Distro <Distro> -Entfernen
```

Das löscht die Aufgabe `\coaseAI\Halter`, beendet den Halter und entfernt die Ablage. Ohne das Skript geht die Aufgabe auch so weg: `schtasks /Delete /TN "\coaseAI\Halter" /F`. Danach beendet WSL die Distribution wieder etwa 20 Sekunden nach dem letzten Fenster.

**In WSL** gibt es nichts Eigenes zu entfernen; der Wächter (`coaseai-waechter.timer`) bleibt, die Anleitung dazu steht in `bootstrap/vorlagen/linux/README.md`. `laufzeit/dauerbetrieb.log` bleibt als Protokoll liegen.

# Tägliche Sicherung und Abholung (S-818, F-227)

Die Firma ist außerhalb der WSL gesichert: Ein Timer in WSL sichert täglich, eine Windows-Aufgabe holt das Archiv über `\\wsl$` ab. `automount` in `/etc/wsl.conf` bleibt aus; die Abholung liest nur über den Weg `\\wsl$\<Distro>\…`, nie über `/mnt/`.

| Datei | Seite | Zweck |
|---|---|---|
| `coaseai-sicherung.timer` | WSL | täglich 03:30 (`Persistent=true`) |
| `coaseai-sicherung.service` | WSL | ruft `dauersicherung.py`: `sicherung.sichern` (Safe State, Scan), dann `firma-<ts>.tar.gz.sha256` daneben, Zeile in `laufzeit/sicherung-timer.log` |
| `dauersicherung.py` | WSL | der Lauf; dazu `probe` (Wiederherstellungsprobe in einen leeren Probeordner außerhalb der Firma) und `staende_anzahl` |
| `abholen.ps1` | Windows | kopiert neue Stände, prüft sha256 gegen `.sha256` und Quelle, behält die neuesten N; `-Probe` entpackt den neuesten Stand in `<Ziel>\probe-<ts>` und prüft das Manifest; `-Einrichten`, `-Entfernen` |
| `coaseai-abholen.xml` | Windows | Aufgabe `\coaseAI\Abholen`, täglich 04:30, ohne Fenster, ohne Administratorrechte |

**Meldung (S-1358).** Scheitert der Lauf, bekommen Stab und Architekt je eine Nachricht (`escalation.raise` von `plattform`) mit Grund, Dateinamen und Alter der letzten vollen Sicherung, nie mit dem Treffer. Scheitert die Meldung, bleiben Weigerung und Protokollzeile (`meldung_gescheitert`). Keine Meldung bei `nur_dienst`.

**Startpause (S-1360, ADR 157).** Die tägliche Sicherung kündigt sich an: Der Takt beginnt nichts Neues, laufende Arbeit geht zu Ende, STOP bleibt aus. Nach höchstens 30 Minuten gilt STOP wie bisher. Die Pause endet mit dem Prozess der Sicherung, auch nach einem Absturz. `./firma sichern` von Hand und das Einspielen kündigen nichts an.

**Diensteinheit neu einrichten (S-1360), nur du am eigenen Terminal, zeitgleich mit dem Einspielen.** Das Einspielen ändert die Kopie unter `~/.config/systemd/user/` nicht: `geruest/operator/werkzeuge/wsl/coaseai-sicherung.service` erneut dorthin kopieren, `{{FIRMA}}` ersetzen, `systemctl --user daemon-reload`. Mit der alten Einheit (`TimeoutStartSec=900`) bricht systemd eine länger wartende Sicherung ab, und es entsteht keine Sicherung.

**N.** `laufzeit/konfiguration.json`, Schlüssel `sicherung_staende` (ganze Zahl 1 bis 365, Standard 7). Ein anderer Wert: `konfiguration_ungueltig` (WSL), Exit 2 (Windows), nichts wird gelöscht. Gelöscht wird nur, was `firma-<ts>.tar.gz` heißt, und nur nach erfolgreicher Prüfung des neuen Stands.

**Einrichten, nur du im eigenen Terminal.** WSL: Units nach `~/.config/systemd/user/` kopieren, `{{FIRMA}}` im Service ersetzen, `systemctl --user daemon-reload`, `systemctl --user enable --now coaseai-sicherung.timer`. Windows (PowerShell, nicht als Administrator, Dateien aus `\\wsl.localhost\<Distro>\<firma>\geruest\operator\werkzeuge\wsl\` in einen eigenen Ordner kopieren):

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\abholen.ps1 -Distro <Distro> -FirmaPfad /pfad/zur/firma -Ziel D:\coaseAI-Sicherung -Einrichten
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$env:LOCALAPPDATA\coaseAI\abholen.ps1" -Distro <Distro> -FirmaPfad /pfad/zur/firma -Ziel D:\coaseAI-Sicherung -Probe
```

**Entfernen.** Dieselbe Zeile mit `-Entfernen` (die Stände bleiben); in WSL `systemctl --user disable --now coaseai-sicherung.timer` und die zwei Dateien löschen.

**Was erst Gruender misst** (Außenschritt, Art probe): ein Lauf des Timers mit Zeitstempel, Ablageort, sha256-Abgleich, Zahl der Stände, `-Probe` grün.
