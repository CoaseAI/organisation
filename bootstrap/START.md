# Die Firma starten

Für Gruender. Mit einem Befehl entsteht in einem leeren Ordner eine lauffähige Firma. Du sprichst dort mit dem Stabs-Agenten. Es arbeitet nichts von allein, und außer Stab und Architekt läuft kein Agent, bis du ein Budget freigibst.

Alle Läufe hängen an deiner Subscription, auch diese Grundstruktur-Session. Ohne Usage-Credits kostet das kein zusätzliches Geld, die Grenze ist dein Kontingent. Die USD- und Euro-Beträge der Firma sind Rechengrößen zum Listenpreis.

## Vorbereitung

Einmal auf dem Rechner:

- Python 3.12 oder 3.14, Git und Claude Code. In Claude Code bist du angemeldet, die Firma liest oder kopiert deine Anmeldung nie.
- Das Repo `organisation` und daneben `coaseAI`, beide in `<Arbeitsordner>/`.
- Was in die Firma soll, ist committet und auf `main`. Der Aufbau nimmt `main`, auch wenn ein Repo gerade auf einem anderen Zweig steht. Offene Pull Requests sind also nicht dabei.

Beim Aufbau braucht der Rechner einmal Internet, für PyYAML.

## Aufbauen

```
cd <Arbeitsordner>/organisation
git checkout main && git pull
python3 bootstrap/spawn.py <Arbeitsordner>/firma --git-name "<dein Name>" --git-email "<deine private Adresse>" --austausch-remote <URL deines Austausch-Repos>
```

Der Zielordner muss leer sein oder fehlen, sonst verweigert der Befehl. Name und Adresse gelten nur in den Repos der Firma, deine globale Git-Einstellung bleibt unberührt. Wenn du einen Stand festlegen willst: `--ref <Tag oder Branch>`. Ohne `--austausch-remote` bleibt der Austausch dateibasiert, nachtragen kannst du ihn mit `./firma austausch verbinden <Adresse>`.

Am Ende steht `DECIDED Firma steht`. Steht dort `REFUSED`, sagt die Zeile warum. Es läuft dann noch kein Agent.

## Erster Start

```
cd <Arbeitsordner>/firma
./firma stab
```

Seit 0.14.0 startest du die Session immer so (oder mit `./firma architekt`), nie mit bloßem `claude`: Nur dann hat sie eine Identität. Ohne sie sperrt der Guard jedes Werkzeug (`identitaet_fehlt`), und die Plattformen antworten nicht. Beim ersten Start fragt Claude Code, ob du dem Ordner vertraust. Vorausgewählt ist „No, exit“: Wähle mit der Pfeiltaste „Yes, I trust this folder“. Der Dialog nennt die 18 Berechtigungen aus `internes Dokument`, das sind nur lesende Befehle und die Plattformen der Firma. Unten steht dann `@stabs-agent` und „manual mode“: Die Session fragt dich, bevor sie etwas Weiteres ausführt, zum Beispiel einen Lauf.

Du sprichst jetzt mit dem Stabs-Agenten. Dein erster Prompt:

```
/initialisierung
```

Er führt dich Schritt für Schritt durch: den Rahmen, in dem er entscheiden darf, Kosten und Budget, die ersten Unternehmensziele als User Story mit Abnahmekriterien, den ersten Takt. Weitere Ziele später mit `/unternehmensziel`.

## Entscheiden

Der Stabs-Agent fragt nur an. Entschieden wird in einem **zweiten Terminal**, nicht in der Session:

```
cd <Arbeitsordner>/firma
./firma freigabe
./firma freigabe erteilen <Kennung> --mensch gruender
./firma freigabe ablehnen <Kennung> --mensch gruender
```

Das Sparring entscheidet genauso mit `--mensch sparring`. Bei Uneinigkeit zählt deine Entscheidung. Schweigen ist keine Zustimmung, eine Anfrage läuft nie von selbst ab.

