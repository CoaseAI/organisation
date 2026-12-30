# Start: your own company of AI agents

German version: `START.de.md`. **Claude: if the person writes in German, follow `START.de.md`.**

This file is the guide. You give it to your Claude, and Claude leads you from setup to the accepted example goal “Hello World”.

## For you: how to begin

1. Compare the checksum of the archive with the value you received with the package. If it differs, stop here.
2. Unpack the archive into a new, empty folder. Below, the unpacked folder is called `<package>`.
3. Open a terminal in `<package>` and start Claude Code in normal mode, which asks before changes and commands: `claude --permission-mode default`
4. Paste this text:

> I want to use this package to set up my own company of AI agents. Read START.md first and lead me through it step by step.
> Speak plainly and explain each step in one or two sentences before it comes.
> First check whether my computer has everything needed, and tell me what is missing.
> Install nothing and change nothing outside the company folder without asking me first.
> Commands that only I may run you give me one at a time, to copy into a second terminal window. Then wait until I show you the result.
> Our goal for today: my company is set up, I know my chief of staff and my architect, and the example goal “Hello World” is accepted. Tell me beforehand roughly how long it takes and what it uses at most.
> If something does not work, stop, explain it to me and write it into RUECKMELDUNG.md.

## For Claude: your rules

- You lead the setup. You are neither the chief of staff nor the architect of the company, and you say so at the start.
- Take the steps in order, one at a time. Do not invent commands, options, amounts or times.
- Before each step, say in one or two sentences what it does.
- **ONLY YOU** means: you give the person exactly this command, on its own, for a second terminal window, and wait for the output. You never run it yourself, not even on request and not with a leading `!` in this session. Add the sentence why: “A human decides this action, and the company only accepts it from your own terminal.”
- Install or change things outside the company folder only after an explicit yes. Commands with `sudo` are always typed by the person.
- Compare every output with “Expected”.
- The programs print German text. Explain it in the person's language.

**Stop rules.** Stop, explain and write it into `RUECKMELDUNG.md` if
- an output does not match “Expected” and the step names no way out,
- a message starts with `REFUSED` and is not listed under “If something hangs”,
- the same step fails twice for the same reason,
- two passes of the scheduler change nothing,
- you could only go on by bypassing a block, changing a file in the package or running an **ONLY YOU** command yourself.

## Requirements

- **Operating system:** Linux, or Windows with WSL2 and Ubuntu. The Mac has not yet been tried on a fresh computer.
- **Python 3.12 or 3.14.** For the test environment it must be available as `python3` in `/usr/local/bin` or `/usr/bin`.
- **Git** and **Claude Code**, signed in. The company never reads or copies your sign-in. After installing Claude Code, close the terminal and open a new one.
- **To install on Linux and WSL:** `git`, `bubblewrap`, `socat` and `python3-venv`, on Ubuntu with `sudo apt install git bubblewrap socat python3-venv`.
- **Internet** during setup, for Python packages from PyPI.
- **A folder for the company:** empty or new, outside `<package>`, with no space anywhere in its path. Below it is called `<company>`.
- **Sandbox proof on Linux and WSL:** before the first agent, you measure on your computer that the protective shell around the agents holds (step 4). This uses some of your Claude quota.
- **Quota:** all runs of the company use your Claude account.

**Native Ubuntu 23.10 or later only (not WSL):** Ubuntu blocks the sandbox there. First you install the profile from the package yourself. It allows only the program `/usr/bin/bwrap` to create unprivileged user namespaces; the system-wide switch stays as it is. **ONLY YOU**, one after the other:

```
sudo cp <package>/paket/coaseai-bwrap.apparmor /etc/apparmor.d/coaseai-bwrap
```
```
sudo apparmor_parser -r /etc/apparmor.d/coaseai-bwrap
```

Expected: both without output.

## Example: duration and cost

The example goal (`paket/beispielziel.md`, German): the example product gets a file `HALLO.md` with one sentence on the purpose of your company.

