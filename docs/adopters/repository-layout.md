---
status: accepted
owner: tech-lead
last-reviewed: 2026-12-26
---

# Repository Layout

Where everything lives. A test fails if a new top-level path is added and missing here.

## Top level

| Path | What | Read more |
|------|------|-----------|
| `backend/` | FastAPI app, Flyway migrations, tests | [backend design](../02-architecture/backend.md) |
| `frontend/` | React SPA and the generated API client | [frontend design](../02-architecture/frontend.md) |
| `docs/` | Blueprint, ADRs, setup guides, per-story specs | [docs map](../README.md) |
| `scripts/` | Python tools behind `just` recipes (`init_project.py`, `doctor.py`, checks) | [commands](commands.md) |
| `.claude/` | Rules, skills, agents, hooks and shared settings for Claude Code | [AI layer](../03-ai-first/context-strategy.md) |
| `.github/` | Workflows, CODEOWNERS, PR and issue templates, Dependabot, AI policy | [CI](../06-delivery/ci.md) |
| `.devcontainer/` | Dev container with every tool preinstalled | `devcontainer.json` |
| `.vscode/` | Shared editor settings and recommended extensions | [tool parity](../03-ai-first/tool-parity.md) |
| `justfile` | Every command; the single entry point | [commands](commands.md) |
| `docker-compose.yml` | Local PostgreSQL, Flyway and the optional API container | [data](../02-architecture/data-and-migrations.md) |
| `CLAUDE.md` | Root instructions for Claude Code and Copilot; keep under 150 lines | [context strategy](../03-ai-first/context-strategy.md) |
| `README.md`, `INSTRUCTIONS.md` | Overview and the adoption steps | |
| `CONTRIBUTING.md`, `SECURITY.md`, `LICENSE` | Contribution workflow, vulnerability reporting, licence | |
| `.pre-commit-config.yaml` | The commit-time gates | [quality gates](../05-quality-gates.md) |
| `.markdownlint-cli2.jsonc` | Markdown lint rules | |
| `.mcp.json` | MCP servers (Atlassian only); changes need approval | [AI governance](../03-ai-first/ai-access-governance.md) |
| `.nvmrc` | Node.js major version | |
| `.editorconfig`, `.gitattributes`, `.gitignore` | Editor, line-ending and ignore rules | |

## Backend (`backend/src/app/`)

```text
main.py          create_app() factory; importing it reads no environment
api/             HTTP only: router/<domain>.py, registered in routes.py
schemas/         Pydantic models (XCreate, XUpdate, XRead)
services/        Business logic and transactions; never imports FastAPI
models/          SQLAlchemy 2.0 models
core/            Settings, DB session, logging, errors, middleware
helpers/         App-aware glue
utils/           Pure functions
```

Dependencies point one way: `api -> services -> models`. Beside `src/` are `db/migrations/` (Flyway),
`tests/` (`unit/` and `integration/`), `scripts/`, `Dockerfile` and `pyproject.toml`. Rules: `backend/CLAUDE.md`.

## Frontend (`frontend/src/`)

```text
pages/           Route-level screens
components/      Reusable UI
hooks/           Data and behaviour hooks (TanStack Query lives here)
services/        Calls to the typed client
api/             Generated client; never edited by hand
utils/ tests/    Pure helpers; shared test setup and MSW handlers
```

Data flows one way: page -> hook -> service -> client. Rules: `frontend/CLAUDE.md`.

## Docs (`docs/`)

| Folder | Holds |
|--------|-------|
| `adopters/` | This guide: stack, layout, commands |
| `00-` to `12-` | Numbered blueprint, in reading order ([docs map](../README.md)) |
| `02-architecture/` | Backend, frontend, data, stack packs |
| `03-ai-first/` | AI operating model, governance, cost |
| `04-spec-driven-development/` | Jira workflow and templates |
| `06-delivery/` | CI, AWS, observability |
| `07-engineering-process/` | Git, bugs, dependencies, config, vulnerabilities |
| `10-setup/` | Per-OS machine setup |
| `adr/` | Decision records: the why |
| `specs/` | One spec per story, `<KEY>.md` |

## Files that are never committed

`backend/.env` (copy `.env.example`), `CLAUDE.local.md`, `.claude/settings.local.json`, `.venv/`,
`node_modules/`, and anything that matches `.env.*`, `*.pem`, `*.key` or `secrets/`. `.init-done` is committed on
purpose: it records that `just init` ran.
