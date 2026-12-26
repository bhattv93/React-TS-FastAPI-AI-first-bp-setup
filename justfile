# Task runner for the whole repository. Run `just` from the repository root.
# Install just:  Windows `winget install Casey.Just`   macOS `brew install just`
# Every recipe is one command per line so it behaves the same in PowerShell and POSIX shells.

set windows-shell := ["powershell.exe", "-NoLogo", "-NoProfile", "-Command"]

# List all recipes.
default:
    @just --list

# ---------------------------------------------------------------- setup

# One-time setup: install backend + frontend dependencies and the git hooks.
setup: setup-backend setup-frontend hooks

[working-directory: 'backend']
setup-backend:
    uv sync

[working-directory: 'frontend']
setup-frontend:
    pnpm install

# Install pre-commit hooks (code gates on commit, conventional-commit check on the message).
hooks:
    uv run --project backend pre-commit install --install-hooks --hook-type pre-commit --hook-type commit-msg

# Replace the template's placeholders with your names. Lists the changes; add `--yes` to apply, e.g.
# `just init --key ACME --product acme --org acme-inc --jira-url https://acme.atlassian.net --yes`.
init *args:
    uv run --no-project python scripts/init_project.py {{args}}

# Check this machine and checkout: tools, hooks, Docker, ports, leftover placeholders. Add `--strict` in an adopting project.
doctor *args:
    uv run --no-project python scripts/doctor.py {{args}}

# Show how this repo's GitHub settings differ from the code (ruleset, security features, environment). A dry run: add `--apply` to write.
bootstrap-repo *args:
    uv run --no-project python scripts/bootstrap_repo.py {{args}}

# ---------------------------------------------------------------- run

# Start the database and apply migrations (Docker required).
db-up:
    docker compose up -d --wait db
    docker compose run --rm flyway

db-down:
    docker compose down

# Re-apply migrations to the running local database.
db-migrate:
    docker compose run --rm flyway

# Create a new empty Flyway migration, e.g. `just db-new create_items`.
db-new name:
    uv run --project backend python backend/scripts/new_migration.py {{name}}

# Create the next-numbered ADR from the template, e.g. `just adr-new Use Postgres for storage`.
adr-new *title:
    uv run --no-project python .claude/skills/adr-new/scripts/new_adr.py {{title}}

# List the files with the most untested lines and branches (run `just test-backend` or `just test-frontend` first).
coverage-gaps *args:
    uv run --no-project python .claude/skills/generate-tests/scripts/coverage_gaps.py {{args}}

# Check that each skill fires for its prompts and stays silent for near-misses. Calls the model; `--dry-run` lists the cases only.
skill-evals *args:
    uv run --no-project python scripts/skill_evals.py {{args}}

# API with hot reload on http://localhost:8000 (run `just db-up` first).
[working-directory: 'backend']
dev-backend:
    uv run uvicorn --factory app.main:create_app --reload --port 8000

# SPA with hot reload on http://localhost:5173 (proxies /api to the backend).
[working-directory: 'frontend']
dev-frontend:
    pnpm dev

# Start the database, then print how to run both servers (each needs its own terminal).
dev: db-up
    @echo "Database ready. In two terminals run:  just dev-backend   and   just dev-frontend"

# ---------------------------------------------------------------- quality gates

# Everything CI runs. Run this before opening a PR.
check: check-backend check-frontend api-check check-ai-policy check-ai-config check-links check-migrations

# Flyway safety rules: named constraints and indexes, no unannotated DROP/TRUNCATE/DELETE, CONCURRENTLY
# outside a transaction. Add `--base main` to also fail on edits to migrations already on main.
check-migrations *args:
    uv run --project backend python .claude/skills/new-db-migration/scripts/check_migration.py {{args}}

# ---------------------------------------------------------------- story workflow

# Validate docs/specs/<KEY>.md (key defaults to the branch's). Add `--approved` before implementing.
spec-check *args:
    uv run --project backend python scripts/story_tools.py check {{args}}

# Map every AC/NFR of the spec to the tests tagged with it; fails when one has none.
ac-trace *args:
    uv run --project backend python scripts/story_tools.py trace {{args}}

# Print the branch's key, spec, changed sides and the reviewers to run before a PR.
change-scope *args:
    uv run --project backend python scripts/story_tools.py scope {{args}}

# Fail if a Markdown file links to a file or heading that does not exist (internal links only; no network).
check-links:
    uv run --project backend python scripts/check_links.py

# Fail if AI instruction files break their context budgets (sizes, scoped rules, pinned subagent models).
check-ai-config:
    uv run --project backend python scripts/check_ai_config.py

# Dependency health: lockfiles current, packages compatible, peers resolve, no known vulnerabilities.
# Needs network access (vulnerability databases), so it is not part of `check`; CI runs it on every PR and weekly.
deps-check:
    uv run --project backend python scripts/check_deps.py

# Fail if MCP servers or Claude plugins drift outside .github/ai-policy.json (ADR-0009).
check-ai-policy:
    uv run --project backend python scripts/check_ai_policy.py

check-backend: lint-backend test-backend

check-frontend: lint-frontend test-frontend

# Backend: formatting, imports, lint (numpy docstrings), strict types.
[working-directory: 'backend']
lint-backend:
    uv run black --check .
    uv run isort --check-only .
    uv run pylint src
    uv run mypy src

# Frontend: formatting, lint, types.
[working-directory: 'frontend']
lint-frontend:
    pnpm format:check
    pnpm lint
    pnpm typecheck

# Backend tests with the 80% coverage gate (integration tests need Docker and skip without it).
[working-directory: 'backend']
test-backend:
    uv run pytest

# Frontend tests with the 80% coverage gate.
[working-directory: 'frontend']
test-frontend:
    pnpm test

# Fail if the committed API client is out of date with the backend.
api-check: api-gen
    git diff --exit-code -- frontend/src/api

# Auto-format everything.
[working-directory: 'backend']
fmt-backend:
    uv run isort .
    uv run black .

[working-directory: 'frontend']
fmt-frontend:
    pnpm format

fmt: fmt-backend fmt-frontend

# ---------------------------------------------------------------- API contract

# Export the backend OpenAPI schema to frontend/src/api/openapi.json.
api-export:
    uv run --project backend python backend/scripts/export_openapi.py

# Regenerate the typed TypeScript client from the exported schema.
api-gen: api-export
    pnpm --dir frontend api:gen
