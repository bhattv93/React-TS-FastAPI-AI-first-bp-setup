---
status: draft
owner: tech-lead
last-reviewed: 2026-12-26
---

# Skill trigger evaluation results

Run on 2026-12-26 with `sonnet` through `just skill-evals`. Prompts live in `.claude/skills/<name>/evals/trigger.json`; how to read them is in [skill-authoring-guide.md](skill-authoring-guide.md). A model-invocable skill must fire for its prompts and stay silent for near-misses; a manual-only skill must never fire on its own.

**Overall: 89.6% correct** (target 90%).

| Skill | Correct | Total |
|-------|---------|-------|
| `adr-new` | 3/3 | 3 |
| `generate-tests` | 5/6 | 6 |
| `implement-from-spec` | 3/3 | 3 |
| `jira-story-to-spec` | 3/3 | 3 |
| `new-api-endpoint` | 5/6 | 6 |
| `new-db-migration` | 6/6 | 6 |
| `new-react-component` | 6/6 | 6 |
| `new-react-page` | 3/6 | 6 |
| `pr-ready` | 3/3 | 3 |
| `security-triage` | 6/6 | 6 |

## Misses

- `generate-tests` should fire: "Nothing covers the helpers in the utils folder. Add tests for them." (called `no skill`)
- `new-api-endpoint` should fire: "I need a POST endpoint that creates a project, with its schemas and tests." (called `no skill`)
- `new-react-page` should fire: "Add an Orders page at /orders that loads its data from the API." (called `no skill`)
- `new-react-page` should fire: "Create a new screen for the user profile, with a route." (called `no skill`)
- `new-react-page` should fire: "Add a /reports route and a page that shows the report list." (called `no skill`)
