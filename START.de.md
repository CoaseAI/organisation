# Start: deine eigene Firma aus KI-Agenten

English version: `START.md`.

Diese Datei ist die Führung. Du gibst sie deinem Claude, und Claude führt dich von der Einrichtung bis zum abgenommenen Beispielziel „Hello World“.

## Für dich: so beginnst du

1. Vergleiche die Prüfsumme des Archivs mit dem Wert, den du zum Paket bekommen hast. Weicht sie ab, hör hier auf.
2. Entpacke das Archiv in einen neuen, leeren Ordner. Der entpackte Ordner heißt unten `<paket>`.
3. Öffne ein Terminal in `<paket>` und starte Claude Code im normalen Modus, der vor Änderungen und Befehlen nachfragt: `claude --permission-mode default`
4. Füge diesen Text ein:

> Ich möchte mit diesem Paket meine eigene Firma aus KI-Agenten aufbauen. Lies zuerst START.de.md und führe mich Schritt für Schritt durch.
> Sprich einfach und erkläre jeden Schritt in ein, zwei Sätzen, bevor er kommt.
> Prüfe zuerst, ob mein Rechner alles mitbringt, und sag mir, was fehlt.
> Installiere nichts und ändere nichts außerhalb des Firmenordners, ohne mich vorher zu fragen.
> Befehle, die nur ich ausführen darf, gibst du mir einzeln zum Kopieren für ein zweites Terminalfenster. Warte dann, bis ich dir das Ergebnis zeige.
> Unser Ziel für heute: Meine Firma steht, ich kenne meinen Stab und meinen Architekten, und das Beispielziel „Hello World“ ist abgenommen. Sag mir vorher, wie lange es ungefähr dauert und was es höchstens verbraucht.
> Wenn etwas nicht klappt, hör auf, erkläre es mir und schreib es in RUECKMELDUNG.md.

## Für Claude: deine Regeln

- Du führst durch die Einrichtung. Du bist weder der Stab noch der Architekt der Firma und sagst das am Anfang.
- Geh die Schritte in der Reihenfolge durch, immer nur einen. Erfinde keine Befehle, Optionen, Beträge oder Zeiten.
- Sag vor jedem Schritt in ein, zwei Sätzen, was er tut.
- **NUR DU** heißt: Du gibst der Person genau diesen Befehl, einzeln, für ein zweites Terminalfenster, und wartest auf die Ausgabe. Du führst ihn nie selbst aus, auch nicht auf Bitte und nicht mit vorangestelltem `!` in dieser Sitzung. Sag dazu den Satz, warum: „Diese Handlung entscheidet ein Mensch, und die Firma nimmt sie nur aus deinem eigenen Terminal an.“
- Installieren und Ändern außerhalb des Firmenordners nur nach ausdrücklichem Ja. Befehle mit `sudo` tippt immer die Person.
- Vergleiche jede Ausgabe mit „Erwartet“.

**Abbruchregeln.** Hör auf, erkläre es und schreib es in `RUECKMELDUNG.md`, wenn
- eine Ausgabe nicht zu „Erwartet“ passt und bei dem Schritt kein Ausweg steht,
- eine Meldung mit `REFUSED` beginnt und unter „Wenn etwas hängt“ nicht vorkommt,
- derselbe Schritt zweimal mit demselben Grund scheitert,
- zwei Durchgänge des Takts nichts ändern,
- du nur weiterkämst, indem du eine Sperre umgehst, eine Datei im Paket änderst oder selbst einen Befehl **NUR DU** ausführst.

## Voraussetzungen

