---
name: adr-new
description: Create the next-numbered Architecture Decision Record from the template and fill it in. Use when a choice changes the architecture, a tool, a convention or the AI operating model and its reasons need to be written down.
argument-hint: "[decision title]"
disable-model-invocation: true
---

# New ADR

**Canonical example to copy:** `docs/adr/0013-template-core-and-stack-packs.md`. ADRs state the *why* and the
alternatives; the docs state the *what* (`docs/README.md`, "One fact, one place").

## Steps

1. **Create it:** `just adr-new <title>` (for example `just adr-new Use Postgres for storage`). It numbers the
   file after the highest existing ADR, dates it today, marks it `Proposed`, and prints the path. It never
   overwrites a file. Do not number or name the file by hand.
2. **Context:** the forces behind the decision: constraints, the problem, why now. Facts, not advocacy.
3. **Decision:** the choice in one or two sentences, then only the detail needed to apply it.
4. **Alternatives considered:** at least two real options in the table, each with honest pros and cons. An
   ADR with one option is an announcement, not a decision.
5. **Consequences:** positive, negative or costly, and the follow-ups (docs, rules, skills, CI to update).
6. **If it changes a convention,** update the matching doc, `.claude/rules/*` file and skill in the same
   change (`docs/03-ai-first/md-governance.md`).
7. **Verify:** `just check` (the link checker covers the new file). Leave `Status: Proposed` and
   `status: draft` for the maintainers: a person sets them to `Accepted` and `accepted` when they approve.

## Done when

The ADR has a title, a context, a decision, at least two alternatives and the consequences; every link in
it resolves; and `just check` passes.

## Never

Renumber or rename an existing ADR, or edit one that is `Accepted`. To change a decision, write a new ADR and
mark the old one `Superseded by ADR-NNNN`. Do not put secrets or customer data in an ADR (ADR-0009).
