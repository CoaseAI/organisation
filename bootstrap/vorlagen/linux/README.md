# Die Firma unter Linux/WSL: systemd-User-Units statt LaunchAgents

U9a (Umzug WSL). Unter Linux und WSL ersetzen drei systemd-User-Units die beiden LaunchAgents aus `bootstrap/START.md`: `coaseai-takt.service` (Takt im Dauerlauf, Gegenstück zu `de.coaseai.firma.takt.plist`), `coaseai-waechter.service` mit `coaseai-waechter.timer` (Wächter alle fünf Minuten, Gegenstück zu `de.coaseai.firma.waechter.plist`). Dazu kommt `wsl.conf` als Vorlage für `/etc/wsl.conf`. Den Aufbau der Units prüft LR34 (`model/README.md`). Was nur echtes systemd und WSL zeigen, misst der Architekt auf Linux (`plattformen/OFFEN.md`, Abschnitt U9a); Aussagen mit **Annahme** sind dort noch nicht gemessen.

## 1. wsl.conf

Kopiere `wsl.conf` aus diesem Ordner als Administrator nach `/etc/wsl.conf` und führe danach auf der Windows-Seite `wsl --shutdown` aus; erst der Neustart der Instanz liest die Datei.

- `[boot] systemd=true`: systemd läuft als PID 1, ohne das gibt es keine User-Units.
- `[interop] enabled=false`, `appendWindowsPath=false`: Die Instanz startet keine Windows-Programme und übernimmt den Windows-`PATH` nicht.
- `[automount] enabled=false`, `mountFsTab=false`: Keine Windows-Laufwerke unter `/mnt/<x>` und kein Einhängen über `/etc/fstab` beim Start. Darum liegt die Firma nie dort.

**Übergabe von Dateien** (Entscheidung Gruender, Frage 10): nur über einen ausdrücklich eingehängten Ordner außerhalb von `COASE_HOME`. Weil automount und fstab aus sind, hängt der Administrator ihn bei Bedarf von Hand ein, z. B. `sudo mount -t drvfs '<Windows-Ordner>' <Übergabeordner>` (**Annahme** zur WSL-Syntax), und löst ihn nach der Übergabe wieder mit `sudo umount <Übergabeordner>`. `<Übergabeordner>` liegt nie unter dem Firmenordner.

## 2. Linger

Als Administrator: `loginctl enable-linger <firmenbenutzer>`. Ohne Linger enden die User-Units mit der letzten Sitzung des Benutzers (**Annahme**).

## 3. Units installieren

Als Firmenbenutzer:

```sh
mkdir -p ~/.config/systemd/user
cp coaseai-takt.service coaseai-waechter.service coaseai-waechter.timer ~/.config/systemd/user/
```

Ersetze in den kopierten Dateien `{{FIRMA}}` (dein Firmenordner, dort liegt `./firma`) und `{{CLAUDE_BIN_DIR}}` (Ausgabe von `dirname "$(command -v claude)"`) durch absolute Pfade. **Beide Pfade ohne Leerzeichen und ohne `%`**: systemd trennt `ExecStart` an Leerzeichen und liest `%` als Kennzeichner. `COASE_HOME` steht nicht in der Unit, der Wrapper `./firma` setzt es selbst auf seinen Ordner. Dann:

```sh
systemctl --user daemon-reload
systemctl --user enable --now coaseai-takt.service coaseai-waechter.timer
```

## 4. Anhalten und Log

Anhalten: `systemctl --user stop coaseai-takt.service`. Der Takt beendet die Agentenläufe, die gerade arbeiten, und bucht sie; was nach 60 Sekunden noch lebt, beendet systemd hart (**Annahme** zu `KillMode=mixed`, misst der Architekt). Das Log steht im Journal: `journalctl --user -u coaseai-takt` (Wächter: `journalctl --user -u coaseai-waechter`). Starte daneben kein zweites `./firma takt --dauer`: Ein zweiter Dauerlauf verweigert `takt_dauer_laeuft`, solange der erste lebt. In der Kette steht der Takt dieser Unit mit `herkunft` `systemd`, an der Kennung jedes Durchgangs `takt:<Zeit>-<pid>:systemd` (U9b); erkannt wird das an `COASE_DIENST` und `INVOCATION_ID`, ein Hinweis aus der Umgebung, kein Beleg.

## 5. Aktualisieren

