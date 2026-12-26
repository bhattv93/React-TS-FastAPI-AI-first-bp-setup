---
status: accepted
owner: tech-lead
last-reviewed: 2026-12-26
---

# Commands Reference

Every command is a `just` recipe, run from the repository root. `just` (or `just default`) lists them all.
A test fails if a recipe is added to the `justfile` and missing here.

## Initialise

| Command | What it does |
|---------|--------------|
| `just setup` | Installs backend and frontend dependencies and the git hooks. Run once per clone |
| `just setup-backend` | `uv sync` in `backend/` |
| `just setup-frontend` | `pnpm install` in `frontend/` |
| `just hooks` | Installs the pre-commit and commit-msg git hooks |
| `just init --key ACME --product acme --org acme-inc` | Lists the placeholder replacements; adds nothing until `--yes` |
| `just doctor` | Checks tools, hooks, Docker, ports and leftover placeholders; `--strict` fails on warnings |
| `just adr-new Use Postgres for storage` | Creates the next-numbered ADR from the template (the `adr-new` skill runs it) |
| `just skill-evals --dry-run` | Lists the skill trigger prompts; without `--dry-run` it calls the model (about 50 short runs) and reports which skills fired where they should |
| `just coverage-gaps` | Ranks the files with the most untested lines and branches, from the coverage reports (the `generate-tests` skill runs it) |
| `just bootstrap-repo` | Compares the live GitHub settings with the code and lists the differences; changes nothing until `--apply` |

`just init` options: `--key` (Jira project key, upper case), `--product` (lower-case kebab name), `--org`
(GitHub organisation), `--jira-url`, `--holder` (licence holder), `--yes` (apply), `--force` (run again after
`.init-done` exists), `--root` (another checkout). Quotes around a multi-word `--holder` are optional: `just`
passes its arguments on unquoted, so the script joins the words itself. It uses only the Python standard library.

`just bootstrap-repo` options: `--repo OWNER/NAME` (default: the current `gh` repository), `--reviewer USER` or
`ORG/TEAM` (repeatable; required reviewers of the `claude-automation` environment), `--approvals N` (default 1),
`--skip-code-owners` (leave the CODEOWNERS rule out), `--apply` (write; asks first), `--yes` (do not ask). It
refuses `--apply` while CODEOWNERS still names `@org/` teams, because the rule would then block every merge.
Rerunning is safe: only differing settings are written.

## Run

| Command | What it does |
|---------|--------------|
| `just db-up` | Starts PostgreSQL (port 5433) and applies migrations; needs Docker |
| `just db-down` | Stops the database containers |
| `just db-migrate` | Re-applies migrations to the running database |
| `just db-new create_items` | Creates an empty, correctly named Flyway migration |
| `just dev-backend` | API with reload on port 8000 |
| `just dev-frontend` | SPA with reload on port 5173, proxying `/api` |
| `just dev` | `db-up`, then prints how to start both servers (each needs its own terminal) |

## Check

| Command | What it does |
|---------|--------------|
| `just check` | Every gate CI runs. The definition of done |
| `just check-backend` | Backend lint plus tests |
| `just check-frontend` | Frontend lint plus tests |
| `just lint-backend` | black, isort, pylint, mypy |
| `just lint-frontend` | prettier, eslint, tsc |
| `just test-backend` | pytest with the 80% coverage gate |
| `just test-frontend` | vitest with the 80% coverage gate |
| `just check-migrations` | Flyway safety rules; add `--base main` to also reject edits to applied migrations |
| `just check-ai-config` | Size and scope budgets for `CLAUDE.md`, rules, skills and agents |
| `just check-ai-policy` | MCP servers and plugins match `.github/ai-policy.json` |
| `just check-links` | Internal Markdown links and headings resolve |
| `just deps-check` | Lockfiles current, packages compatible, no known vulnerabilities; needs network, not part of `check` |

## API contract

| Command | What it does |
|---------|--------------|
| `just api-export` | Writes the backend OpenAPI schema to `frontend/src/api/openapi.json` |
| `just api-gen` | Export, then regenerate the typed client. Never edit `schema.d.ts` by hand |
| `just api-check` | Fails if the committed client is out of date |

## Format

| Command | What it does |
|---------|--------------|
| `just fmt` | Formats backend and frontend |
| `just fmt-backend` | isort and black |
| `just fmt-frontend` | prettier |

## Story workflow

| Command | What it does |
|---------|--------------|
| `just spec-check [KEY]` | Validates `docs/specs/<KEY>.md`; `--approved` before implementing |
| `just ac-trace [KEY]` | Maps each acceptance criterion to its tests; fails if one has none |
| `just change-scope` | Prints the branch's key, spec, changed sides and the reviewers to run |

## Without just

Everything above is a thin wrapper. `uv run ...` (backend) and `pnpm ...` (frontend) are the underlying
commands, and the recipes show exactly which; read the `justfile`. Never call bare `pip` or `npm`.

## Slash commands in Claude Code

`/jira-story-to-spec`, `/implement-from-spec`, `/new-api-endpoint`, `/new-react-page`, `/new-db-migration` and
`/pr-ready`. Catalogue: [skills catalog](../03-ai-first/skills-catalog.md).
