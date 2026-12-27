# Firma gründen

Anleitung für jemanden, der nur das Paket hat. Sie führt vom leeren Verzeichnis bis zum Start des Beispielziels. `<Version>` ist die Version des Stands; sie steht in `<paket>/model/organisation.yaml` und im Namen des Archivs (Blueprint: `templates/blueprint-v0.2/`). Keine andere Firma und kein Pfad außerhalb des Pakets ist nötig.

## 1. Voraussetzungen

- Python 3.12 oder 3.14, Git, Claude Code (du bist darin angemeldet; die Firma liest oder kopiert deine Anmeldung nie).
- Internet beim Aufbau, einmal, für PyYAML 6.0.3 (`pip` im neuen venv, Quelle PyPI). Dieser Abruf ist erlaubt; Abbruchregel A5 der Prüferanleitung gilt dafür nicht. Ohne Netz: `firma_gruenden.py` mit `--ohne-venv` und einem Python, das PyYAML schon hat (`python3 -c "import yaml"` zeigt es). Dasselbe gilt für pytest und ruff in §4.
- Der Bootstrap legt kurzlebige Arbeitsordner im Temp-Verzeichnis des Systems an (`TMPDIR`); Git und pip lesen dabei deine globale Konfiguration und deinen Cache. Das ist erwartet. Das Zugriffsprotokoll erfasst nur den Pfad der laufenden Firma.
- Ein Ordner für das Paket und ein **leerer** Ordner für die Firma, beide außerhalb von Pfaden anderer Firmen.
- Git-Name und -Adresse für die neue Firma. Sie gelten nur in deren Repos.

## 2. Paket prüfen und entpacken

1. Prüfsumme des Archivs `coaseai-org-paket-v<Version>.tar.gz` mit der Datei `coaseai-org-paket-v<Version>.tar.gz.sha256` neben dem Archiv vergleichen (`sha256sum -c` oder `shasum -a 256 -c`). Weicht sie ab: abbrechen.
2. Das Archiv in einen eigenen leeren Ordner entpacken. Der Wurzelordner im Archiv heißt `coaseai-paket`; dieser entpackte Ordner ist überall `<paket>`.
3. Optional: `python3 <paket>/paket/pfadlisten_pruefen.py <paket>` meldet `Treffer gesamt: 0`.

## 3. Firma anlegen (Bootstrap)

```
python3 <paket>/paket/firma_gruenden.py <firma> --git-name "<Name>" --git-email "<Adresse>" --protokoll <firma>.protokoll
```

- `<firma>` fehlt oder ist leer, sonst `REFUSED ziel_nicht_leer`.
- `--gesperrt <Pfad>` ist freiwillig: der Pfad einer anderen Firma auf diesem Rechner, die der Bootstrap nie anfassen darf (mehrfach möglich). Ohne Angabe wird nicht gesucht.
- Nach gelungener Gründung steht in `<firma>/laufzeit/gruendung.json` die Herkunft (`quelle`: `paket`, dazu `version`). Die Produkte der Firma, aus der das Paket stammt, sind nicht enthalten.
- Das Ergebnis nennt `zugriffe`, `dienste`, `globale_konfig` (je Soll 0; Messmethode: `paket/zugriffsprotokoll-und-messmethode.md`) und am Ende `DECIDED Firma steht`. Bei `REFUSED` nennt die Zeile den Grund; dann läuft kein Agent.
- Der Bootstrap legt ein Beispielprodukt `beispiel` an (leeres Repo mit `README.md`) und richtet keinen Dienst und keinen Job ein.

## 4. Prüfumgebung bauen

Vor dem ersten Lauf, einmal, in einem gewöhnlichen Shell-Fenster in `<firma>` (nicht in einer Claude-Session):

```
./firma pruefumgebung bauen --mensch gruender
```

`--mensch` nimmt nur `gruender` oder `sparring`. Die Prüfumgebung braucht Python 3.12 oder 3.14: `python3` unter `/usr/local/bin` oder `/usr/bin` muss eine dieser Versionen sein (Ubuntu 24.04 bringt 3.12 mit). Der Befehl wählt die passenden Prüfsummen selbst. Sonst verweigert der Befehl vor dem Bau mit `python_falsche_version` und nennt die gefundene und die verlangte Version.

Das lädt pytest und ruff von PyPI (Internet nötig, nach jedem Umzug der Firma neu). `./firma pruefumgebung zeigen` meldet, ob sie bereit ist. Ohne sie bleiben Prüfläufe aus.

