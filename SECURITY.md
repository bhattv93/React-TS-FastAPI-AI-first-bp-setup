# Security policy

## Reporting a vulnerability

**Do not open a public issue, pull request or discussion for a security problem.** Report it privately instead:

1. Open the repository's **Security** tab and choose **Report a vulnerability**. This is GitHub's private
   vulnerability reporting: only the maintainers can see the report.
2. Describe what you found, the affected files or endpoints, and the steps to reproduce it. A proof of concept
   helps. Do not include real secrets, personal data or production data.

If **Report a vulnerability** is not shown, private reporting is not enabled yet. Contact a maintainer through
the channel listed in the repository description and ask them to enable it; do not post details publicly while
you wait.

## What to expect

| Step | Target |
|------|--------|
| Acknowledgement of your report | 3 business days |
| First assessment and severity | 7 days |
| Fix, by severity | Critical 7 days, High 30 days, Medium 90 days, Low best effort |

The fix targets are the ones in [vulnerability management](docs/07-engineering-process/vulnerability-management.md#severity-policy-and-remediation-targets);
the clock starts when the report is confirmed. We will tell you when the fix ships and credit you in the
advisory if you want that.

## Supported versions

Only the latest commit on `main` is supported. Fixes are not back-ported.

## How the repository looks for problems itself

- **CodeQL** scans the Python and TypeScript code on every pull request, on `main` and weekly
  (`.github/workflows/codeql.yml`). Results are in the Security tab under Code scanning.
- **Dependency, container and secret scans** run in CI and weekly; see
  [vulnerability management](docs/07-engineering-process/vulnerability-management.md).

## If you adopt this template

This file describes the template itself. In your own project, enable private vulnerability reporting
(Settings, then Code security), replace the supported-versions section with your release policy, and add a
contact route that your team actually monitors.