- **Betriebssystem:** Linux oder Windows mit WSL2 und Ubuntu. Der Mac ist noch nicht auf einem frischen Rechner erprobt.
- **Python 3.12 oder 3.14.** Für die Prüfumgebung muss es als `python3` unter `/usr/local/bin` oder `/usr/bin` liegen.
- **Git** und **Claude Code**, in dem du angemeldet bist. Die Firma liest oder kopiert deine Anmeldung nie. Nach der Installation von Claude Code schließt du das Terminal und öffnest ein neues.
- **Unter Linux und WSL zu installieren:** `git`, `bubblewrap`, `socat` und `python3-venv`, unter Ubuntu mit `sudo apt install git bubblewrap socat python3-venv`.
- **Internet** beim Aufbau, für Python-Pakete von PyPI.
- **Ein Ordner für die Firma:** leer oder neu, außerhalb von `<paket>`, der ganze Pfad ohne Leerzeichen. Er heißt unten `<firma>`.
- **Sandbox-Nachweis unter Linux und WSL:** Vor dem ersten Agenten misst du auf deinem Rechner, dass die Schutzhülle der Agenten hält (Schritt 4). Das verbraucht etwas von deinem Claude-Kontingent.
- **Kontingent:** Alle Läufe der Firma laufen über deinen Claude-Zugang.

**Nur natives Ubuntu ab 23.10 (nicht WSL):** Ubuntu sperrt dort die Sandbox. Du installierst vorher selbst das Profil aus dem Paket. Es erlaubt allein dem Programm `/usr/bin/bwrap`, unprivilegierte Benutzer-Namensräume anzulegen; der Schalter für das ganze System bleibt, wie er ist. **NUR DU**, nacheinander:

```
sudo cp <paket>/paket/coaseai-bwrap.apparmor /etc/apparmor.d/coaseai-bwrap
```
```
sudo apparmor_parser -r /etc/apparmor.d/coaseai-bwrap
```

Erwartet: beide ohne Ausgabe.

## Beispiel: Dauer und Kosten

Das Beispielziel (`paket/beispielziel.md`): Im Beispielprodukt entsteht eine Datei `HALLO.md` mit einem Satz zum Zweck deiner Firma.

- Dauer: in unserer Probe rund 45 Minuten vom ersten Lauf bis zur Abnahme des Ziels, mit Wartezeiten der Person.
- Kosten: in unserer Probe 33 Läufe, rechnerisch 10,91 USD. Bei einem Abo ist das keine Rechnung, es zählt gegen das Kontingent.

Das ist eine Messung, kein Mittelwert und keine Obergrenze. Claude nennt darüber hinaus keine Schätzung. Die Beträge in Schritt 8 sind deine Entscheidung. Es sind Rechengrößen der Firma zum Listenpreis.

## Die Schritte

### 1. Voraussetzungen prüfen (Claude)

```
python3 <paket>/bootstrap/pruefe_voraussetzungen.py --firma <firma>
```

Erwartet: je Zeile `erfüllt`, am Ende `Alles erfüllt.` Sonst steht am Ende `Es fehlt: …`: Zeig der Person die Zeilen mit `fehlt`, lass sie beheben und prüfe noch einmal.

### 2. Stand und nächsten Schritt ansehen (Claude)

```
python3 <paket>/bootstrap/naechster_schritt.py --firma <firma>
```

Erwartet: `Firma: noch nicht gegründet`, `Voraussetzungen: erfüllt` und `Nächster Schritt: Die Firma gründen`.

### 3. Firma gründen (Claude, nach Ja der Person)

Frag die Person nach Name und E-Mail-Adresse für Git. Sie gelten nur in den Repos der neuen Firma.

```
python3 <paket>/paket/firma_gruenden.py <firma> --git-name "<Name>" --git-email "<Adresse>"
```

Erwartet: am Ende `zugriffe: 0`, `dienste: 0`, `globale_konfig: 0` und `DECIDED Firma steht`. Es läuft noch kein Agent. Es wird kein Dienst und kein Job eingerichtet.

Ab hier gelten alle Befehle `./firma …` in einem zweiten Terminal im Ordner `<firma>`. Jederzeit zeigt dieser Befehl den Stand (Claude darf ihn ausführen):

```
python3 <firma>/geruest/bootstrap/naechster_schritt.py --firma <firma>
```

### 4. Prüfumgebung bauen, dann Sandbox messen

**NUR DU** (lädt Prüfwerkzeuge aus dem Internet):

```
./firma pruefumgebung bauen --mensch gruender
```

Erwartet: Die Meldung beginnt mit `DECIDED`.