U11a (Umzug WSL): Ab U11a spielt `./firma einspielen --ref <ref> --mensch gruender` auch unter Linux und WSL ein. Es hält `coaseai-takt.service` über `systemctl --user` an, spielt ein, prüft und startet ihn genau einmal wieder. Vorher prüft es die installierte Unit: `takt_unit` in `laufzeit/konfiguration.json`, sonst `~/.config/systemd/user/coaseai-takt.service`. Verlangt sind `ExecStart` als Wrapper dieser Firma mit `takt --dauer`, `KillMode=mixed` und `Restart=on-failure`, und systemd muss genau diese Datei geladen haben. Ohne User-Bus verweigert es mit `dienst_unerreichbar` und startet keinen Takt. Ein Stand vor U11a verweigert unter Linux mit `dienst_nicht_unterstuetzt`. Dann, und solange die Messung des Architekten offen ist (`plattformen/OFFEN.md`, U11a), gilt der Weg von Hand, in dieser Reihenfolge:

```sh
# vorher alle Sessions beenden
systemctl --user stop coaseai-takt.service
./firma sichern
./firma update --ref main --mensch gruender
./firma pruefen
systemctl --user start coaseai-takt.service
```

## 6. Leerlauf und Neustart von Windows

Entscheidung Gruender, Frage 7: Der Takt startet bei der Windows-Anmeldung über den Taskplaner, mit einem Wächter-Timer. WSL beendet die Distribution etwa 20 Sekunden nach dem letzten Client von `wsl.exe` (Befund 11.12. auf Main). U7c baut das in `geruest/operator/werkzeuge/wsl/`: Eine Aufgabe im Windows-Taskplaner (`coaseai-halter.xml`, `halter.ps1`) startet bei deiner Anmeldung und danach je Minute höchstens einen Halter `wsl.exe -d <Distro> --exec /bin/sleep infinity`, ohne Fenster; der eine Wächter (`coaseai-waechter.timer`, alle fünf Minuten, `./firma waechter`) prüft dabei neben dem Is-alive-Herzschlag als zweite Prüfung `dauerbetrieb` Halter und Takt, startet den Takt neu und schreibt eine Zeile nach `laufzeit/dauerbetrieb.log`; eine eigene Unit dafür gibt es nicht. Einrichten und Entfernen nur du im eigenen Terminal: `geruest/operator/werkzeuge/wsl/README.md`. Einen Takt, den du von Hand angehalten hast (`systemctl --user stop coaseai-takt.service`, Abschnitte 4 und 5, und vor `./firma sicherung wiederherstellen --mensch gruender`), lässt der Wächter stehen; er startet ihn nur, wenn er seit dem Start des Dienst-Managers nie lief oder abgestürzt ist. Ein Leerlaufwert in `.wslconfig` ersetzt die Aufgabe nicht.

## 7. Umzug vom Mac auf Main (U17)

U17 (Umzug WSL). Entscheidung Gruender vom 10.12. (Eintrag 106): Es gibt keinen Weg zurück auf den Mac. Bis zum Erfolg der Transitionsphase läuft die Firma auf dem Mac weiter, danach ist der Mac raus. Danach sichert und stellt die Firma nur auf Main wieder her: `./firma sichern` dort, nach einem Einspielen der DB-Rückweg mit `./firma sicherung wiederherstellen --mensch gruender` (RS-04).

**Voraussetzungen.** Ausgeführt wird erst, wenn Gruender das Abschalten in einem eigenen Entscheidungseintrag entschieden hat. Der Eintrag nennt den Erfolg der Transitionsphase und belegt mindestens Folgendes; vorher wird nichts aus diesem Abschnitt ausgeführt.

- Probeumzug grün (U16).
- `org-linux` und `org-linux-voll` am selben Commit auf der Testinstanz grün, 0 Übersprünge, Testzahl passt (U14b).
- Sandbox der Agentenläufe auf Main gemessen und im Launcher angebunden (U7bb).
- `laufzeit/detail/` und `laufzeit/laeufe/` werden getrennt übertragen (U15b).

Offene Punkte stehen in `plattformen/OFFEN.md`, Abschnitt U17.

**Auf dem Mac**, im eigenen Terminal, in dieser Reihenfolge:

