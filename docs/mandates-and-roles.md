# Mandates and roles

This page explains who does what in the organisation. It is a reading aid. What is binding are the mandates under `mandates/` and the model under `model/`.

## Basic terms

- **Role:** the template for an agent (called a “blueprint” in the model, under `model/blueprints/`). It defines what the agent exists for and what it may do.
- **Mandate:** the written assignment of an agent or team (under `mandates/`): what it may do alone, what needs an approval, what is off limits.
- **Autonomous, approval, off limits:** Autonomous means the agent acts on its own. Approval means a human decides. Off limits means the agent does not do it.
- **Founder:** the human who leads the organisation and approves the mandates. Beside the founder stands a second human instance as a counterweight, the “sparring”.

A mandate grants no rights by itself: rights come from the role and the tool profile. Going down, a mandate only gets narrower. No agent carries the
ultimate responsibility; it lies with humans.

## Structure

The organisation consists of units, a unit of teams, a team of agents. A team always has a product owner (PO), an agility master (AM)
and an implementation team of at most seven agents. A unit has a tandem of unit PO and unit AM. Above them are the humans.

The PO states the What and accepts the result. The implementation team pulls its tasks and decides on the How. The agility master checks whether the work
followed the rules. No one reviews or accepts their own work.

## Roles in the team

### `team-po`: product owner of a team

Plans the team's work and sets the frame, for example in terms of time. The product owner defines the acceptance criteria before the work begins, tracks risks
and accepts the content of a result once its quality has been checked. The product owner does not implement.

### `team-teamcoach`: agility master of a team

The agility master is the role for the quality of the way of working, not for the content. This makes it the counterweight to the product owner.

- **What it checks:** quality, processes, compliance with the policies and security. For example: were the relevant policies read before the work?
- **When:** it carries out the check within the team before a result goes to acceptance. It must not be the author, and an open objection stops the check.
- **Getting help:** it can commission a specialist from the cross-functional area to look at an interim or final result.
- **Learning:** it secures the team's risk process and takes part in the retrospective. Lessons are recorded there together with the place where they take effect.
- **Autonomous:** check processes and consultations, ask specialists, report overload, propose corrections.
- **Needs an approval:** request a maturity assessment, change team rules, accept a risk.
- **Off limits:** setting the result of a maturity assessment, imposing consequences on a team, building metrics about individual members.

## Roles in the unit

### `einheit-po`: product owner of a unit

Translates the goals into features: states the What, defines the acceptance criteria and accepts the features. The unit PO prioritises the teams, resolves
dependencies and reports on the unit. The unit PO does not interfere with the How of the teams.

### `einheit-teamcoach`: agility master of a unit

Is unit coach and agility master at once. Works with the agility masters of the teams so that all teams keep to the policies, quality standards and
norms, and leads by supporting the teams.

- **On the system of the teams:** it evaluates findings across teams, detects deviations, watches for different perspectives in the teams and proposes
  replacing recurring judgements with fixed rules.
- **Together with the unit PO:** both form the control room of the unit and decide internal cases within narrow limits checked by the tooling.
- **Off limits:** setting the result of a maturity assessment, imposing consequences, judging individuals or their feelings.

## Further roles

### `stabs-agent`: staff agent

Assistant to the management, that is, to the founder and the sparring. It decides on its own only within a given frame and according to given
criteria.

### `unternehmensarchitekt`: enterprise architect

Works on the system of the organisation: model, roles, rules and platform concepts. It agrees to new versions of the organisation within the frame. Outside the
frame the founder decides. It does not steer any agents of the running company.

### `organisationsentwickler`: implementation of the organisation

Implements changes to the model, mandates, platform code, bootstrap and documentation, with tests. It never changes the running company itself.

### `spec-autor`: author of the specification

Writes and changes sections of the A2A extension (Agent-to-Agent) against acceptance criteria set in advance.

### `referenz-implementierer`: reference implementation

Implements the specification as code and tests it itself. It never sets its own acceptance criteria.

### `konformitaetspruefer`: conformance

Builds and maintains the test collection that checks artefacts of the specification against fixed rules, and reports findings.

### `plattform-entwickler`: platform and security

Builds and runs the platforms, that is, the scripts and servers through which agents work.

### `reparatur-agent`: fault repair

Looks for the cause of failed runs in its own unit and fixes only small things, one file per change proposal.

### `scout`: watching the environment

