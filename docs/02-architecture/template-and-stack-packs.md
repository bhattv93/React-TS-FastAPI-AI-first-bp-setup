---
status: draft
owner: tech-lead
last-reviewed: 2026-12-19
---

# Template Architecture: Core, Stack Packs and the AI Layer

The design behind [ADR-0013](../adr/0013-template-core-and-stack-packs.md). It turns this repository into a
versioned template that generates new projects, keeps them updated, and can add stacks without changing its
core. Nothing here is built yet; the [phased plan](#phased-plan) says in what order it will be.

## Tenets

1. **Extensible by default.** The core names roles (API layer, data layer, client layer), never frameworks.
   A new stack is a new pack, not an edit to the core.
2. **Updatable, not copied.** A generated project keeps receiving template and AI-layer improvements through
   reviewed pull requests.
3. **Generic skills, expert references.** Procedures stay stack-neutral; deep know-how sits in reference files
   that load only when needed.
4. **Deterministic where it can be.** Anything a script can check or generate is a script, not prose.
5. **Proven, not claimed.** Every stack combination is generated and gated in CI; every skill has evals.
6. **Placeholders, not project facts.** Names, paths and the work-item key pattern come from answers and a
   manifest, never from hard-coded text.

## Template repository layout

```text
copier.yml                    questions, pack selection, post-generation tasks
template/
├── core/                     always rendered: justfile skeleton, CLAUDE.md skeleton, docs, CI skeleton,
│                             ADR process, spec templates, .aifirst/stack.toml
└── packs/
    ├── backend/fastapi/      later: django/, nestjs/ ...
    ├── frontend/react-ts/    later: react-js/, vue/ ...
    └── infra/aws/            later: azure/, gcp/
plugins/                      the AI layer, published to our plugin marketplace
├── aifirst-core/             generic skills, agents, hooks
└── aifirst-<pack>/           per-pack references, scripts, assets, evals, review checklists
tests/template/               generates every stack combination and runs `just check` on each
```

The repo's own history (roadmap, handoff, AIFS specs) moves out of `template/`, so a generated project starts
with an empty `docs/specs/` and a blank roadmap.

## The pack contract

A pack is complete when it provides all of the following. The template's CI checks each item.

| Area | A pack must provide |
|------|---------------------|
| Recipes | The `just` recipes the core calls: `lint-<side>`, `test-<side>`, `dev-<side>`, plus `api-gen` (API producer and consumer), `db-up` and `db-new` (data layer) |
| Gate | Its part of `just check`, with the shared thresholds (coverage ≥ 80%, zero lint and type errors) |
| Rules | Path-scoped `.claude/rules/<side>/*.md`, each ≤ 60 lines |
| Instructions | A `<side>/CLAUDE.md` ≤ 100 lines |
| Canonical example | One small real feature end to end (for a backend: migration, model, service, route, tests), deletable with `just remove-example` |
| Skill material | `references/<pack>.md`, scripts and assets for each core skill it supports |
| Review lens | A checklist reference that the generic reviewer agent loads for this side |
| Evals | Trigger and output evals for each supported skill on this stack |
| CI | Its workflow fragment, wired into the core `gate` job |
| Manifest entries | Its keys in `.aifirst/stack.toml` |

## The project manifest

Every generated project has one file that skills, agents, hooks and scripts read instead of guessing:

```toml
# .aifirst/stack.toml (rendered by Copier; edited by hand only for overrides)
[project]
name = "orders-portal"
work_item_pattern = "[A-Z]{4}-\\d{4}"   # used by branch checks, commit lint and the AI-config lint

[stacks]
backend = "fastapi"
frontend = "react-ts"
infra = "aws"

[paths]
backend = "backend"
frontend = "frontend"
```

## Skill anatomy

```text
skills/new-api-endpoint/
├── SKILL.md            stack-neutral procedure, ≤ 200 lines: contract → failing test → service → route
│                       → regenerate client → gates. Step 1: read .aifirst/stack.toml, open the matching reference
├── references/
│   ├── principles.md   stack-neutral expertise: REST design, errors, pagination, idempotency, versioning
│   ├── fastapi.md      from the fastapi pack: Pydantic v2, async sessions, dependency injection pitfalls
│   └── django.md       from the django pack: DRF serializers, viewsets, ORM traps
├── scripts/            deterministic checks and generators, one per pack where they differ
├── assets/             files copied into output (per pack)
└── evals/              trigger.json (should and should-not trigger) and evals.json (output tasks)
```

Rules for the know-how, following Anthropic's skill best practices:

- `SKILL.md` stays under 200 lines (500 hard) and links every supporting file with a "read when…" instruction.
- References are one level deep; any reference over 100 lines starts with a table of contents.
- Expertise is written as decisions, not facts: when to choose what, known failure modes, anti-patterns, and one
  worked example each. Only what a strong model would not already know.
- Fragile, low-freedom steps (migration safety, spec validation, AC tracing) are scripts with clear errors.
- Fixtures in evals are synthetic. Nothing from a real project, per ADR-0009.

## Agent anatomy

Agents stay generic and read-only. A reviewer such as `backend-reviewer` reads `.aifirst/stack.toml`, then loads
the active pack's review checklist from the plugin. Adding Django adds a checklist, not a new agent. Each agent
keeps a pinned model and `maxTurns` (ADR-0011).

## Update channels

| What | Channel | How a project receives it |
|------|---------|---------------------------|
| Scaffolding: code skeleton, CI, docs, config | Copier template releases (git tags) | Renovate's Copier manager opens a PR running `copier update`; a human reviews it |
| AI layer: skills, agents, hooks | Plugin marketplace releases | Projects enable `aifirst-core` and their packs' plugins in `.claude/settings.json` and take marketplace updates |

## Evaluation framework

Three tiers, from free to costly:

1. **Structural (every PR, no AI calls).** `check_ai_config.py` gains: links inside a skill resolve, references
   one level deep, a table of contents on long references, no backslash paths, every auto-invoked skill has
   `evals/trigger.json`, and a freshness stamp so a changed description without refreshed evals fails.
2. **Trigger and description optimisation.** For auto-invoked skills only: about 10 prompts that should trigger
   and 10 near-misses, including cross-negatives between skills. The `skill-creator` plugin's `run_loop.py`
   tunes the description against a held-out set; a change is kept only if the held-out score improves (target
   ≥ 90%).
3. **Output and agent evals.** Two to three realistic tasks per skill and pack, run in a throwaway worktree,
   graded by scripts (`just check` green, expected files) and a grader agent, compared with and without the
   skill. Reviewer agents are scored on diffs with planted defects (recall, false alarms, output format);
   `spec-verifier` on cases labelled covered, weak or missing.

Tiers 2 and 3 spend tokens, so they run on demand (`just eval-skills [name]`) and on labelled pull requests
that touch skills or agents. Results are summarised in a committed scorecard; raw runs are not committed.
`skill-creator`'s trigger runner reads a pipe with `select.select`, which may not work on native Windows;
verify early and fall back to WSL or Linux CI.

## Phased plan

1. **Decide.** Accept ADR-0013; freeze the pack contract and manifest format above.
2. **Harden today's skills (no restructure).** Migration safety script and expand/contract reference; spec and
   AC-trace scripts; a worked endpoint example; structural lint tier. These carry over unchanged into the packs.
3. **Restructure.** Move files into `template/core` and the `fastapi`, `react-ts` and `aws` packs with no change
   in behaviour; replace hard-coded names and the key pattern with Copier answers and the manifest; move this
   repo's history out of the template.
4. **Generate and test.** Add `copier.yml`, the combination matrix in CI, and `just remove-example`.
5. **Generic skills and agents.** Rewrite skills into the procedure-plus-references shape with deep references;
   make reviewers load pack checklists; add trigger, output and agent evals.
6. **Publish the AI layer.** Package `aifirst-core` and the pack plugins in our marketplace; wire Renovate for
   template updates.
7. **Pilot.** Generate the sample project repository, run one story through spec → implement → PR, and turn
   every manual fix into a template issue.
8. **Extend.** Add a Django pack (and later a React JS pack) as the test that the core truly stays neutral.

## Resolved questions

Settled when ADR-0013 was accepted (2026-12-19):

- **Plugin marketplace:** a dedicated repository, created in phase 6.
- **Eval runs:** manual (`just eval-skills`) and quarterly; no API secret in CI until the cost is measured.
- **First release:** fastapi + react-ts + aws only.