**Außenschritte** (Eintrag 052): Was Netz, Docker oder dein Konto braucht (Podcast, SEO-Daten, Review von außen, Docker-Probe), legen Agenten als Außenschritt an; das Paket liegt dann unter `laufzeit/aussen/<AS-n>/paket/`, und die Story wartet. Du siehst sie mit `./firma aussen liste` und `./firma aussen zeigen AS-1`, führst sie außerhalb aus und schließt mit `./firma aussen abschliessen AS-1 --datei <Datei> --notiz "…" --mensch gruender` ab (höchstens fünf Dateien, 40 MiB, ohne Pfade deines Rechners und ohne Schlüssel, sonst `ergebnis_scan`: bereinigen, erneut abschließen). Beginnen (`./firma aussen beginnen AS-1`) und Abschließen du, das Sparring kann nur ablehnen (`./firma aussen ablehnen AS-1 --grund "…" --mensch sparring`). Die Arten werkzeug, messung, review und probe kann auch der Architekt beginnen, abschließen und ablehnen (Mandat 0.5, Eintrag 058), nie bei Merge, Go, Budget oder einer Veröffentlichung und nie eine Messung, die du messen sollst; du bekommst täglich ein Protokoll seiner Bedienungen im Eingang. Eine Messung ist erst messbar, wenn alles darunter am Ende ist (`./firma aussen zeigen` sagt „Messbar“); vorher verweigert das Abschließen (`noch_nicht_messbar`), beginnen und ablehnen gehen. An eine Messung, die die Plattform anlegt, erinnert der Takt erst dann. Ein Außenschritt veröffentlicht nichts, und einer anderer Art mit Paket ist kein Go. **Go** (0.13.0, Eintrag 059): Was nach außen geht, legt der T-PO, E-PO oder Stab als Außenschritt der Art go mit Paket an; legt ihn der Stab an, prüft er ihn nicht. `./firma aussen beginnen AS-1 --mensch gruender` ist dein Go für genau dessen Prüfsumme; ändert sich das Paket, gilt es nicht mehr. `./firma aussen widerrufen AS-1 --grund "…" --mensch gruender` nimmt es zurück. `./firma aussen ablegen AS-1 --mensch gruender` legt das Paket samt `go.json` am Ablageort ab, einem Ordner außerhalb der Firma, den du einmal als `ablage_go` in `<firma>/laufzeit/konfiguration.json` einträgst (etwa den Sync-Ordner des Browser-Arbeitsplatzes); dort vor dem Übertragen die sha256 aus `go.json` prüfen, danach abschließen. Das Paket stammt aus dem Arbeitsbaum einer Story des Bezugs oder aus einem Produkt seiner Teams; aus dem Produkt organisation und für die Einheit O gibt es keinen go-Schritt, auch nicht von dir. **Go vorab** (deine Wahl vom 13.11.: „Je Planung, nach Prüfung“): Du setzt es mit der Planfreigabe je Planung, ohne Vorbedingung: `./firma planung go-vorab PL-1 --grund "…" --mensch gruender`. Es gibt nichts frei. Danach prüft der Stab je go-Schritt dieser Planung den Inhalt genau dieses Pakets und beginnt ihn dann, gebunden an die Prüfsumme; der Takt weckt ihn dafür (Rollenschnitt 0.14.0). Einen go-Schritt, den der Stab selbst angelegt hat, prüft er nie, auch keinen mit derselben Prüfsumme; dort gibst du das Go. Ändert sich das Paket vorher, weckt der Takt ihn nicht, und ihr bekommt beide eine Nachricht. Bei einem Befund beginnt er nicht, und du bekommst eine Nachricht und entscheidest selbst. Jeder neue go-Schritt schickt dir eine Nachricht, und du kannst das Go auch selbst geben. Ablegen, Abschließen und Widerruf bleiben bei dir; zurück mit `./firma planung go-vorab-widerrufen PL-1 --mensch gruender`, dann gilt jedes Go daraus nicht mehr. Es betrifft nur go-Schritte dieser Planung, nie Merge, Budget oder Ziele. Verwirfst du einen Eintrag, gilt an ihm und seinen Nachfahren kein Go mehr.

## Was du siehst

| Befehl | Zeigt |
|---|---|
| `/lage` in der Session, `./firma lage` im Terminal | was ansteht, was läuft, was verweigert wurde |
| `/montagsvorlage` | die Vorlage für Montag |
| `./firma status` | Kurzstand |
| `./firma dashboard` | Dashboards in `laufzeit/dashboards/` |
| `./firma architekt` | das Gespräch über die Organisation statt über den Inhalt; ohne Session: `./firma lauf architekt --auftrag "…" --weg gruender --mensch gruender` |