1. Alle Sessions beenden (`./firma stab`, `./firma architekt`).
2. Takt und Wächter anhalten: `launchctl bootout gui/$(id -u)/de.coaseai.firma.takt`, dann `launchctl bootout gui/$(id -u)/de.coaseai.firma.waechter`. Der Takt bucht dabei die Läufe, die gerade arbeiten.
3. Beide Plists entfernen: `rm ~/Library/LaunchAgents/de.coaseai.firma.takt.plist ~/Library/LaunchAgents/de.coaseai.firma.waechter.plist`. Sonst lädt launchd sie bei der nächsten Anmeldung wieder (`RunAtLoad`, **Annahme**).
4. `./firma stop`. Steht STOP schon vor dem Sichern, bleibt es danach stehen; ohne STOP öffnet `./firma sichern` die Firma nach dem Archiv wieder.
5. Steht `takt_plist` in `laufzeit/konfiguration.json`, den Schlüssel entfernen (sonst `scan_treffer`).
6. `./firma sicherung umzug --mensch gruender` (U15b, U15c). Im selben Safe State entstehen zwei Dateien: das normale Archiv unter `sicherung/` (wie `./firma sichern`) und das Umzugsarchiv mit `laufzeit/detail/` und `laufzeit/laeufe/` unter `sicherung/umzug/`. Beide zusammen sind die Quelle für Main; ein Paar aus zwei getrennten Aufrufen mit Arbeit dazwischen weist das Einspielen ab (`umzug_nicht_im_safe_state`). Das Umzugsarchiv enthält Protokolle mit Pfaden dieses Rechners: nur für den Weg nach Main, vertraulich behandeln.
7. Prüfen:
   - `launchctl print gui/$(id -u)/de.coaseai.firma.takt` und `launchctl print gui/$(id -u)/de.coaseai.firma.waechter` finden keinen Dienst.
   - Kein Prozess trägt `geruest/plattformen/cli.py takt --dauer`.
   - In `~/Library/LaunchAgents/` liegt keine der beiden Plists.

Auf dem Mac startet danach nichts mehr: keine Session, kein Dienst. Der Firmenordner bleibt mit STOP liegen.

**Auf Main**, als Firmenbenutzer, weiter in dieser Reihenfolge:

8. Beide Dateien aus Schritt 6, das Archiv und das Umzugsarchiv, über den Übergabeordner (Abschnitt 1) auf ext4 außerhalb des Firmenordners kopieren, danach `sudo umount <Übergabeordner>`.
9. Kein anderer Takt: `systemctl --user show -p ActiveState coaseai-takt.service` meldet `ActiveState=inactive`. Eine Probe aus U16 vorher anhalten und ihre Units entfernen.
10. Über das Einrichtungsskript (U16c, U16g): `sh umzug/einrichten.sh teil2 --archiv <Archiv> --umzug-archiv <Umzugsarchiv> --ziel <Arbeitsordner>/firma --git-name "<dein Name>" --git-email "<deine private Adresse>"`. Teil 2 ruft spawn.py mit `--aus-sicherung <Archiv> --umzug-archiv <Umzugsarchiv>` auf, ohne Netz, und die Firma steht danach unter STOP (C5). Das Ziel muss leer sein: Steht dort schon eine Firma (etwa aus einem Lauf ohne `--umzug-archiv`), verweigert Teil 2 `umzug_archiv_firma_vorhanden` und spielt nichts ein; dann das Ziel leeren (Entscheidung Gruender) oder eine frische Distribution nehmen und Teil 2 noch einmal. Ohne das Skript direkt: `python3 bootstrap/spawn.py <Arbeitsordner>/firma --aus-sicherung <Archiv> --umzug-archiv <Umzugsarchiv> --git-name "<dein Name>" --git-email "<deine private Adresse>"` (`bootstrap/START.md`, „Umziehen“); STOP zieht nicht mit, die Firma steht danach ohne STOP da. In beiden Fällen startet kein Agent.
11. `./firma umgebung pruefen` und `./firma pruefen` müssen grün sein. Dann `ablage_go` neu eintragen und die Prüfumgebungen neu bauen: `./firma pruefumgebung bauen --mensch gruender`, je einmal mit `--python 3.12` und `--python 3.14`.
12. Units nach Abschnitt 3 installieren, dann `systemctl --user enable --now coaseai-takt.service coaseai-waechter.timer`.
13. Prüfen:
    - Genau ein Takt: `systemctl --user show -p ActiveState coaseai-takt.service` meldet `ActiveState=active`, und die Kennung des nächsten Durchgangs endet auf `:systemd` (Abschnitt 4).
    - `./firma waechter` meldet nichts.

Scheitert ein Schritt auf Main, wird er auf Main behoben; auf dem Mac startet nichts neu.
