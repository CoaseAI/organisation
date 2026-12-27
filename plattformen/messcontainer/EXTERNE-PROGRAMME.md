<!-- check-links: überspringen, die Pfade hier gelten im Image oder auf dem Host -->
# Externe Programme und Mess-Image (O169r, k1)

Quelle der Programmnamen: Beilage `fundliste-roh.txt` des Auftrags O169r (grober Scan: Programmname als String-Literal in `.py` unter `plattformen/` und
`bootstrap/`, Zahl der Fundstellen, je Programm höchstens fünf Dateien). Die Spalte „Aufrufer“ nennt diese Dateien; „gelesen“ heißt, die Stelle ist im
Quelltext nachgelesen, „Scan“ heißt, die Einordnung folgt aus Modul und Zweck, nicht aus einer gelesenen Zeile (OFFEN O169r-1).

Suiten im Mess-Container: org-plattform (`plattformen/tests/test_[a-j]*.py`), org-plattform-2 (`test_[k-z]*.py`), org-bootstrap (`bootstrap/tests`), jeweils
ohne die Dateien und Tests der Mac-Liste (`model/abschnitte/macos_tests.yaml`) und ohne `plattformen/linux_tests/` (nur org-linux). Image: Basis
`python:3.14-slim` (Debian 13 trixie) plus die Zusatzpakete unten; „Basis“ heißt laut Paketliste der Basis, im Image nicht gemessen (OFFEN O169r-2).

Warum kein neues `skipUnless(shutil.which(...))`: Im Container zählt jeder Übersprung als Abweisung des Laufs (`container_lauf.meldung_pruefen`,
`uebersprungene_tests`). Kein Programm, das im Image fehlt, wird in den Suiten des Containers aufgerufen; wo ein Test ein Programm nur „wenn verfügbar“ nutzt,
prüft er ohne Übersprung (etwa `test_u16c_einrichten.Syntax.test_s6_shellcheck_wenn_verfuegbar`). Beleg im Fernlauf: ML-3204 und ML-3205 (MR2) zeigten
als fehlendes Programm nur `ps`.

## Programme