## Planen und umsetzen

Nach der Zielfreigabe startest du die Planung im eigenen Terminal, mit zwei bis vier Etappen (Eintrag 038): `./firma planung starten --etappen 3 --mensch gruender`, den Stand zeigt `./firma planung zeigen PL-1`. Danach weckt `./firma takt --einmal` (ein Durchgang) oder der Dauerlauf (als LaunchAgent, siehe „Anhalten“) der Reihe nach: jeden E-PO (Features je Etappe und Team, Abhängigkeiten, „nicht betroffen“), die T-PO (Stories, bis zu vier Sprints je Etappe, Schätzrunde mit T-AM und T-UT), dann den Stab mit der Vorlage, die die Plattform rechnet. Der Stab beantragt die Freigabe. Erteilst du sie, beginnt die Umsetzung Etappe für Etappe, je Team Sprint für Sprint. Ablehnen mit `--grund` ist ein Impuls mit einer Art (Eintrag 046): `./firma freigabe ablehnen <Kennung> --grund "…" --impuls schnitt --mensch gruender` lässt die Ziele freigegeben, die Einheiten planen sofort neu; mit `--impuls ziele` (Standard) gehen die Ziele zurück auf Entwurf, neu geplant wird nach ihrer neuen Freigabe. Der Dialog von `./firma freigabe` fragt bei einer Planung nach der Art. Vor dem Antrag geht dasselbe mit `./firma planung impuls PL-1 --grund "…" --art schnitt --mensch gruender`. Jede Einheit und jedes Team beantwortet den Impuls, bevor sie fertig melden; Grund und Antworten zeigen `./firma planung zeigen PL-1` und beim nächsten Antrag `./firma freigabe`. Ein einzelnes Ziel nimmst du mit `./firma planung entfernen PL-1 --ziel Z-2` heraus. Ein Ziel nimmst du selbst ab: `./firma ziel abnehmen <Kennung> --mensch gruender`. Ist eine Planung abgeschlossen und ein Ziel darin nicht abgenommen („Offen nach Planung“ in `./firma status`), planst du es mit `./firma ziel nachplanen <Kennung> --grund "…" --mensch gruender` nach und startest danach eine neue Planung (0.13.0); das Sparring kann das auch (`--mensch sparring`). Ein Ziel, Epic, Feature oder eine Story verwirfst du oder das Sparring: `./firma verwerfen <Kennung> --grund "…" --mensch gruender` (oder `--mensch sparring`). Offene Nachfahren werden mit verworfen, Abgenommenes bleibt, Kosten bleiben gebucht, gelöscht wird nichts (Eintrag 048). Nachrichten an dich zeigt `./firma eingang`. Für Prüfläufe mit `pytest` oder `ruff` baust du einmal die Prüfumgebung: `./firma pruefumgebung bauen --mensch gruender` (lädt von PyPI, nach jedem Umzug neu). Die Pflichtprüfungen von coaseAI laufen mit Python 3.12 und 3.14 wie die Matrix seiner CI: `./firma pruefumgebung bauen --python 3.12 --mensch gruender` und `./firma pruefumgebung bauen --python 3.14 --mensch gruender` (Einträge 042 und 044).

Mit der Abnahme einer Story spult die Plattform den Hauptzweig des Produkts in `produkte/<produkt>` auf ihren Commit vor; die nächste Story baut darauf auf (Eintrag 040). Nach GitHub bringst du ihn selbst, mit PR und Eintrag in `ops/decisions/`. Eine Story von vor 0.6.0 spulst du mit `./firma produkt integrieren S-3 --mensch gruender` nach. Für den Weg nach GitHub schreibt `./firma produkt uebernahme Z-3 --mensch gruender` ein Übernahmepaket nach `laufzeit/uebernahme/Z-3/`: Patch, Prüfungen und einen Entwurf für `ops/decisions/` (Eintrag 042). Den Befehl zum Holen aus seinem README führst du im Firmenordner aus: `$PWD` setzt die Shell ein (nicht cmd.exe), `<Klon von …>` ist dein Klon des Produkts. Der Gesamtdiff ist bereinigt und nur zum Lesen, maßgeblich ist das Bundle (Eintrag 046). Ändert eine Story Pfade mit Pflicht-Review (`model/platforms.yaml`, `fachreviews`), prüft vor dem T-AM ein Teammitglied mit der Fähigkeit, etwa `security_review`; fehlt so jemand, meldet der Takt das dem E-PO. Gespräche mit `./firma stab` bucht die Plattform nach dem Ende aus der Statuszeile.

