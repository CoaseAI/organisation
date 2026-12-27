# Was ins Repo gehört, Version, Sicherung

**Richtung Gruender (2026-11-01, N13):** Es gibt an sich keine Testumgebung, die Organisation entwickelt sich schrittweise im laufenden System. Eine Testumgebung kann der Nutzer gerne in einem separaten Ordner von Grund auf per Bootstrap neu aufbauen, das ist dann unabhängig. Es gibt eine Versionsnummer der Organisation: Die Organisation läuft in einem Repository und wird in einem gewissen Rahmen weiterentwickelt. Protokolle, Arbeitsergebnisse und Status gehören nicht dazu, sondern nur das Gerüst des Unternehmens, das per Bootstrap wieder aufgebaut werden kann. Soll ein Unternehmen gesichert werden, gibt es einen Backup-Mechanismus, der es in einem Safe State sichert, also wenn gerade nichts arbeitet.

Gruender hat dazu um einen Vorschlag gebeten. Alles Weitere auf dieser Seite ist *Vorschlag*.

## Trennung

**Prüffrage:** Wird es gebraucht, um dasselbe Unternehmen in einem leeren Ordner wieder aufzubauen? Dann ist es Gerüst. Entsteht es beim Arbeiten? Dann ist es Laufzeit.

| Gerüst, im Repo | Laufzeit, außerhalb |
|---|---|
| `README.md`, `CLAUDE.md`, Invarianten, `bootstrap/` | Protokolle, Laufprotokolle, Run-Records |
| `model/` einschließlich Version | Arbeitsergebnisse (die gehören in die Repos der Produkte, auch in Produkte, die nur in der Firma leben, Eintrag 049) |
| `mandates/`, `playbooks/`, `templates/`, `policies/`, `legal/`, `adr/`, `beirat/`, `structure/` | Status, Backlog-Einträge, Claims, Bus |
| `operator/`: Skill und Log der Vorgaben | Budget gegen Ist, Tokens, Arbeitsstunden der Agenten |
| Plattformen als Code: lokale MCP-Server und Python-Skripte mit Tests | Daten der Plattformen, Agentenliste mit Zählern |
| `decisions/system/`: Entscheidungen, die das Gerüst ändern | Entscheidungslog von Agenten, Teams, Einheiten |
| `kpis/` als Katalog und Definition, `plans/` als Struktur | Kennzahlwerte, Wochenberichte, Sollwerte |
| `risks/README.md`, Vorlagen | Risikolisten von Team, Einheit und Unternehmen, Dashboards als erzeugte Dateien |
| | Secrets: nie im Repo, nie im Backup im Klartext |

**Was sich dadurch ändert:** Heute liegen Wochenwerte in `kpis/`, Freigaben von Gruender in `decisions/` und das Risikoregister in `internes Dokument`. Das passt, solange noch nichts läuft. Mit dem ersten Laufzeit-Agenten wandern sie in den Laufzeit-Ordner, Freigaben von Gruender bleiben als Nachweis aber auch dort append-only. Der Entwurf bleibt bis dahin im Repo.

**Eintrag 049:** Teams und Produktregeln aus dem Laufbetrieb (`./firma team anlegen`, `./firma produkt regeln`) liegen unter `laufzeit/overlay/` und gehören in die Sicherung, nicht ins Repo. Ins Repo gehört nur, was jede Firma braucht, etwa die Grundlagen in `../playbooks/webauftritt.md`.

**Die Grenze ist nicht scharf:** Technische Entscheidungen zur Organisation sind Gerüst, Freigaben im Tagesgeschäft sind Laufzeit. Im Zweifel Gerüst, wenn ein neuer Aufbau ohne sie anders ausfiele.

## Laufzeit-Ordner

Der Laufzeit-Ordner liegt in der Firma (`<firma>/laufzeit/`), außerhalb des Repos, mit einer Hash-Kette nur zum Anfügen. Pfade darin sind relativ zur Firma. P6 (Nachweis) behält so eine Hash-Kette, auch ohne das Firmen-Repo. Der Launcher (P10) schreibt in jeden Run-Record die Version der Organisation.

