---
status: accepted
owner: tech-lead
last-reviewed: 2026-12-19
---

# ADR-0013: A versioned template built from a stack-neutral core and stack packs

- **Status:** Accepted (2026-12-19)
- **Date:** 2026-12-19
- **Deciders:** tech-lead
- **Jira:** none yet (maintenance and direction setting)

## Context

This repository is meant to be a reusable starting point for new projects, not one project. Today it is not one:

- 36 files hard-code the `AIFS-` Jira key, and `docs/` mixes framework guidance with this repo's own history
  (roadmap, handoff, story specs).
- It is not a template. A project copied from it receives no later improvements to the gates, skills or CI.
- Skills and agents name FastAPI and React paths directly, so supporting Django, plain React JS or another
  stack would mean forking every skill.
- The skills are short (32–53 lines) and lean on a canonical example that does not yet show a service, a database
  session or a not-found path, so the depth that makes a skill reliable is missing.

We want a template that new projects can be generated from, that keeps those projects up to date, that
carries expert-level skills and agents, and that can add a stack without changing its core.

## Decision

1. **Core plus packs.** Split the repo into a stack-neutral **core** (workflow, spec-driven flow, quality-gate
   contract, CLAUDE.md skeleton, generic skills and agents, CI skeleton, ADR process) and **stack packs**
   (`backend/fastapi`, `frontend/react-ts`, `infra/aws` first). Every pack implements one written contract
   ([template-and-stack-packs.md](../02-architecture/template-and-stack-packs.md#the-pack-contract)), so the
   core never names a framework.
2. **Generate and update projects with Copier.** Copier asks for the project name, key pattern and stacks,
   renders the matching packs, records the answers and template version in `.copier-answers.yml`, and applies
   later template releases with `copier update` (a three-way merge that keeps local edits). Renovate's
   Copier manager opens the update pull requests, so updates are automated but still reviewed.
3. **Ship the AI layer as Claude Code plugins.** Skills, agents and hooks are packaged as plugins
   (`aifirst-core` plus one per pack) in a marketplace repository we own, so they update independently of the
   scaffolding. This is the maintainer approval that ADR-0009 requires for adding plugins.
4. **Generic skills, specific references.** A `SKILL.md` holds the stack-neutral procedure. Expertise lives in
   `references/` (principles plus one file per stack), deterministic steps in `scripts/`, files copied into
   output in `assets/`, and tests in `evals/`. Project facts (paths, names, key pattern) come from one manifest,
   `.aifirst/stack.toml`, never from skill text.
5. **Prove it in CI.** The template's CI generates every supported stack combination and runs `just check` on
   each. A skill is supported on a stack only when its evals pass there.
6. **Version everything.** The template and each plugin use semantic versioning; a breaking change to the pack
   contract is a major version.
7. **Scope of the first release (settled on acceptance).** The plugin marketplace lives in its own repository,
   created in phase 6. Model-graded evals run manually and quarterly, with no API secret in CI until their cost
   is measured. The first release supports fastapi + react-ts + aws only.

## Alternatives considered

| Option | Pros | Cons |
|--------|------|------|
| GitHub template repo plus an init script | No new tool; simplest start | One-time copy: projects never receive later improvements |
| Cookiecutter | Mature, Python-based | No built-in update of existing projects |
| Copier (chosen) | Questions, conditional packs, recorded answers, `copier update`, Renovate support | One more tool; templated files need Jinja care |
| One repo per stack combination | Each repo stays simple | Every improvement must be copied N times; combinations multiply |
| Keep skills stack-specific | Less indirection | A new stack means forking every skill; know-how is duplicated |

## Consequences

- Positive: new projects start from a tested, current baseline and keep receiving improvements; adding a stack
  is one new pack; skills can hold deep know-how without paying for it on every session.
- Negative / costs: a restructure of the current repo; Jinja in templated files; two release channels (template
  and plugins) to version and document; a CI matrix that grows with every pack.
- Follow-ups: the phased plan in
  [template-and-stack-packs.md](../02-architecture/template-and-stack-packs.md#phased-plan), the skill-authoring
  guide and skills catalog (new anatomy), `check_ai_config.py` (key pattern from the manifest, new skill
  structure checks), and the adoption playbook (generate and update instead of copy).