Teams und Produkte, die nur in deiner Firma leben (Eintrag 049): Ein Team mit eigenem T-PO und T-AM gründest du mit `./firma team anlegen <Team> --einheit <Einheit> --zweck "…" --mandat "…" --rolle "<Rolle>|<fähigkeit>,<fähigkeit>|commit" --rolle "<Rolle>|<fähigkeit>|text" --mensch gruender` (Kennung: Einheit und Ziffer; `commit` heißt, die Rolle committet und hat eine Shell, `text` nicht). Je offene Rolle stellst du mit `./firma team einstellen <agent> --team <Team> --rolle <Rolle> --zweck "…" --mandat "…" --faehigkeit <fähigkeit> --mensch gruender` ein; das Tandem der Einheit kann beides auch selbst, im Budget Weiterentwicklung. Fehlt später eine Rolle oder dem T-AM eine Fähigkeit, ergänzt du das Team mit `./firma team ergaenzen <Team> --rolle "…" --mensch gruender` oder `--am-faehigkeit <fähigkeit>`; die Meldung des Takts nennt den passenden Weg. Ein Produkt ohne Remote legst du mit `./firma produkt anlegen <produkt> --mensch gruender` an; seine Pflichtprüfungen und Fachreviews setzt `./firma produkt regeln <produkt> --pruefung <id> --fachreview "<id>|<fähigkeit>|<pfad>,<pfad>" --mensch gruender`, nie `model/platforms.yaml`. Was du dort nicht angibst, bleibt; leeren mit `--keine-pruefung` oder `--kein-fachreview`. Eine Regel, die ein Kriterium einer laufenden Story nennt, entfernst du erst, wenn die Story am Ende ist. Das Produkt liegt nur auf diesem Rechner und in `./firma sichern`, ein Übernahmepaket gibt es dafür nicht. Was ein Webauftritt braucht, Rollen und Regeln, steht im Gerüst unter `playbooks/webauftritt.md`; das konkrete Team und das Produkt gehören in deine Firma. Die Einheit O mit Team O1 kommt mit dem Gerüst (Eintrag 052); ihr Produkt `organisation` legst du nach dem Update einmal an, als Kopie des laufenden Gerüsts ohne Remote: `./firma produkt anlegen organisation --aus-geruest --mensch gruender`. Nach jedem Update holst du den Stand mit `./firma produkt abgleichen organisation --mensch gruender`; eine Story von O1 führt ihn zusammen. Seine Pflichtprüfung braucht PyYAML in der Prüfumgebung, also danach `./firma pruefumgebung bauen --mensch gruender`. Ohne Budget für O wartet jede Planung auf den E-PO von O: Der Stab beantragt es (Art budget, Einheit O), du erteilst.

Wer dreimal geweckt wird, ohne dass sich etwas ändert, wird nicht weiter geweckt. Eine Story, die vier gezählte Runden zurückkam, vergibt der Takt nicht mehr, und auch ein Lauf von Hand zieht sie nicht mehr (`angehalten`); haben alle fähigen T-UT eine Story zurückgegeben, vergibt er sie ebenfalls nicht weiter. Der Fall geht an den Stabs-Agenten und den T-PO und steht in `./firma status`. Der T-PO setzt mit `fortsetzen` und einer eigenen Entscheidung fort, die die Story nennt, wegen Rundengrenze oder ohne Wirkung höchstens zweimal je Story; danach du: `./firma story fortsetzen S-17 --grund "…" --mensch gruender`, der Grund ist dein Hinweis an den nächsten T-UT (Eintrag 046). Fehlt Budget, steht das ebenfalls dort. Meldet ein Lauf, dass dein Kontingent erschöpft ist, startet 30 Minuten lang nichts mehr. `./firma start` hebt das auf und lässt den Takt alles wieder versuchen, die Rundengrenze einer Story aber nicht. Scheitern Läufe nacheinander an derselben Ursache, zieht der Takt die **Notbremse**: zweimal an der Anmeldung (401, 403), dreimal am Kontingent (auch über die Pausen hinweg) oder fünfmal an einem Serverfehler der API. Dann startet er nichts mehr, du und der Stabs-Agent bekommt je eine Nachricht, `./firma status` zeigt sie in einer Zeile, und der Dauerlauf wartet leer. Behebe die Ursache (etwa die Anmeldung mit `claude` im Terminal), dann hebt `./firma start` die Notbremse auf. Solche Läufe zählen nicht als Weckversuch; Fehler in der Sache (etwa max turns oder Budget des Laufs) zählen weiter.

