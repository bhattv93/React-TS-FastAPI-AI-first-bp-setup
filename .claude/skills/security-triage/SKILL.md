---
name: security-triage
description: Triage a dependency or code security finding (Dependabot alert, pip-audit or pnpm audit failure, CodeQL alert) into a decision with a due date - upgrade, replace, remove or a time-boxed exception - and prepare the fix or the Jira bug text. Use when a security scan fails or an advisory appears for a package or code this repository uses.
argument-hint: "[advisory id, package or alert]"
---

# Security triage

**Policy to apply:** `docs/07-engineering-process/vulnerability-management.md` (severity table, fix targets,
exceptions). **Canonical example of a fix:** `scripts/check_deps.py` and `.github/security-exceptions.json` (the enforced exception path).
Read the policy's severity table first; do not recall the day counts from memory.

## Steps

1. **Pin down the finding.** Get the advisory id (GHSA, CVE or PYSEC), the package and the affected and
   patched versions. Reproduce it locally with `just deps-check` (it needs network access to the advisory
   databases). For a CodeQL alert, read the flagged code and its data flow instead.
2. **Rate it and set the clock.** Take the severity from the advisory, then the fix target from the policy
   table. The clock starts at the advisory's publish date or the first time it appeared here, whichever is
   later. Write down the due date. Never lower a severity to get a longer deadline.
3. **Check whether we are affected.** Find where the package is used (`uv tree --invert --package <pkg>`,
   `pnpm why <pkg>`, then search the code for the vulnerable function). Record the evidence: a direct
   dependency, a transitive one, a dev-only tool, or not reachable. Evidence lowers urgency only when it is
   written down; it never replaces the fix.
4. **Choose one outcome, in this order of preference:**
   - **Upgrade** to the patched version: `uv lock --upgrade-package <pkg>` or `pnpm update <pkg>`.
   - **Replace or remove** the package when no patched version will come.
   - **Exception**, only when no fix exists yet or the code is unreachable, and never beyond 90 days.
5. **Prepare the ticket text** from `docs/04-spec-driven-development/templates/bug.md`: label `security`,
   the advisory link, the severity, the due date and the outcome. You cannot file it: give the text to the
   person who files it, and put the ticket key in the branch name once it exists.
6. **Upgrade or replace:** branch `chore/security-<package>`, change it, then run `just deps-check` and
   `just check`. In the PR, state the advisory, the old and new versions and the due date it meets.
7. **Exception:** add an entry to `.github/security-exceptions.json` with every field: `id`, `ecosystem`
   (`backend`; frontend exceptions are not supported, so ask a maintainer), `package`, `ticket`, `reason`,
   `mitigation`, `approved-by`, `approved` and `expires` (at most 90 days after `approved`). Leave
   `approved-by` for the maintainer who approves it in the pull request: the check fails until it is filled.
   Mark the PR as needing maintainer approval.
8. **Report** a short triage note: finding, severity, due date, evidence, decision, next step, and what you
   could not verify.

## Done when

The finding has a severity, a due date and an outcome; an upgrade or replacement passes `just deps-check` and
`just check`, or an exception is complete and awaiting a maintainer; and the ticket text is ready to file.

## Never

Add `pip-audit --ignore-vuln`, `pnpm` overrides or `peerDependencyRules` outside the exceptions file and a
ticket, switch off a scan, edit `uv.lock` or `pnpm-lock.yaml` by hand, approve your own exception, or put the
exploit details of an unfixed vulnerability in a public ticket or commit message. Report a suspected leak of a
secret to a maintainer at once (`SECURITY.md`).
