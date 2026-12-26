---
status: draft
owner: tech-lead
last-reviewed: 2026-12-15
---

# Subagents, Hooks, Permissions and MCP

## Subagents (`.claude/agents/*.md`)

> **Built:** `guard_protected_files.py` and `guard_bash.py` (PreToolUse), `guard_prompt.py` (UserPromptSubmit), `format_changed_file.py` (PostToolUse), `session_context.py` (SessionStart), all covered by unit tests and run with `uv run --no-project python`. `just doctor` starts every hook on an empty event, so a hook that cannot run is reported instead of silently failing open.

Subagents run in their own context window. Use them for specialist work whose intermediate output shouldn't
pollute the main session. VS Code Copilot also reads this folder (Claude agent format).

| Agent | Tools | Purpose | Typical caller |
|-------|-------|---------|----------------|
| `backend-reviewer` | `Read, Grep, Glob, Bash` (read-only by `disallowedTools` and permissions) | Reviews `backend/**` against the backend rules, with a backend security lens. Returns at most 30 lines | `pr-ready`, or a human before pushing |
| `frontend-reviewer` | same | Reviews `frontend/**` against the frontend rules, with a frontend security lens. Returns at most 30 lines | `pr-ready`, or a human before pushing |
| `code-reviewer` | same | Cross-cutting and security: spec fidelity, contracts between layers, secrets and PII, dependencies, docs in sync | `pr-ready`, always alongside the side reviewers |
| `spec-verifier` | Read, Grep, Glob | Checks that every `AC-n` in `docs/specs/<KEY>.md` has at least one test marked with it, and that it asserts the behaviour | `implement-from-spec`, `pr-ready` |
| `test-gap-finder` | `Read, Grep, Glob, Bash(uv run pytest --cov *), Bash(pnpm test *)` | Finds untested branches and proposes test cases (doesn't write them) | `generate-tests` |
| `security-reviewer` | Read, Grep, Glob | **Deferred:** security is a lens inside the three reviewers until the five-agent cap is revisited. OWASP-style pass: injection, authz gaps, secrets, unsafe deserialization, CORS | `pr-ready` for PRs labelled `security` |

Rules:

- Pin `model` and `maxTurns`, declare `disallowedTools: Edit, Write, NotebookEdit`, and give the agent an output
  budget. `tools` cannot restrict `Bash` by command pattern; permissions in `settings.json` do that.
- Claude Code ignores frontmatter fields it does not know, silently. The lint allow-lists the fields in use, so a
  typo fails the check.

- Use read-only tools by default. An agent that writes code should be a skill instead.
- Keep each file ≤100 lines, with the description written as *when to delegate*.
- Don't duplicate the built-in Explore and Plan agents.

## Hooks (`.claude/settings.json`) are the enforcement layer

> **Built:** every hook in the table below, all covered by unit tests and run with `uv run --no-project python`. The `Stop` row is optional and off by default.

Instruction files are advisory. Hooks are deterministic, but narrow: `guard_protected_files.py` sees only the
agent's edit tools (`Edit`, `Write`, `MultiEdit`, `NotebookEdit`), and permission rules match command text, so
`sed -i` or `sh -c` can reach the same files. Treat hooks and deny rules as guard rails, not a boundary. The
backstops that apply to everyone are CI and git: the `gate` check, the generated-client drift check, gitleaks
and the check that fails a pull request that modifies, renames or deletes an applied Flyway migration. Hook
scripts live in `.claude/hooks/` as Python run
through `uv run --no-project python …`, so they work on Windows and Unix. They receive the tool call as JSON
on stdin, and exit code `2` blocks the call, with the reason on stderr sent back to Claude. Hooks read stdin
as bytes, so the payload is decoded as UTF-8 whatever the machine's locale. A hook that cannot read its payload
(bad bytes, not JSON, or a field of the wrong type) allows the action: a parse problem must never stop the
agent's work. The guards then print nothing; `session_context.py` still reports the story, which it reads from
the branch. A test runs every hook against such payloads, and `just doctor` reports a hook that cannot start
at all.

| Event | Matcher | Script | Behaviour |
|-------|---------|--------|-----------|
| `PreToolUse` | `Edit\|Write\|MultiEdit` | `guard_protected_files.py` | **Blocks** edits to `.env*` (except `.env.example`), **already committed** `backend/db/migrations/V*.sql`, generated `frontend/src/api/schema.d.ts`, and lockfiles |
| `PreToolUse` | `Bash\|PowerShell` | `guard_bash.py` | **Blocks** recursive deletes of the filesystem root, home, the working folder, a wildcard or `.git`, and raw disk writes. **Asks** before `git reset --hard`, `git clean -f`, `git checkout .`, `git branch -D`, `DROP TABLE` or `TRUNCATE TABLE`, `docker volume rm`, `docker compose down -v` and `curl ... \| sh`. A command name counts only where a command starts, so prose that mentions one is not blocked. Force pushes, `terraform apply` and `flyway clean` stay in the `deny` rules below |
| `UserPromptSubmit` | — | `guard_prompt.py` | **Blocks** a prompt that holds an AWS key, a GitHub, Slack or API token, a private key, a JSON web token, a `password=`-style assignment, a payment card number (Luhn-checked) or a US social security number (ADR-0009). The message names the kind and never repeats the value. Email addresses are not matched: they are too common in harmless examples |
| `PostToolUse` | `Edit\|Write\|MultiEdit` | `format_changed_file.py` | Formats the edited file by extension: `.py` → isort + black; `.ts/.tsx/.json/.md` → prettier. Fast and per-file |
| `SessionStart` | — | `session_context.py` | Reads the branch (`type/AIFS-0001/…`) and injects "Current story AIFS-0001; spec: docs/specs/AIFS-0001.md (status: …)". It has no matcher, so it also runs after `/compact` and `/clear`: the story context returns without a separate `PreCompact` hook |
| `Stop` | — | (optional, off by default) | Runs a quick lint on changed files and returns the failures, so the agent fixes them before handing back |

The full gates (mypy, pytest, coverage) are **not** hooks, because they are too slow per edit. They run in
`just check`, pre-commit and CI.

Which of these hooks have been seen firing in a real session, and which have not, is recorded in
[live-fire-proof.md](live-fire-proof.md).

## Permissions (`.claude/settings.json`)

```jsonc
{
  "permissions": {
    "allow": [
      "Bash(uv run *)", "Bash(uv sync*)", "Bash(pnpm *)", "Bash(just *)",
      "Bash(git status*)", "Bash(git diff*)", "Bash(git log*)", "Bash(gh pr view*)", "Bash(docker compose *)"
    ],
    "deny": [
      "Read(./.env)", "Read(./**/.env)", "Bash(git push --force*)",
      "Bash(aws cloudformation deploy*)", "Bash(aws cloudformation delete-stack*)",
      "Bash(terraform apply*)", "Bash(terraform destroy*)", "Bash(flyway clean*)"
    ]
  }
}
```

Personal additions go in `.claude/settings.local.json`, which is gitignored.

## MCP servers

Access is controlled: only servers on the allowlist in `.github/ai-policy.json` may be committed, CI enforces it,
and adding one needs a maintainer-approved PR. See [ai-access-governance.md](ai-access-governance.md).

Keep the set small. Every server's tool definitions cost context.

| Server | Purpose | Claude config | Copilot config |
|--------|---------|---------------|----------------|
| **Atlassian (Rovo MCP, official remote)** | Read Jira issues/ACs, comment, transition (Confluence too) | `.mcp.json`: `{"mcpServers":{"atlassian":{"type":"http","url":"https://mcp.atlassian.com/v1/mcp"}}}`, with OAuth per user | `.vscode/mcp.json`: `{"servers":{"atlassian":{"type":"http","url":"https://mcp.atlassian.com/v1/mcp"}}}` |
| Playwright | Drive the running SPA to verify UI changes | Plugin already enabled | `.vscode/mcp.json` (optional) |
| GitHub | PRs/issues | Not needed; use the `gh` CLI | Built in |
| AWS docs (`awslabs.aws-documentation-mcp-server`) | Optional, for infra work | Personal `~/.claude.json` | Personal |

- Check the endpoint URL against Atlassian's current docs when you implement this. No credentials are stored
  in the repo; each developer authenticates through OAuth.
- Jira **writes** (comments, transitions) only happen inside skills marked `disable-model-invocation: true`.