**Plattform 0.14.0, Detaildaten:** `laufzeit/detail/` (je Tag eine Datei mit einem Satz je Werkzeugaufruf) und `laufzeit/laeufe/` (`auftrag.md`, `ergebnis.json` je Lauf) stehen nicht in der Sicherung (`sicherung.LAUFZEIT_OHNE`). Sie bleiben mindestens 30 Tage (`detail_frist_tage` in der Konfiguration der Firma, nie weniger als 30), dann löscht sie der Takt; in einem Archiv überlebten sie die Frist. Dauerhaft bleiben die Kette mit einem Eintrag je Tag (Anzahl, sha256) und je Löschung sowie die Kennzahlen der Läufe in der Datenbank. Nach dem Einspielen nennt `./firma pruefen` die fehlenden Tage „nicht gesichert“. Archive von vor 0.14.0 enthalten `laeufe/` noch. Checked by: `detail.pflegen`, `detail.pruefung`; `plattformen/tests/test_detail.py`.

## Version der Organisation

Sie steht in `../model/organisation.yaml`. Beim Bootstrap wird sie gesetzt, jeder Merge, der das Gerüst ändert, erhöht sie, mit Git-Tag `org-v<version>`:

| Teil | Erhöht bei |
|---|---|
| Hauptnummer | Invarianten, Aufbau, Autonomiestufen, unumstößliche Regeln |
| Zweite Nummer | Mandate, Plattformen, Abläufe, neue Einheit |
| Dritte Nummer | Korrekturen ohne Wirkung auf Rechte oder Abläufe |

„In einem gewissen Rahmen“: Was ohne Gruender geht, regeln die Vorgaben für den Architekten (N3, Regeln noch festzulegen). Bis dahin merged Gruender.
„In einem gewissen Rahmen“ (Entscheidung 2026-11-11, E1): Der Architekt stimmt Versionen aus dem Produkt `organisation` im Rahmen zu; die Regeln stehen in `plattformen/zustimmung.py` (Mandat 0.6). Außerhalb entscheidet Gruender. Merge, Tag und Push ins Gerüst macht weiter Gruender, bis die Übernahme ohne GitHub kommt.

## Sicherung im Safe State

Umgesetzt in `../plattformen/sicherung.py` (`firma sichern`). Abweichung vom Vorschlag unten: Das Archiv ist in v0 nicht verschlüsselt und liegt zunächst in `sicherung/` auf dem Rechner (`START.md`).

1. **Anhalten:** Der Launcher nimmt keine neuen Läufe an, Termine werden nicht geweckt.
2. **Leerlaufen:** Laufende Läufe enden innerhalb einer Frist, was nicht endet, wird abgebrochen und seine Aufgabe zurückgelegt. Der Bus hat keine offenen Claims mehr.
3. **Prüfen:** Ein Skript meldet Safe State, nicht ein Agent. Sonst wird nicht gesichert.
4. **Sichern:** Archiv des Laufzeit-Ordners mit Commit des Gerüsts, Version der Organisation, Prüfsummen und Hash-Kette von P6. Das Archiv ist verschlüsselt und liegt außerhalb des Rechners.
5. **Weiterlaufen:** Launcher wieder öffnen, Eintrag im Log.

**Wiederherstellen:** Bootstrap auf dem gesicherten Commit, Laufzeit einspielen, Hash-Kette und Linter prüfen. Das wird geprobt, sonst ist es keine Sicherung. Das Chaos-Team fasst die Backups nicht an (`../mandates/chaos-team.md`).

## Umzug auf einen anderen Rechner

**Richtung Gruender (2026-11-01):** Wenn der initiale Bootstrap funktioniert, wird er auf einem zweiten Rechner ausgeführt und das Backup des Unternehmens dort eingespielt. Umgesetzt: `spawn.py --aus-sicherung`, im Probelauf in einen zweiten Ordner gespielt, keine Pfade des ersten Ordners in den Daten (`START.md`, „Umziehen“).

*Vorschlag:* Das Archiv enthält die Laufzeit, die Produkte als Git-Bundle und den Stand des Gerüsts, keine Secrets und keine Pfade dieses Rechners. Auf dem neuen Rechner: Claude Code und GitHub anmelden, Bootstrap ausführen, Archiv einspielen, Hash-Kette und Linter prüfen. Eine Anmeldung oder ein Git-Name wandert nie mit. Das wird vor dem Umzug geprobt.

**U15a (Umzug WSL): was mitzieht und was nicht.**