## Was es dein Kontingent kostet

Gemessen am 2026-11-01 zum Listenpreis: Ein ganzer Durchlauf einer kleinen Story (Ziel, Feature, Story, Umsetzung, zwei Prüfungen, zwei Abnahmen, 11 Läufe) kostet mit Haiku für alle 2,5 bis 4 Cent. Ein Schritt mit Sonnet kostet etwa das Zwanzigfache, mit Opus das Vierzigfache. Im Modell tragen Stab, Architekt, Einheiten-Tandems, Autoren und Prüfzelle Opus, die Teams Sonnet. *Schätzung daraus, nicht gemessen:* etwa 0,70 USD für denselben Durchlauf. Deine eigene Session mit dem Stabs-Agenten (`./firma stab`) bucht die Plattform nach dem Ende aus der Statuszeile, wie die mit dem Architekten; auch sie zählt auf dein Kontingent. Zum Ausprobieren: `COASE_MODELL_ERSATZ=claude-haiku-5-5 ./firma takt --einmal` lässt alle Läufe dieses Aufrufs mit Haiku arbeiten.

## Anhalten

```
./firma stop
```

Aus der Session des Architekten mit `--als architekt` und einer Grundlage (`plattformen/SCHNITTSTELLEN.md`, „Der eigene Weg des Architekten“); in deinem Terminal wie bisher. Das beendet laufende Agenten und lässt keine neuen zu. Weiter geht es mit `./firma start`. **Der Takt als LaunchAgent** (macOS, Label `de.coaseai.firma.takt`): Dauerhaft läuft er unter launchd, nicht im Terminal. Kopiere `geruest/bootstrap/vorlagen/de.coaseai.firma.takt.plist` nach `~/Library/LaunchAgents/` und ersetze `{{FIRMA}}` (dein Firmenordner), `{{CLAUDE_BIN_DIR}}` (Ausgabe von `dirname "$(command -v claude)"`, er steht unter `EnvironmentVariables` vorn im `PATH`, daneben `PYTHONUNBUFFERED=1`) und `{{HOME}}` durch absolute Pfade, launchd kennt kein `~`. Lege den Ordner des Logs vorher an: `mkdir -p ~/Library/Logs/coaseai`; das Log `~/Library/Logs/coaseai/takt.log` hat eine Zeile je Durchgang. Starten: `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/de.coaseai.firma.takt.plist`, anhalten: `launchctl bootout gui/$(id -u)/de.coaseai.firma.takt` (der Takt beendet dann die Agentenläufe, die gerade arbeiten, und bucht sie; was danach noch läuft, beendet launchd nach einer Minute hart). `KeepAlive` mit `SuccessfulExit` false startet ihn nur nach einem Ende mit Fehler neu, nicht nach Exit 0. Starte daneben kein `./firma takt --dauer`: Ein zweiter Dauerlauf verweigert `takt_dauer_laeuft`, solange der erste lebt (nach einem Absturz höchstens fünf Minuten). Bei `./firma stop` und bei der Notbremse läuft der Dienst leer weiter; nach der Notbremse geht es mit `./firma start` weiter. **Der Wächter** (Label `de.coaseai.firma.waechter`): ein eigener LaunchAgent neben dem Takt. Er ruft alle fünf Minuten `./firma waechter` auf und meldet an dich, wenn Is-alive seit mehr als `herzschlag_max_min` (`plattformen/is_alive.json`) keinen Durchgang abgeschlossen hat; stehende Stories würden dann weder geweckt noch eskaliert. Kopiere `geruest/bootstrap/vorlagen/de.coaseai.firma.waechter.plist` nach `~/Library/LaunchAgents/`, ersetze `{{FIRMA}}` und `{{HOME}}` und starte ihn mit `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/de.coaseai.firma.waechter.plist`. Das Log ist `~/Library/Logs/coaseai/waechter.log`. Vor `./firma update` stoppst du auch ihn: `launchctl bootout gui/$(id -u)/de.coaseai.firma.waechter`. **Unter Linux/WSL** ersetzen systemd-User-Units die LaunchAgents: Vorlagen und Anleitung in `geruest/bootstrap/vorlagen/linux/` (`README.md`, U9a). Damit die Firma unter WSL ohne offenes Fenster weiterläuft, richtest du im eigenen Terminal den Halter im Windows-Taskplaner und den Wächter-Timer ein und entfernst sie dort auch wieder: `geruest/operator/werkzeuge/wsl/README.md` (U7c).