Reads the trade press, standardisation, regulation and competition and provides pointers with verified sources. It never communicates externally.

### `controller`: controlling

Plans, forecasts, compares target and actual and settles accounts. It creates reports and statements as drafts; it publishes a correction only with approval.

### `governance-referent`: policies and quality processes

Maintains the policies and quality processes of the organisation. It drafts them; a policy only becomes binding with approval.

### `vertrieb-referent`: market and sales

Researches, drafts content and maintains contacts. Everything that goes outside needs an approval.

### `support-triage`: triage of requests

Sorts requests into a fixed list and drafts answers from reviewed building blocks. A customer's text reaches no other agent.

### `pruefer`: review cell

Reviews results against visible and hidden criteria. A reviewer can stop with an objection, but cannot approve anything.

### `fehlerinjektion`: testing the reviewers

Injects marked faults and measures whether the review points find them. It does not judge any work of the lines and does not tamper with markings.

### `abnahmepruefer`: acceptance panel

Reviews new teams and units at founding, readiness for work and completion, each member from its own point of view. A human sets the result.

### `chaos-agent`: disruption tests

Disrupts the running system with approved types of disruption and checks whether the safeguards work.

## Mandates

Each section names whom the mandate applies to, what it is for and its most important limit. No agent holds the drafts under `mandates/backup/` and
`mandates/entwuerfe/`, so they do not belong to the list of mandates.

### `mandates/team-muster.md`: template for every team

Applies to teams without a mandate of their own. A team delivers a service or part of a service. Merging into the main branch, deployment and every answer to
customers need an approval. Off limits are, among other things, access to the content of customers' data, altering evidence and promises about deadlines or prices.

### `mandates/einheit-a-tandem.md`: tandem of the unit for the core

Unit PO and unit AM of the unit responsible for the specification and reference implementation of the A2A extension. It relieves the teams without taking
responsibility away from them, and serves further units as a model. Everything that goes outside or moves money needs an approval.

### `mandates/einheit-o-tandem.md`: tandem of the organisation unit

Responsible for new versions of the organisation as a product. A version only enters the running company after the architect has agreed and after planning.
The tandem never changes the running scaffold.

### `mandates/o1-organisation.md`: team “Organisation as a product”

Implements changes to the model, mandate drafts, platform code, bootstrap, tests and documentation. Off limits are changing the running company,
publishing and its own acceptance criteria.

### `mandates/stabs-agent.md`: staff agent

Keeps the register of mandates, collects open approvals, writes reports and coordinates the units. Every change to a mandate and every message to the
outside needs an approval; the only exception is narrowly limited and requires a go given in advance by a human.

### `mandates/unternehmensarchitekt.md`: enterprise architect

Maintains the target model, the mandates, the roles and the platform concepts. It cannot change its own mandate.

### `mandates/q1-controlling.md`: controlling and finance

Recording receipts, preparing invoices, forecasting cash flows, managing deadlines, planning and settlement. Triggering payments and signing
contracts are off limits.

### `mandates/governance-team.md`: governance

Maintains policies and quality processes and measures whether the policies are effective. A new binding policy needs an approval. The team does not review
its own platform.

### `mandates/q3-plattform.md`: platform and security

Runs and secures the running platforms. Development takes place in the organisation unit. Reading secrets and altering evidence are off limits.

### `mandates/abnahmegremium.md`: acceptance panel

Reviews new teams, units and structures at three points in time and repeats the completion review after a model change. It does not set the result
itself, and it does not correct work results.

### `mandates/chaos-team.md`: chaos team

Tests whether the mechanisms of the organisation work under disruption. Disruptions with external effect or affecting customer data, money, evidence and backups are off limits.

### `mandates/markt-vertrieb.md`: market and sales

Finding target customers, preparing conversations, drafting content, maintaining contacts. Every message to the outside, every publication and every
statement about prices needs an approval.

### `mandates/reparatur-agent.md`: fault repair per unit

Fixes small faults in checklists, skills, prompts and scripts of its own unit. It does not touch mandates, criteria, platforms or policies.

### `mandates/pruefzelle.md`: review cell

Stands outside the lines. It reviews results of all lines, produces findings and can raise objections. It may not approve anything or correct anything itself. From the detailed log it names only the location, never the wording.

### `mandates/fehlerinjektion.md`: fault injection

Stands outside the lines. It uses known, marked faults to measure whether the review points find what they are meant to find. Faults without a marking and faults
in production are off limits.