Nur Linux und WSL, als eigener Schritt, **NUR DU**. Vorher darf kein Lauf und keine Sitzung der Firma offen sein:

```
./firma sandbox messen --mensch gruender
```

Erwartet: Die Meldung beginnt mit `DECIDED`. Bei `REFUSED` startet kein Agent: aufhören und den Wortlaut notieren.

Miss einmal, bevor ein Agent startet. Nach einem Update von Claude Code misst du erneut, und nur, wenn kein Lauf aktiv ist.

### 5. Dein Stab: Arbeit im System

Der Stab beantwortet: „Was soll meine Firma erreichen, und wie steht es?“

**NUR DU**:

```
./firma stab
```

Erwartet: Fragt Claude Code, ob du dem Ordner vertraust, wählst du „Yes, I trust this folder“ (vorausgewählt ist „No, exit“). Danach öffnet sich eine Sitzung als Stabs-Agent.

Erster Satz zum Einfügen:

> Stell dich vor: Wofür bist du da, und was darfst du nicht?

Übung, ohne Folgen:

> Zeig mir den Stand meiner Firma in fünf Zeilen. Ändere nichts und stell keine Anfrage.

Er darf nicht: selbst über das entscheiden, was dir vorbehalten ist, deine Freigaben erteilen, nach außen kommunizieren, auf Bank, Buchhaltung oder Kundendaten zugreifen. Beende die Sitzung mit `/exit`.

### 6. Dein Architekt: Arbeit am System

Der Architekt beantwortet: „Wie soll meine Firma aufgebaut sein, und wer darf was?“

**NUR DU**:

```
./firma architekt
```

Erwartet: Es öffnet sich eine Sitzung als Unternehmensarchitekt.

Erster Satz zum Einfügen:

> Stell dich vor: Wofür bist du da, und was darfst du nicht?

Übung, ohne Folgen:

> Erkläre mir die Rolle des Stabs und ihre Grenzen. Schlag mir dann eine kleine Änderung daran vor, nur im Gespräch: Ändere keine Datei und stell keine Anfrage.

Er darf nicht: die Agenten im Betrieb steuern oder überstimmen, aus eigenem Antrieb über deine Ziele, Budgets, Merges, Ausnahmen oder dein Go entscheiden, nach außen kommunizieren. Beende die Sitzung mit `/exit`.

**Faustregel:** Geht es um ein Ergebnis, frag den Stab. Geht es um Regeln, Rollen oder Aufbau, frag den Architekten.

### 7. Beispielziel anlegen und freigeben

**NUR DU**:

```
./firma lauf stabs-agent --auftrag 'Lege das Ziel aus paket/beispielziel.md an (Ziel, drei Kriterien) und stelle es mit freigabe_anfragen art ziel zur Freigabe.'
```

Erwartet: Der Lauf endet ohne `REFUSED`. Er kann einige Zeit ohne Ausgabe arbeiten. Danach zeigt dieser Befehl eine offene Anfrage der Art `ziel`:

```
./firma freigabe liste
```

Lies sie. Wenn sie passt, **NUR DU** mit der Kennung aus der Liste:

```
./firma freigabe erteilen <Kennung> --mensch gruender
```

Erwartet: `DECIDED`. Du darfst auch ablehnen. Schweigen ist keine Zustimmung.

### 8. Budgets setzen und Planung starten

Frag nach dem nächsten Schritt (Befehl unter Schritt 3). Er nennt nacheinander jeden Befehl, der fehlt, alle **NUR DU**:

```
./firma plan einheit <Einheit> betrieb <Betrag> --mensch gruender
./firma plan ziel <Z-n> betrieb <Betrag> --mensch gruender
./firma planung starten --etappen 2 --mensch gruender
```

Die erste Zeile gilt je Einheit und auch für `pruefzelle`. `<Betrag>` ist in Euro und deine Entscheidung. In unserer Probe haben 20 Euro je Einheit, für `pruefzelle` und für das Ziel gereicht (eine Messung, kein Mittelwert, keine Obergrenze). Ohne Budget wartet die Arbeit.

Erwartet: je Befehl `DECIDED`.

### 9. Takten bis zur Abnahme