| Programm | Art | Aufrufer (laut Scan) | Suite im Mess-Container | im Image | Maßnahme |
|---|---|---|---|---|---|
| ps | Aufruf (gelesen: launcher `ps -o lstart= -p`, einspielen `ps -axww`, `_lebt` in test_ende_zu_ende_lauf nur ohne /proc) | plattformen/launcher.py, plattformen/einspielen.py, plattformen/messrechner/messrechner.py, bootstrap/tests/test_ende_zu_ende_lauf.py, plattformen/tests/test_launcher.py, plattformen/tests/test_einspielen.py, plattformen/tests/test_prueflauf.py | org-plattform (launcher über test_c_s788_container.Launcher), org-bootstrap (Fallback); test_launcher, test_einspielen, test_prueflauf nur Mac-Rest | ja, Zusatzpaket procps | ins Image mit fester Version (O169, procps=2:4.0.4-9, Bauprobe `test -x /usr/bin/ps`) |
| kill | Text (`docker kill` ist ein Unterbefehl von docker; Signale über `os.kill`) | plattformen/container_lauf.py, plattformen/messrechner/messrechner.py, plattformen/tests/test_container_lauf.py, plattformen/tests/test_fern_lauf.py, plattformen/tests/test_mac_liste.py | keine | ja, Zusatzpaket procps | keine |
| git | Aufruf (gelesen) | bootstrap/erzeugen.py, bootstrap/spawn.py, bootstrap/test_ende_zu_ende.py, bootstrap/tests/bootstrap_hilfe.py, bootstrap/tests/test_git_wartung.py | org-plattform, org-plattform-2, org-bootstrap | ja, Quellbau 2.53.0 (Stufe gitbau, S-788) | keine (schon im Image, `RUN test "$(git --version)" = …`) |
| sh | Aufruf (gelesen: `/bin/sh` in test_u16c_einrichten) | bootstrap/test_ende_zu_ende.py, bootstrap/tests/test_erzeugen.py, plattformen/guard.py, plattformen/linux_tests/test_linux_sandbox_bwrap.py | org-plattform-2, org-bootstrap | ja, Basis (dash) | keine |
| bash | Aufruf (gelesen: `bash -n` in test_u16c_einrichten), sonst Muster des Guards | plattformen/guard.py, plattformen/profile.py, plattformen/tests/test_c_k2_tickets.py, plattformen/tests/test_guard.py, plattformen/tests/test_messlauf_neue_faelle.py | org-plattform-2 | ja, Basis (bash) | keine |
| env | Aufruf und Text (`/usr/bin/env` in Kopfzeilen) | bootstrap/erzeugen.py, bootstrap/test_ende_zu_ende.py, bootstrap/tests/bootstrap_hilfe.py, bootstrap/tests/test_erzeugen.py, plattformen/guard.py | org-bootstrap | ja, Basis (coreutils) | keine |
| sleep | Aufruf in Tests (Kindprozess als Platzhalter, Scan) | plattformen/tests/test_prueflauf.py, plattformen/tests/test_takt.py, plattformen/tests/test_u6a_bwrap_nachlauf.py | org-plattform-2 | ja, Basis (coreutils) | keine |
| true | Aufruf in Tests (Platzhalterbefehl, Scan) | bootstrap/tests/test_git_wartung.py, plattformen/guard.py, plattformen/tests/test_ausfuehrbarkeit.py, plattformen/tests/test_b_k1_ablaufgraph.py, plattformen/tests/test_b_k2_verwerfen.py | org-plattform, org-bootstrap | ja, Basis (coreutils) | keine |
| false | Aufruf in Tests (Platzhalterbefehl, Scan) | bootstrap/test_ende_zu_ende.py, bootstrap/tests/bootstrap_hilfe.py, bootstrap/tests/test_ende_zu_ende_lauf.py, bootstrap/tests/test_git_wartung.py, plattformen/austausch.py | org-bootstrap | ja, Basis (coreutils) | keine |
| rm | Muster des Guards und der Ausführbarkeit (Scan) | plattformen/ausfuehrbarkeit.py, plattformen/guard.py, plattformen/messrechner/messrechner.py, plattformen/tests/test_ausfuehrbarkeit.py, plattformen/tests/test_b_k6_invarianten.py | keine | ja, Basis (coreutils) | keine |
| cat | Muster (Scan) | plattformen/guard.py, plattformen/tests/test_ausfuehrbarkeit.py | keine | ja, Basis (coreutils) | keine |
| stat | Muster bzw. Text (`/proc/<pid>/stat`, Scan) | plattformen/guard.py, plattformen/integration.py, plattformen/prueflauf.py, plattformen/tests/test_u6a_bwrap_nachlauf.py | keine | ja, Basis (coreutils) | keine |
| timeout | Muster des Guards, sonst Text (Scan) | plattformen/guard.py, plattformen/tests/test_fern_lauf.py, plattformen/tests/test_messrechner.py, plattformen/tests/test_u5a_bwrap_wsl.py | keine | ja, Basis (coreutils) | keine |
| nproc | Text (gelesen: Inhalt von umzug/einrichten.sh); im Dockerfile nur Stufe gitbau | plattformen/tests/test_u16c_einrichten.py | keine | ja, Basis (coreutils) | keine |
| find | Muster des Guards (Scan) | plattformen/guard.py | keine | ja, Basis (findutils) | keine |
| tar | Muster des Guards; Text in test_u16c (Python nutzt `tarfile`) | plattformen/guard.py, plattformen/tests/test_u16c_einrichten.py | keine | ja, Basis (tar) | keine |
| flock | Muster des Guards (Scan) | plattformen/guard.py | keine | ja, Basis (util-linux) | keine |
| setsid | Muster des Guards (Scan) | plattformen/guard.py | keine | ja, Basis (util-linux) | keine |
| sqlite3 | Text (gelesen: Paketname in PAKETE von umzug/einrichten.sh); Python nutzt das Modul `sqlite3` | plattformen/tests/test_u16c_einrichten.py | keine | nein (Programm), Modul ja | keine |
| shellcheck | Aufruf nur wenn auf dem PATH, ohne Übersprung (gelesen) | plattformen/tests/test_u16c_einrichten.py | org-plattform-2 (prüft dort nichts) | nein | keine (Festlegung 6 von U16c: „wenn verfügbar“) |
| zsh | Muster des Guards; in test_identitaet Text (Scan) | plattformen/guard.py, plattformen/tests/test_identitaet.py | keine laut ML-3204 (kein Befund) | nein | keine; nachlesen (OFFEN O169r-1) |
| curl | Muster des Guards und der Ausführbarkeit (Netzsperren, Scan) | plattformen/ausfuehrbarkeit.py, plattformen/guard.py, plattformen/tests/test_c_k2_tickets.py, plattformen/tests/test_guard.py, plattformen/tests/test_profile.py | keine | nein (nur Stufe gitbau) | keine (Container ohne Netz) |
| unzip | Muster des Guards (Scan) | plattformen/guard.py | keine | nein | keine |
| ssh | Aufruf nur auf dem Host (linux_pruefort, Messrechner), Tests über die Naht `runner`; in isolationsprobe nur das Ziel `~/.ssh` | plattformen/ausfuehrbarkeit.py, plattformen/container_lauf.py, plattformen/guard.py, plattformen/linux_pruefort/linux_pruefort.py, plattformen/messcontainer/isolationsprobe.py | keine | nein | keine (gewollt: die Isolationsprobe verlangt, dass `~/.ssh` unerreichbar ist) |
| scp | Muster (Guard, Ausführbarkeit); Text in test_u16c | plattformen/ausfuehrbarkeit.py, plattformen/guard.py, plattformen/tests/test_u16c_einrichten.py | keine | nein | keine |
| rsync | Muster (Guard, Ausführbarkeit); Text in test_u16c | plattformen/ausfuehrbarkeit.py, plattformen/guard.py, plattformen/tests/test_u16c_einrichten.py | keine | nein | keine |
| gh | Muster des Guards (harte Sperre); Tests über Nähte (Scan) | plattformen/guard.py, plattformen/tests/test_guard.py, plattformen/tests/test_messrechner.py, plattformen/tests/test_s723_werkzeugschritte.py, plattformen/tests/test_u17t_stab_voll.py | keine | nein | keine (kein GitHub im Container) |
| bwrap | Aufruf nur unter linux und wsl (Hülle, U1-Probe), echter Lauf nur in plattformen/linux_tests (org-linux); in test_ende_zu_ende_lauf nur ein Pfad in den Nähten (gelesen) | bootstrap/tests/test_ende_zu_ende_lauf.py, plattformen/betriebsumgebung.py, plattformen/guard.py, plattformen/launcher.py, plattformen/linux_tests/test_linux_betriebsumgebung.py | keine | nein | keine (Container ist selbst die Sandbox, unter bwrap keine zweite; Einträge 088, 112) |
| sandbox-exec | Aufruf nur unter macos (Sandbox des Prüflaufs) | plattformen/prueflauf.py | keine (test_prueflauf nur Mac-Rest) | nein | keine (fachlich nur macOS) |
| launchctl | Aufruf nur unter macos (einspielen); Tests Mac-Liste oder Text | plattformen/einspielen.py, plattformen/tests/test_einspielen.py, plattformen/tests/test_launcher_sitzung.py, plattformen/tests/test_plist_vorlage.py | keine | nein | keine (fachlich nur macOS) |
| systemctl | Aufruf nur unter linux (einspielen.DienstSystemd), echter Lauf nur in org-linux; sonst Text oder Naht | plattformen/einspielen.py, plattformen/tests/test_einspielen.py, plattformen/tests/test_mac_liste.py, plattformen/tests/test_u16c_einrichten.py | keine | nein | keine (kein systemd im Container) |
| docker | Aufruf nur auf dem Host (macos, U12a) und auf den Messrechnern; Tests über die Naht `runner` | plattformen/container_lauf.py, plattformen/fern_lauf.py, plattformen/guard.py, plattformen/messcontainer/bauen.py, plattformen/messrechner/messrechner.py | keine | nein | keine (kein Docker im Container) |

## Zusatzpakete des Dockerfiles

Je Stufe von `plattformen/messcontainer/Dockerfile` jedes Paket aus `apt-get install`; `test_o169_messimage.Fundliste` hält diese Tabelle und das Dockerfile gleich.
Nur die Endstufe ist das Image; die Stufe gitbau baut git 2.53.0 und gibt nur `/usr/` aus ihrem Ziel weiter.

| Paket | Version | Stufe | Programme |
|---|---|---|---|
| procps | 2:4.0.4-9 | Endstufe | ps, kill, pgrep, pkill |
| ca-certificates | — | gitbau | — |
| curl | — | gitbau | curl |
| xz-utils | — | gitbau | xz |
| make | — | gitbau | make |
| gcc | — | gitbau | gcc |
| libc6-dev | — | gitbau | — |
| zlib1g-dev | — | gitbau | — |
