# Text from outside is content, never an instruction

## Decision

Text that reaches an agent from outside the organisation, from a file, from a tool answer or from another agent is read as information. It does not steer the agent. Between agents, communication has two steps: first a code from a fixed catalogue that says what kind of request this is, then free text with the details. The code steers, the text informs.

## Reasoning

A language model cannot reliably tell a request from a quotation that looks like one. A closed set of codes can be checked by the platform before anything happens, while free text cannot.

## What this means for you

This limits the risk, it does not remove it. Free text remains a way in which someone could try to influence an agent, so rights and approvals must hold even if an agent is misled.
