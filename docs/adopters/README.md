---
status: accepted
owner: tech-lead
last-reviewed: 2026-12-26
---

# Adopter Guide

Everything someone needs to read **before** adopting this framework, in small modules. The docs elsewhere
describe the design; these pages describe how to use it.

## Reading order

| # | Page | Answers |
|---|------|---------|
| 1 | [README](../../README.md) | What is it, and what do I get? |
| 2 | [Tech stack](tech-stack.md) | Which languages, libraries, package managers and tools does it depend on? |
| 3 | [Repository layout](repository-layout.md) | Where does each thing live? |
| 4 | [Commands](commands.md) | What do I type to set up, run, check and initialise? |
| 5 | [INSTRUCTIONS](../../INSTRUCTIONS.md) | What are the steps, in order, from template to first story? |
| 6 | [Adoption playbook](../11-adoption-playbook.md) | How do I decide, roll out and protect quality? |

## Go deeper

| I want to... | Read |
|--------------|------|
| Learn by doing, lab by lab | [Start here](../00-start-here.md) |
| Understand the architecture | [Architecture overview](../02-architecture/overview.md) |
| Know the quality bar | [Quality gates](../05-quality-gates.md) |
| Understand how the AI is kept safe and cheap | [AI-first](../03-ai-first/context-strategy.md) and [governance](../03-ai-first/ai-access-governance.md) |
| Work from Jira stories | [Jira workflow](../04-spec-driven-development/jira-workflow.md) |
| Set up a machine | [Setup guides](../10-setup/README.md) |
| See why a decision was made | [ADRs](../adr/0000-template.md) |
| Browse every document | [Docs map](../README.md) |

## How these docs are kept honest

- No Markdown file in the repository may exceed 500 lines; a test fails when one does. Split by topic instead.
- The [commands](commands.md), [layout](repository-layout.md) and [tech stack](tech-stack.md) pages are checked
  against the `justfile`, the tracked files and the dependency manifests, so they cannot silently go stale.
- One fact has one home. These pages link to the owner of a fact rather than copying it.