- Kette und Tabellen kommen gleich an: die Kette des Archivs byte-genau als Anfang der Kette im Ziel, alle Tabellen von `firma.sqlite` außer `nachweis_kopf` zeilengleich. Danach hängt `erzeugen.py` eigene Einträge an (`bootstrap.erzeugen`, `bootstrap.pruefen`), `nachweis_kopf` folgt dem neuen Kopf.
- `laufzeit/detail/` und `laufzeit/laeufe/` stehen nicht im Archiv. Nach der Entscheidung Gruender 10.12. (Frage 3) werden sie getrennt übertragen, und die Löschfrist läuft weiter. Das ist U15b. Bis dahin meldet `./firma pruefen` die Tage „nicht gesichert“.
- `laufzeit/pruefung/anfrage_gesperrt/` (Absenderangaben und zurückgehaltener Text der Anfragen von außen, S-1497) steht nie im Archiv und ist nach dem Wiederherstellen verloren; Folgen in `internes Dokument`.
- `git_name`/`git_email` kommen aus den Argumenten von spawn. `ablage_go` trägt Gruender neu ein (`sicherung.KONFIG_OHNE`).
- Anmeldungen (Claude Code, gh), SSH-Schlüssel und die globale Git-Konfiguration stehen nie im Archiv (Secret-Scan; spawn verweigert `.ssh`, `.aws`, `.env`, `*.pem`, `*.key`). Sie werden auf dem neuen Rechner eingerichtet.
- `werkstatt/` und Worktrees ziehen nicht mit. Zweige mit Commits kommen über die Bundles zurück.
- Ein gesetzter `takt_plist` zieht nicht mit: Er ist ein absoluter Pfad dieses Rechners, der Scan trifft ihn in `konfiguration.json`, und `./firma sichern` bricht mit `scan_treffer` ab. Vor dem Sichern den Schlüssel entfernen. Die Dienste unter Linux kommen mit U9/U11 (`takt_unit`).
- Ein URL-`austausch_remote` zieht mit. Ein lokaler Pfad fällt weg, unter linux/wsl auch eine Datei-URL wie `file:///tmp/…`.
- Unter linux/wsl nimmt `bereinigen` zusätzlich `/tmp/`, `/root/`, `/mnt/<Laufwerk>/` heraus (`ABS_PFAD_LINUX`), ebenso bei unbekannter Betriebsart (natives Windows, ungetestet). Der Scan der Sicherung bleibt auf jeder Plattform bei `ABS_PFAD`, weil die Laufzeit einer umgezogenen Firma ältere Zeilen mit `/tmp/` trägt. Der strengere Scan kommt mit U15c nach der Bereinigung dieser Zeilen. Offen bleiben unter linux/wsl `/var/tmp`, `/Volumes`, `/opt`, `/media`, `/srv`, `/mnt/wslg`. Unter macOS bleiben dazu `/tmp`, `/root` und `/mnt` offen, wie bisher.
- Eine Probe geht immer in einen ausdrücklich genannten, leeren Zielordner, nie ohne Ziel (Standard ist `[entfernt]`). Einen vollen Ordner überschreibt spawn nie (`ziel_nicht_leer`).

Checked by: `plattformen/tests/test_sicherung.py` (`UmzugPfade`, `UmzugScan`), `bootstrap/tests/test_sicherung_einspielen.py` (`Umzug`).

**U16a (Umzug WSL): Probeumzug nach Main.**

