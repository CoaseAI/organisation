# Beispielziel für die Probe

Das Ziel ist klein und braucht nur das Beispielprodukt `beispiel`, das der Bootstrap anlegt (ein leeres Repo mit einer `README.md`). Es trägt bewusst nicht den Namen `coaseAI`: Die Pflichtprüfungen des echten Produkts (`produkt_pruefungen` im Modell: ruff, pytest) gelten für `beispiel` nicht und brauchen dort kein `src`, `tests` oder Python. Der Stab der Probefirma legt es an (`./firma lauf stabs-agent --auftrag …`, `paket/firma-gruenden.md` §6.1); der Gründer der Probefirma erteilt die Freigabe mit `./firma freigabe erteilen` in seinem eigenen Shell-Fenster.

## Ziel

**Was:** Das Beispielprodukt enthält eine Datei `HALLO.md`, die den Zweck der Firma in einem Satz nennt.
**Für wen:** den Gründer der Probefirma.
**Wozu:** Die Probe zeigt, dass die Firma von der Gründung bis zur Abnahme einer Story trägt.
**Konsequenz:** Ohne dieses Ziel gibt es keinen Beleg, dass die Anleitung „Firma gründen“ bis zum Start einer Story führt.

## Kriterien (jede Story darunter trägt sie bis zur Abnahme)

| Schlüssel | Stufe | Prüfart | Wortlaut |
|---|---|---|---|
| k1_datei_muss | muss | urteil | Muss: Im Beispielprodukt liegt eine Datei `HALLO.md` mit genau einem Satz, der den Zweck der Firma nennt. |
| k2_commit_muss | muss | urteil | Muss: Die Datei ist in genau 1 Commit auf dem Story-Zweig enthalten. |
| k3_umfang_muss | muss | urteil | Muss: Die Story ändert 0 Dateien außer `HALLO.md`. |

Alle drei Kriterien tragen dieselbe Prüfart `urteil`. Grund: `zahl` verlangt eine Messvorschrift (`messung`, Regel `tests_gezaehlt` oder `dateien_vorhanden`), und keine der beiden Regeln zählt Commits oder geänderte Dateien. Ohne Messvorschrift bliebe die Zählung beim Abnehmer, und die Abnahme verlangte Messungen, die niemand erbringt. Der PO nimmt k2 und k3 mit `messungen` und Beleg aus `git log` und `git diff --stat` des Story-Zweigs ab.

## Weg bis zur Abnahme (Soll für die Probe)

1. Der Stab legt das Ziel an, der Gründer gibt es frei (Befehl `./firma freigabe erteilen <Kennung> --mensch gruender` im eigenen Shell-Fenster).
2. Stab und Einheiten-PO planen ein Feature mit einer Story im Produkt `beispiel`; der Gründer gibt ein Budget frei.
3. Ein Umsetzer zieht die Story, schreibt `HALLO.md`, committet und berichtet.
4. Team- und Außenprüfung bestehen, der PO nimmt die Story ab.

Die Probe ist bestanden, wenn mindestens eine Story zu diesem Ziel abgenommen ist. Jede Stelle, an der der Prüfer nicht weiterkommt, meldet er mit Schritt und Wortlaut.
