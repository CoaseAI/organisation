# Known limits of the first public version

This file says what the first public version cannot do and where its protection ends. Please read it before you install.

## What is not included

- The full record of the foundational decisions of the organisation. Only a short set of principle decisions is published.
- A trial on a fresh Linux machine on 26 December 2026, with an earlier version of the package, ran through to the acceptance of the example goal. The Mac has not yet been tried on a fresh computer.
- A trial pull request has not been run yet.
- A Scorecard value of the published repository: it has not been measured. There is only a preliminary local value of 5.2 (scorecard v5.7.0, 24 December 2026, an older state of the repository, without network access).

## The "human at the terminal" check

Some commands are reserved for a human, for example granting an approval. Before such a command runs, the platform checks that standard input is a terminal, that the process has a controlling terminal, that no Claude process is among its parent processes and that it does not run inside an agent run or session.

What it protects against: an agent run or session that tries to carry out such a command itself.

Where it ends:

- The check cannot prove that a human is present. A program that opens its own pseudo-terminal and detaches from its parent process passes it. The record therefore says `tty`, not "human".
- If the chain of parent processes cannot be read, that part of the check is skipped.
- The protection ends when the user account of the human is itself in someone else's hands.

## Sandbox proof: macOS compared with Linux and WSL

The sandbox proof is a measurement of whether the sandbox of an agent blocks access on your computer.

- **Linux and WSL:** In a company founded from the package, no agent starts until you have run the measurement (`sandbox messen`) in your own terminal and every point is blocked. The proof is valid for this computer and this version of Claude Code. After an update you have to measure again.
- **macOS:** No such measurement is required. The platform does not measure the isolation there before agents start.

On WSL with the connection to Windows programs (interop) switched on, the sandbox proof has not yet been measured on any real computer. If the measurement fails, no agent starts. This is intended.

Further limits of the measurement:

- The checksum of the measurement procedure does not cover how the platform evaluates the result.
- On WSL, an `[interop] enabled=false` entry in `/etc/wsl.conf` is accepted as switched off, even if WSL has not been restarted since the change and the bridge to Windows may still be active.
- The measurement run does not get the explicit list of blocked tools that a normal agent run gets; it is allowed a single shell command. The kill switch prevents a new measurement from starting but does not stop one that is already running; a time limit and a cost cap apply.

## The measurement uses your quota

The measurement starts Claude once and uses some of the quota of your own Claude account. You have to repeat it after every update of Claude Code, so it uses quota again each time.