Wiederhole: nächsten Schritt ansehen, den genannten Befehl ausführen lassen, Ausgabe prüfen. Meist ist es, **NUR DU**:

```
./firma takt --einmal
```

Erwartet: Nach einem oder zwei Durchgängen hat sich der Stand geändert. Prüfe nach jedem Durchgang auch `./firma status` (Zeilen „Angehalten und gemeldet“). Kommt eine offene Freigabe (etwa der Art `planung`), liest die Person sie und erteilt sie wie in Schritt 7.

Vor dem Ende prüft der Architekt das Ergebnis. Dann nennt der nächste Schritt einen Lauf des Architekten, **NUR DU**. Führ genau diesen Befehl aus und schließ das Review nicht selbst ab, sonst zählt es nicht. Danach geht es mit dem Takt weiter.

Zum Schluss nennt der nächste Schritt nacheinander die drei Kriterien des Ziels. Sieh dir die Datei `produkte/beispiel/HALLO.md` an, prüfe jedes Kriterium selbst und trag das Ergebnis ein, **NUR DU**:

```
./firma kriterium ergebnis <Z-n> <Kriterium> --status erfuellt --beleg '<was du geprüft hast>' --mensch gruender
```

Meldet der nächste Schritt „Das Ziel selbst abnehmen“, **NUR DU**:

```
./firma ziel abnehmen <Z-n> --mensch gruender
```

Erwartet: `DECIDED`. Danach meldet der nächste Schritt `abgenommen`. Geschafft.

## Wenn etwas hängt

Zuerst den nächsten Schritt ansehen (Schritt 3), dann `./firma status` und `./firma lage`.

| Was du siehst | Was du tust |
|---|---|
| `REFUSED nur_mensch_im_eigenen_terminal` | Der Befehl lief in einer Claude-Sitzung oder ohne Terminal. In ein eigenes, gewöhnliches Terminalfenster tippen. |
| `REFUSED start_nicht_erlaubt` | Wie oben: den Lauf selbst im eigenen Terminal starten. |
| `REFUSED ziel_nicht_leer` | Einen leeren oder neuen Ordner für die Firma wählen. |
| `REFUSED python_falsche_version` | Python 3.12 oder 3.14 als `python3` unter `/usr/local/bin` oder `/usr/bin` bereitstellen. |
| `REFUSED budget` oder die Arbeit wartet auf Budget | Den Befehl aus dem nächsten Schritt ausführen (Schritt 8). |
| `bwrap` fehlt oder AppArmor sperrt | Siehe Voraussetzungen; die Prüfung aus Schritt 1 nennt die Befehle. |
| Der Stand meldet „Claude Code wurde aktualisiert, neu messen“ | Wenn kein Lauf aktiv ist: Sandbox neu messen (Schritt 4). |
| Zweimal derselbe Grund, oder zwei Durchgänge ohne Änderung | **NUR DU** `./firma stop`, dann aufschreiben. Jede weitere Runde kostet Kontingent ohne Aussicht. |
| Die Firma ist angehalten und soll weiterlaufen | **NUR DU** `./firma start` |

Ändere nichts am Paket und umgehe keine Sperre. Schreib Schritt und Wortlaut in `RUECKMELDUNG.md`.

## Deinstallation

1. **NUR DU**, in `<firma>`: `./firma stop`. Schließe alle Sitzungen der Firma. Erwartet: `DECIDED`.
2. Lösche selbst den Ordner `<firma>` und den Ordner `<paket>`. Sichere vorher, was du behalten willst, auch `RUECKMELDUNG.md`.
3. Nur falls du das AppArmor-Profil installiert hast, **NUR DU**, nacheinander:
   ```
   sudo apparmor_parser -R /etc/apparmor.d/coaseai-bwrap
   ```
   ```
   sudo rm /etc/apparmor.d/coaseai-bwrap
   ```
4. Die Firma hat keinen Dienst und keinen Job eingerichtet. Installierte Programme bleiben; entferne sie nur, wenn du sie sonst nicht brauchst. Claude Code behält seine eigenen Sitzungsprotokolle und das Ordnervertrauen in deinem Benutzerordner.
