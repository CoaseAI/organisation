| Fähigkeit | Erkennung im argv der Prüfbefehle | Zuordnung eines Eintrags in `permission_denials` | Ersatzweg |
|---|---|---|---|
| `datei_kopieren` | argv[0] = `cp` | Werkzeug Bash, Befehl beginnt mit `cp ` | – |
| `pruefsumme` | argv[0] ∈ {`shasum`, `sha256sum`} | Werkzeug Bash, Befehl beginnt mit `shasum ` oder `sha256sum ` | – |
| `datei_loeschen` | argv[0] = `rm` | Werkzeug Bash, Befehl beginnt mit `rm ` | `git -C <pfad> rm` |
| `skript_ausfuehren` | argv[0] = `python3` und ein Argument endet auf `.py` | Werkzeug Bash, Befehl beginnt mit `python3 ` und nennt eine `.py`-Datei | – |
| `netz` | argv[0] ∈ {`curl`, `wget`, `nc`, `ssh`, `scp`, `sftp`, `rsync`} | Werkzeug Bash mit einem dieser Befehle; Werkzeug WebFetch | – |
| `terminal_mensch` | Verb mit Sperre `nur_mensch_im_eigenen_terminal` oder `nur_gruender_terminal` laut `k2-handlungen.yaml` | Weigerungscode `nur_mensch_im_eigenen_terminal` oder `nur_gruender_terminal` | – |
| `ablage_go` | Verb `ablegen` oder Pfad unter `ablage_go` | Werkzeug Write oder Edit auf einen Pfad unter `ablage_go` | – |
| `schluessel` | Pfad unter dem Schlüsselort des Browser-Arbeitsplatzes | Werkzeug Read auf einen Pfad unter dem Schlüsselort | – |
| `identitaet` | Verb `arbeitsplatz` oder `planpruefer` | Weigerungscode der Identitätsprüfung | – |
| `konfiguration` | Argument gleich einem Schlüsselnamen des Konfigurationsschemas des Produkts | Weigerungscode von `konfiguration_setzen` | – |
| `fachreview_go` | Story-Pfad unter `go/` mit Pflicht-Fachreview | Weigerungscode `review_nicht_noetig` | – |