## 5. Erster Start ohne Session und ohne Vertrauensdialog

Der Weg braucht keine interaktive Claude-Session und damit weder die Vertrauensfrage „Yes, I trust this folder“ noch den Dialog `/initialisierung`. Alles läuft als Befehl in einem gewöhnlichen Shell-Fenster in `<firma>`, das die Plattform als dein eigenes Terminal erkennt (ohne Claude in der Prozesskette):

**Zuerst, nur unter Linux und WSL: Sandbox messen.** Vor dem ersten Lauf, also vor dem ersten Stabslauf, führst du als Gründer in deinem eigenen Terminal in `<firma>` aus:

```
./firma sandbox messen --mensch gruender
```

- Ohne diesen Nachweis verweigert die Plattform unter Linux und WSL jeden Start eines Agenten (`agentensandbox_fehlt`).
- Voraussetzungen: `bwrap` unter `/usr/bin/bwrap`, dazu `socat` und `claude` auf dem `PATH`.
- Die Messung startet Claude einmal und verbraucht etwas Kontingent (höchstens 0,50 USD, Topf `steuerung`).
- Ist ein Punkt offen oder nicht gemessen, meldet die Plattform `sandbox_nicht_nachgewiesen`; dann gibt es keinen Nachweis und keinen Start. Ein früherer Nachweis ist mit dem neuen Versuch verworfen.
- Nach einem Update von Claude Code ist die Messung neu fällig.

**Danach:**

- **Erster Start des Stabs:** `./firma lauf stabs-agent --auftrag "<Auftrag>"`. Der Lauf ist nicht interaktiv (`claude -p`, Modus `dontAsk`) und fragt nie nach Ordnervertrauen. Vor einem Budget startet nur der Topf `steuerung`; andere Läufe verweigert die Plattform mit `REFUSED budget`.
- **Wer die Session doch will:** `./firma stab` fragt einmal nach dem Ordnervertrauen; „Yes, I trust this folder“ ist nicht vorausgewählt (vorausgewählt ist „No, exit“).
- **Freigaben:** Erteilen und Ablehnen sind Befehle, kein Dialog: `./firma freigabe liste`, `./firma freigabe erteilen <Kennung> --mensch gruender`. Der Gründer entscheidet nur im eigenen Shell-Fenster; ein Agent, ein Lauf oder eine Claude-Session kann es nicht (`REFUSED nur_mensch_im_eigenen_terminal`). Schweigen ist keine Zustimmung.

**Grenze: Freigaben nur im eigenen Shell-Fenster.** Erteilen, Ablehnen, Budget, Planungsstart, der Bau der Prüfumgebung (§4, `./firma pruefumgebung bauen`) und der erste Stabslauf (`./firma lauf stabs-agent`, ohne Terminal `REFUSED start_nicht_erlaubt` mit `aufrufer cli`, ohne Hinweis auf das fehlende Terminal) nimmt die Plattform nur aus dem eigenen Shell-Fenster des Menschen an. Hast du gar kein Shell-Fenster am Rechner (reiner Chat, Fernsteuerung ohne Terminal), trägt dieser Weg nicht: Die Plattform verweigert diese Schritte dann by design. Das ist ein Mangel für die Grundstruktur, kein Anlass, die Plattform zu umgehen (`internes Dokument`, M-12; M-05 bis M-11 sind mit dieser Anleitung behoben).

Wortlaut je Schritt (Befehl, Meldung der Plattform, Exit 1). Meldet die Plattform `nur_mensch_im_eigenen_terminal`, nennt `fehlt` den Grund: `stdin_kein_terminal`, `kein_steuerndes_terminal`, `claude_in_elternkette` oder `umgebung:COASE_RUN`, `umgebung:COASE_SITZUNG`, `umgebung:CLAUDECODE` (in einer Claude-Umgebung ist das der wahrscheinliche Wortlaut); erkennt die Plattform eine Agentenumgebung, kann `fehlt` auch ganz fehlen.