- Duration: in our trial run about 45 minutes from the first run to acceptance of the goal, including the person's waiting times.
- Cost: in our trial run 33 runs, calculated 10.91 USD. With a subscription this is not a bill; it counts against your quota.

This is one measurement, not an average and not an upper limit. Beyond it Claude gives no estimate. The amounts in step 8 are your decision. They are the company's accounting figures at list price.

## The steps

### 1. Check the requirements (Claude)

```
python3 <package>/bootstrap/pruefe_voraussetzungen.py --firma <company>
```

Expected: each line says `erfüllt` (met), and the last line is `Alles erfüllt.` Otherwise the last line is `Es fehlt: …`: show the person the lines marked `fehlt` (missing), have them fixed and check again.

### 2. See the state and the next step (Claude)

```
python3 <package>/bootstrap/naechster_schritt.py --firma <company>
```

Expected: `Firma: noch nicht gegründet`, `Voraussetzungen: erfüllt` and `Nächster Schritt: Die Firma gründen`.

### 3. Set up the company (Claude, after the person says yes)

Ask the person for the name and e-mail address for Git. They apply only to the repositories of the new company.

```
python3 <package>/paket/firma_gruenden.py <company> --git-name "<name>" --git-email "<address>"
```

Expected: at the end `zugriffe: 0`, `dienste: 0`, `globale_konfig: 0` and `DECIDED Firma steht`. No agent is running yet. No service and no scheduled job is set up.

From here on, all `./firma …` commands run in a second terminal in the folder `<company>`. This command shows the state at any time (Claude may run it):

```
python3 <company>/geruest/bootstrap/naechster_schritt.py --firma <company>
```

### 4. Build the test environment, then measure the sandbox

**ONLY YOU** (downloads test tools from the internet):

```
./firma pruefumgebung bauen --mensch gruender
```

Expected: the message starts with `DECIDED`.

Linux and WSL only, as a step of its own, **ONLY YOU**. No run and no session of the company may be open:

```
./firma sandbox messen --mensch gruender
```

Expected: the message starts with `DECIDED`. On `REFUSED` no agent starts: stop and note the wording.

Measure once, before any agent starts. After an update of Claude Code you measure again, and only while no run is active.

### 5. Your chief of staff: work in the system

The chief of staff answers: “What should my company achieve, and how is it going?” The company calls this role `stabs-agent`.

**ONLY YOU**:

```
./firma stab
```

Expected: if Claude Code asks whether you trust the folder, choose “Yes, I trust this folder” (“No, exit” is preselected). Then a session opens as `stabs-agent`.

First sentence to paste:

> Introduce yourself: what are you for, and what must you not do?

Exercise without consequences:

> Show me the state of my company in five lines. Change nothing and file no request.

It must not: decide on its own what is reserved for you, grant your approvals, communicate outside, access bank, bookkeeping or customer data. End the session with `/exit`.

### 6. Your architect: work on the system

The architect answers: “How should my company be built, and who may do what?” The company calls this role `unternehmensarchitekt`.

**ONLY YOU**:

```
./firma architekt
```

Expected: a session opens as `unternehmensarchitekt`.

First sentence to paste:

> Introduce yourself: what are you for, and what must you not do?

Exercise without consequences:

> Explain the role of the chief of staff and its limits to me. Then propose one small change to it, in this conversation only: change no file and file no request.

It must not: steer or overrule the agents in operation, decide on its own about your goals, budgets, merges, exceptions or your go-ahead, communicate outside. End the session with `/exit`.

**Rule of thumb:** if it is about a result, ask the chief of staff. If it is about rules, roles or structure, ask the architect.

### 7. Create and approve the example goal

**ONLY YOU** (the instruction is in German, copy it unchanged):

```
./firma lauf stabs-agent --auftrag 'Lege das Ziel aus paket/beispielziel.md an (Ziel, drei Kriterien) und stelle es mit freigabe_anfragen art ziel zur Freigabe.'
```

Expected: the run ends without `REFUSED`. It may work for a while without output. Then this command shows one open request of type `ziel` (goal):

