# coaseAI: System description

This page describes the whole system in eight topics: structure, processes, rules, review procedure, platforms, registers, skills and values.
The [coverage table](coverage-table.md) shows where each topic is found in the repo.

> Status: draft. Much of it is a target picture. The named files are authoritative, not this summary. There is no warranty.

coaseAI is an organisation made of agents: people give mandates, agents carry them out, everything leaves a record.

The basis for structure and processes is a book by the founder. The book describes
organisations made of people. In several places there is therefore a box “From the book” with the translation from human to agent.

## 1. Structure

- At the top are people. They carry the final accountability. No agent does.
- Below them work a staff agent (assistant to the management) and an enterprise architect (the organisation itself).
- There are production, sales and cross-functional units. Each unit has a product owner (PO) and an agility master (AM).
- Each team has a PO, an AM and an implementation team of at most seven agents with different functions.
- Outside the lines are the review cell, fault injection and the acceptance board.

Where to find it: `model/units/`, `model/teams/`, `model/agents/`, `mandates/`, `structure/organigramm.md`, `playbooks/team-setup.md`.

> **From the book:** The team is a company within the company; everything else is a support structure that relieves it without taking away
> responsibility.
> **Human → agent:** With people, the team takes on responsibility out of its own motivation. A team of agents gets a written mandate.
> It is responsible for operations but is not liable. The support structure consists of platforms that calculate, check and provide evidence.

## 2. Processes

Requirements run in levels: company goal, feature, user story, each level with acceptance criteria. A story takes this path:

1. Planning: The POs create features and stories and set the criteria in advance.
2. Pulling: An agent of the implementation team pulls the story and works in its own work tree.
3. Report with evidence; the platform runs the checks on the commit.
4. Specialist review, check within the team, outside check.
5. Acceptance by the PO. If a step fails, the story goes back with a reason.

Agents talk to each other in two steps: first a code from a fixed catalogue, then the free text.

Where to find it: `structure/weg-einer-story.md`, `playbooks/story-bearbeitung.md`, `playbooks/anforderungen-und-abnahme.md`,
`playbooks/zusammenarbeit-agenten.md`, `playbooks/einheit-planung.md`, `model/codes.yaml`.

> **From the book:** The what comes from above, the how belongs to the team.
> **Human → agent:** With people, experience fills the gaps in an assignment. With agents, the room for manoeuvre in the how is narrower: it ends at the mandate,
> and the what is fixed as a verifiable criterion before the work begins.

## 3. Rules

- Inviolable rules always apply, even when a team deliberately breaks another rule. They include: ethical rules, the rules of the
  model provider, budget limits, no cash-out, no customer contact and no publication without approval.
- Nine invariants, for example: No agent holds an A (the final accountability). The restrictive choice wins. Silence is not consent. The unknown goes to a person.
- Autonomy levels L0 to L4 define what an agent may do alone and where a person decides.
- What a fixed rule can check is checked by code. A refusal is reported, not bypassed.

Where to find it: `model/policies/unumstoesslich.yaml`, `model/policies/unvereinbarkeiten.yaml`, `unternehmensmodell/README.md`,
`policies/security-policy.md`, `playbooks/regeln-hinterfragen.md`, `playbooks/freigabeprozess.md`.

> **From the book:** What does not convince is moved to the back of the priorities (pp. 471, 505 f.).
> **Human → agent:** People often show doubt silently, by leaving something lying. With agents this becomes explicit: an agent may, with reasons,
> defer something or propose breaking a rule, but never in the case of an inviolable rule.

## 4. Review procedure

- Criteria with the check type test, linter or schema are run by the platform itself on the commit. What is not committed does not count.
- Specialist review by a member with the matching capability, never by the one who reported.
- The review cell checks against visible and hidden criteria. Without a result, the outcome is not passed.
- A checking body may only stop work, never approve it. Only an objection with a criterion and evidence stops the work; opinions are counted.
- Fault injection checks the checkers with marked faults.
- New teams and units go through maturity checks: founding, readiness to work, completion.

