"""Workflow rules from ``.claude/rules/ci/workflows.md`` and the CodeQL scan (WP-A3).

The rules are read as text, not parsed as YAML, so the test needs no dependency beyond the standard
library.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[3]
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
CODEQL = ROOT / ".github" / "workflows" / "codeql.yml"
USES = re.compile(r"^\s*-?\s*uses:\s*(?P<ref>\S+)(?P<rest>.*)$", re.MULTILINE)
PINNED = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")
VERSION_COMMENT = re.compile(r"^\s*#\s*v\d")


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda path: path.name)
def test_third_party_actions_are_pinned_by_commit_sha(workflow: Path) -> None:
    text = workflow.read_text(encoding="utf-8")
    for match in USES.finditer(text):
        ref = match.group("ref")
        if ref.startswith("./"):  # a reusable workflow in this repository
            continue
        assert PINNED.match(ref), f"{workflow.name}: pin {ref} to a full commit SHA"
        assert VERSION_COMMENT.match(
            match.group("rest")
        ), f"{workflow.name}: add the version as a trailing comment on {ref}"


def test_codeql_workflow_scans_python_and_javascript_on_prs_and_weekly() -> None:
    text = CODEQL.read_text(encoding="utf-8")
    assert re.search(r"^\s*pull_request:", text, re.MULTILINE)
    assert re.search(r"^\s*push:\s*\n\s*branches:\s*\[main\]", text, re.MULTILINE)
    assert re.search(r"^\s*-\s*cron:\s*'[^']+'", text, re.MULTILINE)
    assert re.search(r"language:\s*\[[^\]]*python[^\]]*\]", text)
    assert re.search(r"language:\s*\[[^\]]*javascript-typescript[^\]]*\]", text)
    assert "github/codeql-action/init@" in text
    assert "github/codeql-action/analyze@" in text


def test_codeql_only_widens_permissions_on_the_job_that_uploads() -> None:
    text = CODEQL.read_text(encoding="utf-8")
    top, _, jobs = text.partition("\njobs:")
    assert re.search(r"^permissions:\s*\n\s+contents:\s*read\s*$", top, re.MULTILINE)
    assert "security-events" not in top
    assert re.search(r"^\s+security-events:\s*write\s*$", jobs, re.MULTILINE)


def test_codeql_skips_pull_requests_that_cannot_upload_results() -> None:
    # Dependabot and fork pull requests get a read-only token, so uploading would fail the run.
    text = CODEQL.read_text(encoding="utf-8")
    assert "dependabot[bot]" in text
    assert "github.event.pull_request.head.repo.full_name == github.repository" in text


def test_codeql_runs_have_a_timeout_and_cancel_superseded_runs() -> None:
    text = CODEQL.read_text(encoding="utf-8")
    assert re.search(r"timeout-minutes:\s*\d+", text)
    assert "cancel-in-progress: true" in text


def test_security_policy_tells_reporters_how_to_report_privately() -> None:
    text = (ROOT / "SECURITY.md").read_text(encoding="utf-8")
    assert re.search(r"private vulnerability reporting", text, re.IGNORECASE)
    assert "public issue" in text.lower()  # never report in a public issue
    for severity in ("Critical", "High"):
        assert severity in text