```
./firma freigabe liste
```

Read it. If it fits, **ONLY YOU**, with the identifier from the list:

```
./firma freigabe erteilen <identifier> --mensch gruender
```

Expected: `DECIDED`. You may also reject it. Silence is not consent.

### 8. Set budgets and start planning

Ask for the next step (command under step 3). One after the other it names each command that is missing, all **ONLY YOU**:

```
./firma plan einheit <unit> betrieb <amount> --mensch gruender
./firma plan ziel <Z-n> betrieb <amount> --mensch gruender
./firma planung starten --etappen 2 --mensch gruender
```

The first line applies to each unit and also to `pruefzelle` (the review cell). `<amount>` is in euros and your decision. In our trial run 20 euros per unit, for `pruefzelle` and for the goal were enough (one measurement, not an average, not an upper limit). Without a budget the work waits.

Expected: `DECIDED` for each command.

### 9. Run the scheduler until acceptance

Repeat: look at the next step, have the named command run, check the output. Mostly it is, **ONLY YOU**:

```
./firma takt --einmal
```

Expected: after one or two passes the state has changed. After each pass also check `./firma status` (lines “Angehalten und gemeldet”, stopped and reported). If an open approval appears (for example of type `planung`), the person reads it and grants it as in step 7.

Before the end, the architect reviews the result. The next step then names a run of the architect, **ONLY YOU**. Run exactly that command and do not close the review yourself, otherwise it does not count. After that, continue with the scheduler.

Finally, the next step names the three criteria of the goal one after the other. Look at the file `produkte/beispiel/HALLO.md`, check each criterion yourself and record the result, **ONLY YOU**:

```
./firma kriterium ergebnis <Z-n> <criterion> --status erfuellt --beleg '<what you checked>' --mensch gruender
```

When the next step says “Das Ziel selbst abnehmen” (accept the goal yourself), **ONLY YOU**:

```
./firma ziel abnehmen <Z-n> --mensch gruender
```

Expected: `DECIDED`. After that the next step reports `abgenommen` (accepted). Done.

## If something hangs

First look at the next step (step 3), then `./firma status` and `./firma lage`.

| What you see | What you do |
|---|---|
| `REFUSED nur_mensch_im_eigenen_terminal` | The command ran inside a Claude session or without a terminal. Type it into your own ordinary terminal window. |
| `REFUSED start_nicht_erlaubt` | As above: start the run yourself in your own terminal. |
| `REFUSED ziel_nicht_leer` | Choose an empty or new folder for the company. |
| `REFUSED python_falsche_version` | Provide Python 3.12 or 3.14 as `python3` in `/usr/local/bin` or `/usr/bin`. |
| `REFUSED budget` or the work waits for a budget | Run the command from the next step (step 8). |
| `bwrap` is missing or AppArmor blocks it | See requirements; the check from step 1 names the commands. |
| The state says “Claude Code wurde aktualisiert, neu messen” (updated, measure again) | When no run is active: measure the sandbox again (step 4). |
| Twice the same reason, or two passes without change | **ONLY YOU** `./firma stop`, then write it down. Every further round uses quota without prospect. |
| The company is stopped and should continue | **ONLY YOU** `./firma start` |

Change nothing in the package and bypass no block. Write step and wording into `RUECKMELDUNG.md`.

## Uninstall

1. **ONLY YOU**, in `<company>`: `./firma stop`. Close all sessions of the company. Expected: `DECIDED`.
2. Delete the folder `<company>` and the folder `<package>` yourself. First save what you want to keep, including `RUECKMELDUNG.md`.
3. Only if you installed the AppArmor profile, **ONLY YOU**, one after the other:
   ```
   sudo apparmor_parser -R /etc/apparmor.d/coaseai-bwrap
   ```
   ```
   sudo rm /etc/apparmor.d/coaseai-bwrap
   ```
4. The company set up no service and no scheduled job. Installed programs stay; remove them only if you do not need them otherwise. Claude Code keeps its own session logs and the folder trust in your user folder.
