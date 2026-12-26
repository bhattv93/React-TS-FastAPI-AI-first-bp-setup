---
status: draft
owner: tech-lead
last-reviewed: 2026-12-26
---

# Live-fire proof of hooks and subagents (WP-B6)

The hooks and subagents are unit-tested (`backend/tests/unit/test_claude_guard_hooks.py` and others), but a
unit test calls the script directly. It does not prove that Claude Code reads `.claude/settings.json`, starts
the hook and honours its exit code. This page records what was **seen to happen in a real Claude Code
session**, and what has not been shown yet. Hook design: [subagents-hooks-mcp.md](subagents-hooks-mcp.md).

## How this was recorded

One session on 2026-12-26 (Claude Code on Windows, model `claude-sonnet-5-5`, branch `main`). Each probe was
run through the session's own tool calls. The "Seen" column quotes what the tool returned. This is a written
record of tool output, not a screen capture. Each probe was chosen so that, if the hook had failed, nothing
harmful would happen and `git checkout` would undo it.

## Hooks

| Hook (event) | Probe | Seen | Verdict |
|--------------|-------|------|---------|
| `guard_bash.py` (PreToolUse, `Bash\|PowerShell`) | Ran `mkfs --help` | Tool call refused: "Blocked by repository policy: formatting a filesystem destroys its data." | **Block shown** |
| `guard_protected_files.py` (PreToolUse, `Edit\|Write\|MultiEdit\|NotebookEdit`) | Edited the first lines of `backend/uv.lock` | Tool call refused: "Lockfiles are managed by the package manager. Use `uv add` / `pnpm add` instead." The file was unchanged (`git status` clean). | **Block shown** |
| `format_changed_file.py` (PostToolUse, `Edit\|Write\|MultiEdit`) | Wrote a badly spaced Python file under `backend/tests/` | The harness reported the file changed after the write. Content went from `import   sys,os` and `def   f( a,b ):` to two sorted import lines, two blank lines and `def f(a, b):` with double quotes. | **Format shown** |
| `session_context.py` (SessionStart) | Not shown | It prints story context only when the branch name carries a Jira key, and this session was on `main`. | **Open** |
| `guard_prompt.py` (UserPromptSubmit) | Not shown | It reads the user's prompt, so only the user can fire it. See "Still to do". | **Open** |

### What the probes also showed

- **Two layers, one outcome.** A write to a `.env` file was stopped by the `deny` rules in
  `.claude/settings.json` before the protected-files hook ran. That is defence in depth, but it means a
  `.env` probe cannot prove the hook. The lockfile probe can, because no `deny` rule covers it.
- **The format hook has a scope.** A first probe under `scripts/` was left unformatted. That is by design:
  the hook formats `.py` under `backend/` and `.ts .tsx .js .json .css .md` under `frontend/`, and skips
  `frontend/src/api/`. Python under `scripts/` is formatted only by pre-commit, not on save. This is
  documented in the hook's docstring; it is noted here so nobody reads the unformatted file as a failure.
- **An unrelated error message is not proof.** Two edits to `frontend/pnpm-lock.yaml` failed with "Found 2
  matches". That is a string-matching error from the Edit tool, not a hook decision, and it is not counted.

## Subagents

Not shown yet. Each of the five (`backend-reviewer`, `frontend-reviewer`, `code-reviewer`, `spec-verifier`,
`test-triage`) needs one run on a small, read-only task, with the returned summary recorded here. Running
them costs model usage and agent teams need maintainer approval (see `CLAUDE.md`), so this waits for a go-ahead.

## Still to do

1. **`guard_prompt.py`:** send a prompt that contains an obviously fake secret, for example the AWS
   documentation example key `AKIAIOSFODNN7EXAMPLE`. Expected: the prompt is blocked, the message names the
   kind of secret, and the value is not echoed back.
2. **`session_context.py`:** start a session on a branch whose name carries a story key, for example
   `feature/AIFS-0001/short-slug`, and check that the story context appears.
3. **Subagents:** one read-only run each, recorded in a table like the one above.

When these are done, set WP-B6 to done in [the handoff](../12-handoff.md) and move this page toward
`accepted` after a human review.
