# Anfragekanäle einrichten (S-1497, S-1554)

Alles macht der Gründer im eigenen Terminal oder beim Anbieter. Kein Agent bekommt Netz, Rechte oder Zugangsdaten.
Die Abholer sind noch nicht gebaut: Bis dahin kommt auch bei eingeschalteten Schaltern nichts an.

## Vor jedem Kanal

1. Die Sperre des Ordners `~/.config/coase-kanaele` ist im eingespielten Release und mit einer Attrappe geprobt (`internes Dokument`, Nr. 2).
2. `./firma ticket einschalten --recht anfrage --grund '…' --mensch gruender`
3. `./firma anfrage einschalten eingang --grund '…'`

## GitHub Issues

- [ ] Token nur für die veröffentlichten Repos, Issues lesen, mit Ablaufdatum.
- [ ] Ablage als eigene Datei in `~/.config/coase-kanaele` (Ordner 700, Datei 600).
- [ ] Der Abholer liefert das Issue in der Form der GitHub-API (`number`, `html_url`, `title`, `body`, `user.login`, `user.id`) an `anfrage_eingang.annehmen`.

## E-Mail-Kanal

- [ ] Postfach der Firma anlegen, das die Plattform lesen darf; nie ein privates Postfach.
- [ ] Eigener Zugang nur zum Lesen (IMAP), Ablage wie oben.
- [ ] Der Abholer liefert die rohe Mail und das eigene Prüfergebnis der Signatur (`gueltig`, `ungueltig`, `nicht_vorhanden`, Domain), nie aus einer Kopfzeile.

## Website-Formular

- [ ] Mail-Empfänger des Formulars einrichten (S-1585), Zustellung an das Postfach der Firma.
- [ ] Messen, ob die Signatur die Weiterleitung übersteht (eigener Außenschritt an der Story, die den Kanal einschaltet). Bis dahin bleibt der Kanal aus.
- [ ] Erst danach die signierende Domain unter `anfrage_formular_domain` in `laufzeit/konfiguration.json` eintragen (ausgeliefert leer: keine Mail gilt als Formular-Mail).

## Zurückgehaltene Anfragen

`./firma anfrage zurueckgehalten`, `./firma anfrage lesen TK-n`, `./firma anfrage verwerfen TK-n --grund '…'`.

## Rückweg

`./firma anfrage ausschalten eingang --grund '…'`