- **Zweck und Stand.** Die Probe zeigt auf Main, dass die Firma aus einem Archiv des Macs aufgebaut, geprüft, als Dienst gestartet, eingespielt, gesichert und auf Main wiederhergestellt werden kann. Sie gehört zur Transitionsphase (Entscheidung Gruender 10.12., Eintrag 106): Der Mac läuft weiter, bis die Phase erfolgreich ist; danach ist er raus. Es gibt keinen Rückweg von Main zum Mac und keine Rückspiel-Probe auf den Mac. Durchgeführt wird die Probe erst nach der Entscheidung Gruender (U16b); diese Seite beschreibt nur den Ablauf.
- **Tor vor der Probe** (ist einer rot, gibt es keine Probe): `./firma umgebung pruefen` ist in der Probe-Distribution grün (U1a: ext4, Interop und automount aus, `wsl.conf` nach `bootstrap/vorlagen/linux/`, Python 3.14 unter `/usr/local/bin`, bwrap vorhanden). Die AppArmor-Ausnahme gilt nur für `/usr/bin/bwrap` (Eintrag 107). Die Ports sind geprüft (Test `plattformen/tests/test_u16a_probeumzug.py`, Messung U16a-M1 in `plattformen/OFFEN.md`). `org-linux` und `org-linux-voll` sind am Commit des Archivs auf der Testinstanz grün, 0 Übersprünge (U14b, Entscheidung Gruender).
- **Konto und Ort.** Eigener Linux-Benutzer `<probebenutzer>` in `<Distribution>`, nie `konto-beispiel-1` oder `coase-linuxlauf` (dort beendet der Linux-Prüfort jeden Prozess des Laufkontos, OFFEN.md U3ba-F4). Im Konto der Probe keine Anmeldung bei GitHub, kein SSH-Schlüssel, keine Git-Anmeldedaten: Die Probe kann weder in die Produkt-Repos noch in das Austausch-Repo schreiben, obwohl ein URL-`austausch_remote` mitzieht. Claude Code braucht die Probe nicht, solange STOP gilt (**Annahme**, Messung U16a-M3).
- **Einrichten mit Skript (U16c).** `umzug/einrichten.sh` richtet in der neuen Distribution die Abschnitte B und C der Checkliste ein, die bisher von Hand liefen. Jeder Schritt schreibt eine Zeile `[<Kennung>] <Schritt>: …`; ein zweiter Lauf ändert nichts und meldet „schon da“; der erste Fehler bricht ab, eine Weigerung endet mit `REFUSED <grund>`. Der Firmenbenutzer ist `coase-firma` (Entscheidung Gruender, für die Probe `<probebenutzer>`), ohne sudo.
  1. Als root: `sh umzug/einrichten.sh teil1 --python-version 3.14.<n> --python-sha256 <sha256 des Quellarchivs von python.org> --pyyaml-sha256 <sha256 des Wheels von PyYAML 6.0.3 für cp314>`. Version und Prüfsummen trägt Gruender nach python.org und PyPI ein, das Skript rät keine. Es installiert git, sqlite3, bubblewrap, socat, ca-certificates, baut Python aus der Quelle nach `/usr/local/bin`, legt das Wheel von PyYAML für Teil 2 ab, legt `coase-firma` an, die AppArmor-Regel nur für `/usr/bin/bwrap` (Eintrag 107; unter WSL ohne Wirkung), für `coase-firma` die Einstellung `DISABLE_AUTOUPDATER=1` von Claude Code und setzt in `/etc/wsl.conf` die Werte der Vorlage (eine vorhandene Datei bleibt einmal als `wsl.conf.vor-einrichten`). Seit U16d: In `/etc/wsl.conf` setzt das Skript nur die verlangten Schlüssel und dazu `[user] default=coase-firma` (die Distribution entstand per `wsl --import`, ohne diese Zeile liefe nach einem Neustart jedes `wsl -d coase-firma …` als root); alle anderen Zeilen bleiben. Ist unter `/usr/local/bin/python3` schon ein Python 3.14.x mit venv, ensurepip, ssl und sqlite3, baut es nichts; das kann ein selbst gebautes sein oder ein Verweis auf ein anderes Python, etwa deadsnakes unter `/usr/bin`, und die Zeile `[B2] Python-Quelle` nennt den aufgelösten Pfad. Compiler und -dev-Pakete installiert es nur für einen Bau und entfernt sie danach wieder.
  2. Gruender: auf der Windows-Seite `wsl --shutdown`; Claude Code als `coase-firma` installieren und anmelden (das Skript bereitet nur vor).
  3. Als `coase-firma`: `sh umzug/einrichten.sh teil2 --archiv <Archiv> --ziel <Probeordner> --git-name "<Name>" --git-email "<Adresse>"`. Holt das Gerüst aus dem Bündel im Archiv, ruft `spawn.py --aus-sicherung` ohne Netz (PyYAML aus Teil 1), setzt sofort `./firma stop` und prüft dann mit `./firma pruefen`, seit U16d bei jedem Lauf (auch beim zweiten; rot endet das Skript rot). `./firma` läuft direkt, nicht über `sh`. Name und Adresse kommen nur aus den Argumenten. Einen Dienst richtet das Skript nicht ein; die Schritte ab „Dienst und Takt“ bleiben von Hand und nach Wort von Gruender. Gemessen wird das Skript auf Main (OFFEN.md, U16a-F4).
