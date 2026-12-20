# AI-First React-TS + FastAPI Boilerplate

A monorepo template for products built on **React + TypeScript** and **FastAPI**, set up for **AI-first
development**: Claude Code as the primary tool, GitHub Copilot alongside, Jira as the source of requirements,
and automated quality gates that make AI-written code safe to merge.

It is a **tutorial** (a lab-by-lab path) and a **reusable framework** (a working project with the guardrails
already in place). Speed and quality are measured together; one never buys the other.

## What you get

| Area | Included |
|------|----------|
| Backend | FastAPI, Pydantic v2, SQLAlchemy 2.0 async, Flyway SQL migrations, PostgreSQL, structured logging, one error envelope |
| Frontend | React, strict TypeScript, Vite, Tailwind CSS, React Router, TanStack Query behind hooks, a typed client generated from the API |
| Quality gates | black, isort, pylint, mypy `--strict`, pytest; prettier, eslint, tsc, vitest; **80% coverage** |
| CI and security | GitHub Actions with one required `gate` check, CodeQL, Dependabot, gitleaks, scheduled scans |
| AI layer | `CLAUDE.md` hierarchy, path-scoped rules, six skills, five review agents, hooks, Jira over MCP |
| Adoption tooling | `just init` renames the template, `just doctor` checks the machine and the checkout |
| Delivery | One image for ECS Fargate or Lambda, S3 + CloudFront for the SPA (blueprint) |

## Start here

| If you want to... | Go to |
|-------------------|-------|
| **Adopt it**: click **Use this template** above, then follow | [INSTRUCTIONS.md](INSTRUCTIONS.md) |
| See the stack, package managers and tools | [docs/adopters/tech-stack.md](docs/adopters/tech-stack.md) |
| Find where things live | [docs/adopters/repository-layout.md](docs/adopters/repository-layout.md) |
| Look up a command | [docs/adopters/commands.md](docs/adopters/commands.md) |
| Read the whole adopter guide | [docs/adopters/README.md](docs/adopters/README.md) |
| Learn it hands-on | [docs/00-start-here.md](docs/00-start-here.md) |
| Browse every document | [docs/README.md](docs/README.md) |

## Quick start

With **git, uv, Node 22, pnpm, just and Docker** installed ([how](INSTRUCTIONS.md#1-install-the-tools)):

```text
just init --key ACME --product acme --org acme-inc --yes   # once, in your own copy; drop --yes to preview
just setup          # dependencies and git hooks
just db-up          # PostgreSQL and migrations
just check          # every gate CI runs
just dev-backend    # API on http://localhost:8000
just dev-frontend   # SPA on http://localhost:5173
```

Run `just` with no arguments to list every recipe. `just doctor` diagnoses a machine that will not cooperate.

## Layout in one glance

```text
backend/     FastAPI app, Flyway migrations, tests
frontend/    React app and the generated API client
docs/        Blueprint, ADRs, setup guides, specs
scripts/     Python tools behind the just recipes
.claude/     Rules, skills, agents, hooks for Claude Code
.github/     Workflows, CODEOWNERS, templates, AI policy
```

Details: [repository layout](docs/adopters/repository-layout.md).

## Working agreements

Spec first, tests first, `just check` before "done", a human merges. The rules are in [CLAUDE.md](CLAUDE.md)
and [CONTRIBUTING.md](CONTRIBUTING.md). Report vulnerabilities as described in [SECURITY.md](SECURITY.md).
Licensed under the [MIT License](LICENSE).
