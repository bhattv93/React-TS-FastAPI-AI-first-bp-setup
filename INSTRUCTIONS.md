# Instructions: adopting this framework

The end-to-end path from "I found this repository" to "my team ships with it". Read it top to bottom once;
each step names its check, so you know it worked before moving on. Commands run from the repository root.

Reference material lives in [docs/adopters/](docs/adopters/README.md): the [tech stack](docs/adopters/tech-stack.md),
the [repository layout](docs/adopters/repository-layout.md) and every [command](docs/adopters/commands.md).

## 0. Decide whether it fits

Use it if you build on **FastAPI + React/TypeScript + PostgreSQL**, work from Jira stories, and want AI tools
(Claude Code, GitHub Copilot) held to the same quality gates as people. If your stack differs, read
[template and stack packs](docs/02-architecture/template-and-stack-packs.md) first. Costs, risks and the rollout
plan are in the [adoption playbook](docs/11-adoption-playbook.md).

## 1. Install the tools

| Tool | Minimum | Install |
|------|---------|---------|
| Git | any recent | git-scm.com |
| Python via **uv** | uv; Python 3.13 | `winget install astral-sh.uv` / `brew install uv`, then `uv python install 3.13` |
| Node.js | 22 | nodejs.org or `fnm` (reads `.nvmrc`) |
| **pnpm** | current | `npm install -g pnpm` |
| **just** | current | `winget install Casey.Just` / `brew install just` |
| Docker Desktop | current | docker.com (database and integration tests) |
| GitHub CLI (optional) | current | `winget install GitHub.cli` / `brew install gh` |

Full, verified walkthroughs: [Windows](docs/10-setup/windows.md), [macOS](docs/10-setup/macos.md) (outline), or
open the folder in the [dev container](.devcontainer/devcontainer.json), which installs all of it.

**Check:** `just --version`, `uv --version`, `pnpm --version`, `node --version` all print a version.

**Dev container on Windows:** open the repository with **Dev Containers: Clone Repository in Container Volume**,
not with a folder on `C:`. A Windows folder is mounted into the container through a slow file bridge; there
`just check` ran, but the frontend tests timed out starting their workers. On the container's own disk they
pass in seconds. The container installs everything and runs `just setup` itself, which takes about ten minutes
the first time.

## 2. Create your copy

1. On GitHub choose **Use this template** (or copy the files without history), then clone your new repository.
2. Replace the placeholders. Preview first; nothing is written without `--yes`:

   ```sh
   just init --key ACME --product acme --org acme-inc --jira-url https://acme.atlassian.net --holder "Acme Inc."
   just init --key ACME --product acme --org acme-inc --jira-url https://acme.atlassian.net --holder "Acme Inc." --yes
   ```

   | Option | Meaning | Shape |
   |--------|---------|-------|
   | `--key` | Your Jira project key (replaces `AIFS`) | `ACME` |
   | `--product` | Package and compose names (replaces `ai-first`) | `acme` or `acme-shop` |
   | `--org` | GitHub org or user for `CODEOWNERS` teams | `acme-inc` |
   | `--jira-url`, `--holder` | Optional: Jira site and licence holder | https URL, text |

3. Rewrite `README.md` for your product. `docs/` and the tests keep their examples on purpose.

**Check:** `just doctor --strict` reports no leftover placeholders.

## 3. Build and verify

```sh
just setup                        # dependencies and git hooks (once)
Copy-Item backend/.env.example backend/.env    # macOS/Linux: cp backend/.env.example backend/.env
just db-up                        # PostgreSQL and migrations (Docker)
just check                        # every gate CI runs
```

**Check:** `just check` is green before you change anything. If it is not, run `just doctor` and fix what it
names; do not edit gates to get past it.

## 4. Run it

Two terminals: `just dev-backend` (`http://localhost:8000`, docs at `/docs`) and `just dev-frontend`
(`http://localhost:5173`). **Check:** the page loads and `/health` returns OK.

## 5. Configure GitHub

These are repository settings, so they are yours to apply:

1. **CODEOWNERS:** replace the placeholder teams in `.github/CODEOWNERS` with real ones (`just init` does
   this when you pass `--org`).
2. **Settings as code:** `just bootstrap-repo` compares your repository with `.github/rulesets/main.json`
   and lists the differences without changing anything. When the list looks right, run
   `just bootstrap-repo --apply --reviewer YOUR-LOGIN`. It sets the `main` ruleset (pull request, the `gate`
   check, CODEOWNERS review, squash only, no force push), secret scanning with push protection, Dependabot
   alerts and security updates, private vulnerability reporting, and reviewers on the `claude-automation`
   environment. It asks before it writes, and it needs a `gh` login that administers the repository.
   Only `gate` is required; see [CI](docs/06-delivery/ci.md).
3. **CodeQL:** turn off "default setup" if it is on; `codeql.yml` replaces it.
4. **Optional:** the Claude automation stays dormant until you set a variable and a secret; read
   [self-improving loop](docs/03-ai-first/self-improving-loop.md) first.

## 6. Connect your AI tools

1. Install Claude Code and sign in with the access path your organisation chose.
2. Open the repository; `CLAUDE.md` and `.claude/` load automatically. Copilot reads the same files.
3. Connect Jira through the Atlassian MCP server in `.mcp.json`. Adding any other MCP server, plugin or AI tool
   needs a maintainer ([ADR-0009](docs/adr/0009-controlled-genai-access.md)).
4. Never put secrets, personal data or production data into a prompt.

## 7. Ship your first story

Follow the [learning path](docs/00-start-here.md#the-learning-path): `/jira-story-to-spec`, review the spec,
`/implement-from-spec`, then `/pr-ready`. Branch `type/ACME-0001/short-slug`; commit and title
`feat(scope): summary (ACME-0001)`.

## 8. Make the open decisions

Claude access path, who approves AI tools, telemetry sink, vulnerability tooling, CloudFormation or Terraform.
The table and the four-phase rollout (baseline, pilot, tune, scale) are in the
[adoption playbook](docs/11-adoption-playbook.md#2-make-the-open-decisions).

## When something fails

| Symptom | Do this |
|---------|---------|
| `just` or a tool not found | `just doctor`; then the setup guide for your OS |
| `just db-up` fails | Start Docker Desktop; port 5433 busy? change it in `docker-compose.yml` and `.env` |
| `just check` fails after `init` | Read the first error; `just doctor --strict`; rerun `just api-gen` if the client drifted |
| Commit rejected | The message needs Conventional Commit form; hooks name the failing gate |
| `just init` refuses | `.init-done` exists; pass `--force` only if you mean to run it again |

More: [Windows troubleshooting](docs/10-setup/windows.md#troubleshooting) and [CONTRIBUTING](CONTRIBUTING.md).