- **Auf dem Mac.** Ist `takt_plist` in `laufzeit/konfiguration.json` gesetzt, den Schlüssel vor dem Sichern entfernen (sonst `scan_treffer`, siehe U15a). `./firma sichern` im Safe State. Das Archiv über einen ausdrücklich eingehängten Übergabeordner außerhalb von `COASE_HOME` nach Main bringen (`bootstrap/vorlagen/linux/README.md`, Schritt 1). Der Mac arbeitet danach weiter, nichts an ihm ändert sich.
- **Aufbauen auf Main.** `/usr/local/bin/python3 bootstrap/spawn.py <Probeordner> --aus-sicherung <Archiv> --git-name "<Name>" --git-email "<Adresse>"`, immer mit eigenem leerem `<Probeordner>`, nie ohne Ziel. **Direkt danach `./firma stop`** im Probeordner: Ein gesetztes STOP zieht nicht mit (`sicherung.LAUFZEIT_OHNE`). STOP bleibt bis zum Ende der Probe gesetzt; in der Probe läuft kein Agent (Agentensandbox erst mit U7bb, Entscheidung Gruender Frage 5).
- **Prüfen.** `./firma umgebung pruefen` und `./firma pruefen` im Probeordner.
- **Dienst und Takt.** Units nach `bootstrap/vorlagen/linux/README.md` für `<probebenutzer>` installieren, mit `{{FIRMA}}` = `<Probeordner>`, und mit `systemctl --user enable --now coaseai-takt.service coaseai-waechter.timer` starten. Unter STOP läuft der Takt leer; mindestens ein Durchgang ist erst vorbei, wenn `./firma waechter` grün ist. Dabei startet weder `claude` noch `bwrap` (Messung U16a-M2).
- **Einspielen.** `./firma einspielen --ref <Commit des Gerüsts> --mensch gruender` im eigenen Terminal; es endet mit genau einem Takt-Prozess und legt eine DB-Sicherung unter `laufzeit/db_sicherungen/` an (RS-04). **Annahme:** Ohne Zustimmung geht nur der Rückweg auf einen schon eingespielten Stand (`plattformen/einspielen.py`, Docstring Schritt 2); der Commit des Archivs ist so ein Stand. Gemessen in U16b.
- **Sichern und Wiederherstellen auf Main** (statt Rückspiel-Probe): In der Probe `./firma sichern`, das Archiv mit `spawn.py --aus-sicherung` in einen zweiten eigenen leeren Ordner auf Main einspielen, dort sofort `./firma stop`, dann `./firma pruefen`.
- **Ports.** Während der Schritte Dienst und Takt bis Sichern und Wiederherstellen `ss -ltnup` in der Instanz festhalten (Messung U16a-M1).
- **Ende und Abbruch.** Ist ein Schritt rot, endet die Probe dort; kein Schritt wird übersprungen oder wiederholt, bis der Befund in `plattformen/OFFEN.md` (Abschnitt U16a) steht. In jedem Fall am Ende `systemctl --user disable --now coaseai-takt.service coaseai-waechter.timer` für `<probebenutzer>`; Probeordner bleiben bis zur Auswertung, danach entfernen. Die Firma auf dem Mac bleibt unverändert. Ergebnis und Entscheidung gehen in den Eintrag von U16b.

## Testumgebung

Keine eigene Stufe. Wer etwas ausprobieren will, baut nach `README.md` in einem separaten Ordner neu auf (**Richtung Gruender**), ohne Zugriff auf die Laufzeit, Geld, Kunden oder die Secrets des laufenden Unternehmens. Das ist zugleich der Testlauf des Bootstrap.

## Gegenposition

- **Löschen und Datenschutz:** Ein Archiv enthält Protokolle, auch mit Daten von Kunden, sobald es sie gibt. Aufbewahrungsfristen und Löschpflichten sind mit dem Anwalt zu klären.
- **Agenten sind schnell, Safe State ist teuer:** Bei vielen laufenden Einheiten kann das Leerlaufen dauern. Wie oft gesichert wird, hängt daran.
- **Einzelner Rechner:** Solange alles lokal läuft, ist der Rechner selbst das größte Risiko. Eine Sicherung im Safe State verliert alles seit der letzten Sicherung.