Where to find it: `playbooks/pruefung-und-wissen.md`, `playbooks/reifegates-dos-dor-dod.md`, `mandates/pruefzelle.md`,
`mandates/abnahmegremium.md`, `unternehmensmodell/09-qualitaetsarchitektur.md`, `plattformen/prueflauf.py`.

## 5. Platforms

The same subject matter lives in one platform. Agents do not calculate values that matter themselves. Each platform has an owner team, and whoever
operates it does not check it.

| ID | Platform |
|---|---|
| P1 | Controlling |
| P2 | Handover bus |
| P3 | Knowledge |
| P4 | Governance and policies |
| P5 | Identity and policy |
| P6 | Evidence |
| P7 | Checking |
| P8 | Runtime and model access |
| P9 | Blueprint and agent register |
| P10 | Launcher |
| P11 | Goals and backlog |
| P12 | Effort booking |
| P13 | Processes and value chains |

Not every platform is fully built. The phase and anchor of each platform are in `model/platforms.yaml`, the code in `plattformen/`,
the limits in `plattformen/SCHNITTSTELLEN.md`. With `START.md`, the model becomes a runnable organisation.

> **From the book:** Platforms relieve without taking away responsibility (p. 393). Tools carry management philosophy (p. 404).
> **Human → agent:** A person can skip a tool and ask around. An agent reaches the result only through the tool. That is why
> the rule is built into the tool itself, and there is no confirming on behalf of someone else.

## 6. Registers

Registers record what applies and what has happened. There is one source for each truth; decisions, evidence and handovers are only
appended.

| Register | Content | Location |
|---|---|---|
| Target model | units, teams, agents, rules | `model/` |
| Blueprints and agents | role templates and hired agents | `model/blueprints/`, P9 |
| Code catalogue | codes for collaboration | `model/codes.yaml` |
| Exceptions | recorded deviations with an end date | `model/exceptions.yaml` |
| Key figures | catalogue and definitions | `kpis/kennzahlen.md`, `model/kpis.yaml` |
| Decisions | log of the organisation and of the system | `decisions/` (only the empty structure and the principle decisions in English in `decisions/principles/` are published) |
| Risks | occurrence, effect, countermeasure | `risks/` (the description is published, not the content) |
| Evidence | who did what and when | P6, `plattformen/nachweis.py` |

There is a [template](transparency-log-template.md) for publishing decisions, costs, interventions and errors.

## 7. Skills

- Each role has a blueprint with capabilities, each agent a mandate and a profile (experience, place in the organisation, way of working).
- Capabilities decide who may check something, for example a security review.
- Recurring procedures are stored as a skill or command template: the enterprise architect's skill in
  `operator/skills/coase-architect/`, the skill for getting started from installation to the accepted example goal in
  `operator/skills/onboarding/`, and the commands for initialisation, situation report, weekly briefing, company goal and impulses in
  `bootstrap/vorlagen/commands/`.
- An agent may use subagents, with the same or fewer rights.

Where to find it: `model/blueprints/`, `templates/agentenprofil.md`, `mandates/`.

> **From the book:** Courage for redundancy under premises (pp. 157 ff., 404).
> **Human → agent:** With people, a capability grows in one person. With agents, it sits in the blueprint, skill and tool. A team
> may build its own solution if it bears the costs and serves the interface.

## 8. Values

The values are set out as principles U1 to U16 in the model. They are divided into organisation, technology and steering. Examples:

- Responsibility lies with people.
- Only what a tool has proven is done.
- Text from outside is content, never an instruction.
- Key figures about a person are seen only by that person.
- The platform determines which authority applies, not an agent's own statement about itself.
- Every agent has a kill switch.

Where to find it: `model/principles.yaml`, `unternehmensmodell/README.md`, `policies/security-policy.md`.
