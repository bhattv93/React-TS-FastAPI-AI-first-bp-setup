"""Acceptance criteria for the blueprint docs (WP-A5).

A doc may carry ``status: accepted`` only when what it names exists in the repository. The test
checks the part a machine can check: valid frontmatter, a complete requirements matrix, and every
repository path written in backticks. Whether the prose is right stays a human review.
"""

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
STATUSES = {"draft", "accepted", "superseded", "planned"}
# Paths that docs name on purpose but that git never tracks (created locally or by a build).
UNTRACKED_OK = (
    ".claude/settings.local.json",
    "backend/.env",
    "backend/.venv",
    "frontend/node_modules",
    "frontend/dist",
    ".claude/CLAUDE.md",  # a path Copilot discovers (ADR-0002); this repo does not use it
    "backend/fastapi",  # planned stack packs (ADR-0013)
    "frontend/react-ts",
)
# Docs whose job is to name files that do not exist yet, or that are templates, not docs.
NOT_CHECKED = (
    "docs/12-handoff.md",
    "docs/04-spec-driven-development/templates/spec.md",
)
PATH_RE = re.compile(
    r"`((?:backend|frontend|docs|scripts|\.claude|\.github|\.devcontainer|\.vscode)/[A-Za-z0-9_./\-]*)`"
)


def _git_files() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout
    return [name for name in out.split("\0") if name]


FILES = _git_files()
FILE_SET = set(FILES)
DIR_SET = {
    "/".join(f.split("/")[:i]) for f in FILES for i in range(1, len(f.split("/")))
}
DOCS = sorted(f for f in FILES if f.startswith("docs/") and f.endswith(".md"))


def _frontmatter(path: str) -> dict[str, str]:
    text = (ROOT / path).read_text(encoding="utf-8")
    match = re.match(r"---\n(.*?)\n---\n", text, re.DOTALL)
    if not match:
        return {}
    pairs = (line.split(":", 1) for line in match.group(1).splitlines() if ":" in line)
    return {key.strip(): value.strip() for key, value in pairs}


def _status_of(path: str) -> str | None:
    return _frontmatter(path).get("status")


STATUS_DOCS = [d for d in DOCS if _status_of(d) is not None and d not in NOT_CHECKED]
ACCEPTED = [d for d in STATUS_DOCS if _status_of(d) == "accepted"]


@pytest.mark.parametrize("doc", STATUS_DOCS)
def test_status_is_one_of_the_documented_values(doc: str) -> None:
    assert _status_of(doc) in STATUSES, doc


@pytest.mark.parametrize("doc", ACCEPTED)
def test_accepted_doc_has_owner_and_review_date(doc: str) -> None:
    meta = _frontmatter(doc)
    assert meta.get("owner"), doc
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", meta.get("last-reviewed", "")), doc


@pytest.mark.parametrize("doc", ACCEPTED)
def test_accepted_doc_names_only_paths_that_exist(doc: str) -> None:
    text = (ROOT / doc).read_text(encoding="utf-8")
    missing = []
    for match in PATH_RE.finditer(text):
        path = match.group(1).rstrip("/.")
        if path in FILE_SET or path in DIR_SET or path.startswith(UNTRACKED_OK):
            continue
        missing.append(path)
    assert not missing, f"{doc} names paths that do not exist: {sorted(set(missing))}"


def test_requirements_matrix_covers_r1_to_r40_once_each() -> None:
    text = (ROOT / "docs/README.md").read_text(encoding="utf-8")
    ids = [int(n) for n in re.findall(r"^\| R(\d+) \|", text, re.MULTILINE)]
    assert sorted(ids) == list(range(1, 41))


def test_data_and_migrations_doc_names_no_missing_flyway_file() -> None:
    text = (ROOT / "docs/02-architecture/data-and-migrations.md").read_text(
        encoding="utf-8"
    )
    assert "backend/db/flyway.toml" not in text