| Befehl | Meldung |
|---|---|
| `./firma pruefumgebung bauen --mensch gruender` | `REFUSED nur_mensch_im_eigenen_terminal` mit `fehlt` |
| `./firma sandbox messen --mensch gruender` | `REFUSED nur_gruender_terminal` mit `weg` (`agent`, `sitzung` oder `kein_terminal`) |
| `./firma lauf stabs-agent --auftrag …` | `REFUSED start_nicht_erlaubt`, danach `RESULT {"aufrufer": "cli", "grund": "start_nicht_erlaubt", "status": "REFUSED"}` |
| `./firma freigabe erteilen <Kennung> --mensch gruender` und `./firma freigabe ablehnen <Kennung> --mensch gruender` | `REFUSED nur_mensch_im_eigenen_terminal` mit `fehlt` |
| `./firma plan einheit …`, `./firma plan ziel …`, `./firma planung starten --etappen 2 --mensch gruender` | `REFUSED nur_mensch_im_eigenen_terminal` mit `fehlt` |
| `./firma ziel abnehmen <Z-n> --mensch gruender` | `REFUSED nur_mensch_im_eigenen_terminal` mit `{"fehlt": "stdin_kein_terminal"}` (gemessen ohne Terminal, Exit 1) |

## 6. Beispielziel starten

Reihenfolge, jeder Befehl in `<firma>`:

1. **Ziel anlegen lassen:** `./firma lauf stabs-agent --auftrag "Lege das Ziel aus paket/beispielziel.md an (Ziel, drei Kriterien) und stelle es mit freigabe_anfragen art ziel zur Freigabe."` Erteile die Anfrage: `./firma freigabe erteilen <Kennung> --mensch gruender`.
2. **Budget der Einheiten setzen, Topf `betrieb`** (nicht `weiterentwicklung`; der gilt nur für Arbeit am Gerüst und an der Organisation): für jede Einheit aus `./firma lage` und für die Prüfzelle, zum Beispiel
   `./firma plan einheit A betrieb 20 --mensch gruender`, ebenso `Q`, `M`, `B`, `O` falls vorhanden (`/initialisierung` Schritt 3 nennt dieselbe Liste), und `./firma plan einheit pruefzelle betrieb 20 --mensch gruender`. Beträge sind Euro und deine Entscheidung; ohne Budget einer Einheit wartet deren Planung. Ohne Budget `pruefzelle` bleibt jede Story nach der Teamprüfung stehen.
3. **Zielbudget vor den ersten Läufen:** `./firma plan ziel <Z-n> betrieb <Betrag> --mensch gruender`. Vor dem Planungsstart gilt es für die nächste Planung und wird mit dem Start gebunden. Ohne Zielbudget ist das Ziel gesperrt (`zielbudget_fehlt`); ist es aufgebraucht, wartet die Arbeit.
4. **Planungsstart des Gründers:** `./firma planung starten --etappen 2 --mensch gruender`. Das ist dein Schritt, kein Agent startet die Planung. Danach weckt `./firma takt --einmal` genau einmal, was gerade dran ist (zuerst die Einheiten, dann die Teams, dann den Stab mit der Vorlage); wiederhole ihn, bis `./firma planung zeigen <PL-n>` die Vorlage zeigt.
5. **Planfreigabe:** Der Stab beantragt sie mit `freigabe_anfragen` art planung (`./firma freigabe liste` zeigt sie). Erteile sie mit `./firma freigabe erteilen <Kennung> --mensch gruender`. Danach folgt die Umsetzung.
6. Mit `./firma lage` siehst du den Stand. Die Probe ist am Ziel, sobald die Story zu den Kriterien aus `paket/beispielziel.md` abgenommen ist. „Gestartet“ heißt: Das Ziel ist freigegeben, und `./firma lage` zeigt eine Story im Sprint. Das Ziel nimmst du selbst ab: `./firma ziel abnehmen <Z-n> --mensch gruender`.

## 7. Wenn etwas nicht trägt

Schreibe den Schritt und den Wortlaut der Meldung auf. Ändere nichts am Paket; die Mängel gehen an das Team, das das Paket pflegt.

**Schleife ohne Meldung erkennen.** `./firma lage` zeigt unter „Bei dir“ nicht jede offene Nachricht an dich, und eine Story kann mehrfach mit Art `infra` zurückkommen, ohne dass eine Eskalation bei dir ankommt. Prüfe deshalb nach jedem `./firma takt --einmal` auch `./firma status` (Hinweise „Angehalten und gemeldet“) und die Zahl „Offene Nachrichten“ in `./firma lage`. Kommt dieselbe Story zweimal mit demselben Grund zurück, setze `./firma stop`, nimm den Grund in deine Meldung auf und takte nicht weiter: Jede weitere Runde kostet Budget ohne Aussicht auf Abnahme.
