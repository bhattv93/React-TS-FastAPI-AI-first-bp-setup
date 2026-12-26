---
name: pr-ready
description: Final pre-pull-request checklist: run the gates, review the diff, verify acceptance-criterion coverage, then draft the PR title and body with the Jira key. Use when implementation is finished and you are about to open a pull request.
disable-model-invocation: true
---

# Pull request ready

**Why this exists.** AI speeds up writing code, so the checks before a human reviews it have to be
systematic. This skill runs them in the cheapest order and stops at the first real problem.

## Steps

1. **Scope.** Run `just change-scope`. It prints the key from the branch (`type/<KEY>/slug`; maintenance
   branches may have none), whether the spec exists, the changed files per side, and the reviewers to run.
2. **Gates.** Delegate `just check` to the `test-triage` subagent. Stop and fix on any failure.
3. **Traceability** (only when the spec exists). Run `just ac-trace <KEY>`, then delegate to `spec-verifier`
   with its table. Every criterion must be covered, not just tagged.
4. **Review.** Run the reviewers that step 1 listed **in parallel** (see Delegates to). Address every blocking
   finding after verifying it is real; report suggestions.
5. **Docs.** If a convention changed, the matching rule, `CLAUDE.md`, skill or doc is updated.
6. **AI hygiene.** Confirm no secrets, PII, production data or customer-confidential material is in the
   diff, fixtures, logs or screenshots, and no MCP server, plugin or AI tool was added without approval.
7. **Draft the PR** (do not push or open it unless the user asks):
   - title: `type(scope): summary (AIFS-0001)`
   - body: use `.github/pull_request_template.md`, with the AC-to-test table filled from step 3
8. Show the user the title, body and any open findings, and wait.

## Delegates to

When to invoke each: [delegation map](../../../docs/03-ai-first/agents-and-supervision.md#when-to-invoke-which-agent-the-delegation-map).

- `test-triage`: step 2, the noisy `just check` run.
- `spec-verifier`: step 3, when `docs/specs/<KEY>.md` exists.
- `backend-reviewer`: step 4, if the diff touches `backend/**`.
- `frontend-reviewer`: step 4, if the diff touches `frontend/**`.
- `code-reviewer`: step 4, always (cross-cutting and security).

## Never

Merge a pull request (a person merges), or push or open one without the user's go-ahead. Never weaken a gate to
get a green check.
