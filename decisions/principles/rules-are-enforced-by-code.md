# What code can check, code checks

## Decision

A rule that can be checked by fixed program logic is checked by the platform, not left to the judgement of a model. Agents act through tools, and a tool either carries out a request or refuses it with a reason. An agent reports a refusal and does not work around it.

## Reasoning

A model can overlook an instruction or be talked out of it. A fixed check gives the same answer every time. Model-based review is still useful for finding new problems, and once a problem is understood it can be turned into a fixed check that keeps catching it.

## What this means for you

A rule written only in a document is weaker than a rule built into a tool. Not every rule is built into a tool, so treat the documents as intent and the code as what is actually enforced.