## Sichern

```
./firma sichern
```

Aus der Session des Architekten mit `--als architekt`. Die Firma hält an, prüft, dass nichts mehr arbeitet, und legt ein Archiv unter `sicherung/` ab: Laufzeitdaten, Postfach und alle Repos. Keine Anmeldungen, kein Git-Name. Danach arbeitet sie weiter. Das Archiv ist nicht verschlüsselt und enthält Protokolle, also behandle es vertraulich und lege eine Kopie außerhalb des Rechners ab. Nicht im Archiv ist `werkstatt/`: Was dort nicht committet ist, geht beim Umzug verloren, das gilt auch für Dateien von Text-Agenten. Ein Vorschlag des Architekten überlebt erst durch den Push, dann liegt er bei der Quelle des Gerüsts. Verweigert `./firma sichern` mit `scan_treffer` unter `laufzeit/uebernahme/`, stammt das Paket von vor 0.8.0: Erzeuge es neu oder entferne es (Eintrag 046). **Aktualisieren** (`./firma update`), in dieser Reihenfolge: erst offene Sessions beenden (`./firma stab`, `./firma architekt`), dann den Takt-Dienst stoppen: `launchctl bootout gui/$(id -u)/de.coaseai.firma.takt`. Dann `./firma sichern`, `./firma update --ref main --mensch gruender` und `./firma pruefen`. Danach den Dienst neu laden: `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/de.coaseai.firma.takt.plist`. Warum: Ein Takt oder eine Session mit altem Code liefe sonst weiter, hielte neue Sperren nicht ein (etwa die Zielsperre seit 0.13.0), setzte die Version der Datenbank zurück und schriebe beim Schritt von 0.13.0 Zeilen der alten Fassung hinter die Grenze; dann bliebe `./firma pruefen` rot. Ab 0.14.0 verweigert `./firma update` mit `update_offene_sitzung`, solange eine Session offen ist oder der Takt läuft, und nennt diesen Weg; beim Schritt von 0.13.0 läuft noch das alte Update, das nicht prüft. Der Dienst startet nach einem Ende mit Exit 0 nicht von selbst neu (`KeepAlive` mit `SuccessfulExit` false). Seit 0.14.0 gilt ein Befehl mit `--mensch` nur aus deinem eigenen Terminal: Die Eingabe ist ein Terminal, und der Befehl läuft nicht unter einer Claude-Session. Aus einer Session heraus wird er verweigert (`nur_mensch_im_eigenen_terminal`), auch mit bereinigter Umgebung. Die Nachweiskette hält seitdem je Zeile fest, wer für wen wie gehandelt hat; alte Zeilen bleiben unverändert.

## Umziehen

Auf dem neuen Rechner: Claude Code und GitHub anmelden, `organisation` klonen, Archiv herüberkopieren, dann:

```
cd <Arbeitsordner>/organisation
python3 bootstrap/spawn.py <Arbeitsordner>/firma --aus-sicherung <Archiv> --git-name "<dein Name>" --git-email "<deine private Adresse>"
```

Der Befehl prüft Prüfsummen und Nachweiskette, erzeugt alle Einstellungen für den neuen Rechner neu und startet keinen Agenten. Ist etwas verfälscht, verweigert er. Das Gerüst kommt in dem Stand aus dem Archiv zurück; `--geruest <URL>` trägt zusätzlich die Quelle für spätere Updates ein. Probe das vor dem echten Umzug einmal in einem zweiten Ordner. Gib für die Probe immer einen eigenen Zielordner an. Ohne Ziel schreibt spawn nach `[entfernt]`, also an den Ort der echten Firma. Was mitzieht und was nicht, steht in `repo-inhalt-und-sicherung.md` („U15a“). Bekannte Lücken beim Umzug stehen in `plattformen/OFFEN.md`, unter anderem: Ergebnisse von Text-Agenten in `werkstatt/` kommen nicht mit, und ein gesetztes STOP auch nicht. Die Sandbox ist nur auf macOS erprobt, auf Linux braucht Claude Code dafür `bubblewrap` und `socat`, Windows ist ungetestet. **Vom Mac auf Main (WSL):** Ablauf, Voraussetzungen und Abschalten des Mac ohne Rückweg stehen in `geruest/bootstrap/vorlagen/linux/README.md`, Abschnitt 7 (U17). **Probeumzug nach Main (WSL):** Tor, Schritte und Abbruch stehen in `repo-inhalt-und-sicherung.md` („U16a“); durchgeführt wird er erst nach deiner Entscheidung.

## Von außen mitlesen

Die Grundstruktur-Session in `organisation` schaut so hinein, nur lesend (`./firma bericht` aus der Session des Architekten mit `--als architekt`):

```
cd <Arbeitsordner>/firma && ./firma bericht
python3 <Arbeitsordner>/organisation/operator/beobachten.py <Arbeitsordner>/firma
```

Mit `--liste` nur die Dateinamen. Gezeigt wird der Bericht und `postfach/an-grundstruktur/`, keine Arbeitsergebnisse.

Zurück geht es als Markdown-Datei in `postfach/von-grundstruktur/`. Das ist ein Impuls, kein Auftrag: In der Session zeigt `/impuls` ihn dir, und du oder das Sparring entscheiden, was daraus wird. Umgekehrt schreiben Stab, Architekt und Führung mit dem Werkzeug `brief_an_grundstruktur` nach `postfach/an-grundstruktur/`, wenn an der Grundstruktur etwas nicht passt.

Läuft die Grundstruktur-Session auf einem anderen Rechner, ist das private Repo `coaseAI_firma-austausch` der Weg: `./firma bericht`, `./firma austausch senden` und `./firma austausch holen` (aus der Session des Architekten mit `--als architekt`), drüben liest `beobachten.py` den lokalen Klon.

## Wenn du mit dem Architekten arbeitest

`./firma architekt` startet die Session. Ohne Session beauftragst du ihn mit `./firma lauf architekt --auftrag "…" --weg gruender --mensch gruender`. Über den Stab: Er stellt deinen Auftrag als Freigabe der Art `architekt` vor, du erteilst sie mit `./firma freigabe erteilen A-n --mensch gruender`. Die Erteilung schickt dem Stab eine Nachricht; in seinem vom Takt geweckten Lauf startet er dann höchstens drei Läufe mit `--weg stab --referenz A-n`. Aus der Hauptsession, in der du mit dem Stab sprichst, geht das nicht; für einen sofortigen Start nimmst du im eigenen Terminal `--weg gruender`. Den Architekten selbst weckt der Takt nie. Er ändert `geruest/` nie direkt: `vorschlag_arbeitsbaum` legt einen eigenen Klon unter `werkstatt/architekt/` an, dort arbeitet er auf einem Zweig `vorschlag/<thema>`. Vor dem Push fragt die Session dich, den Merge machst du. Versionen aus dem Produkt `organisation` stimmt er mit `zustimmen` zu, erst wenn alle Testsuiten für genau diesen Commit grün sind (der Takt führt sie in der Sandbox aus, `./firma status` zeigt offene, `./firma zustimmungen` zeigt Zustimmungen, Regeln und Läufe je Version, `./firma messlaeufe` die Messungen von O1); liegt eine außerhalb des Rahmens, zeigt `./firma freigabe` einen Antrag der Art `organisation` mit Regeln und Pfaden, erteilen kannst nur du. Eine Zustimmung ändert die laufende Firma noch nicht, die Übernahme kommt später. Kommst du dort nicht weiter, sag es hier in der Grundstruktur-Session.
