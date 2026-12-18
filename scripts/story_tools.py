"""Deterministic helpers for the story workflow skills (spec, implement, PR).

Subcommands (the key defaults to the one in the branch name ``type/<KEY>/slug``)::

    python scripts/story_tools.py check [KEY] [--approved]   # validate docs/specs/<KEY>.md
    python scripts/story_tools.py trace [KEY]                # map every AC/NFR to the tests tagged with it
    python scripts/story_tools.py scope [--base main]        # key, touched sides and reviewers to run

``trace`` only finds tags; whether a test really asserts its criterion stays a judgement for the
``spec-verifier`` subagent. Backend tests are tagged ``@pytest.mark.ac("<KEY>", "AC-n")``; frontend tests are
titled ``AC-n: ...`` in a file that names the key (for example in its ``describe`` title). Standard library
only.
"""

import argparse
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

KEY_PATTERN = r"[A-Z][A-Z0-9]+-\d+"
STATUSES = ("draft", "approved", "implemented")
ROW = re.compile(r"^\|\s*((?:AC|NFR)-\d+)\s*\|\s*(.*?)\s*\|")
RESOLVED = re.compile(r"^(~~|none\b|n/a\b|resolved\b)", re.IGNORECASE)
FRONTEND_SUFFIXES = (".ts", ".tsx", ".js", ".jsx")
FRONTEND_TITLE = re.compile(r"""\b(?:it|test)(?:\.\w+)?\(\s*['"`]((?:AC|NFR)-\d+)\b""")


@dataclass
class Spec:
    """The parts of a spec the checks need.

    Parameters
    ----------
    meta : dict[str, str]
        Frontmatter values.
    criteria : dict[str, str]
        ``AC-n``/``NFR-n`` to criterion text, in document order (section 1).
    plan : list[str]
        Criterion IDs that have a test-plan row (section 4).
    questions : list[str]
        Bullets under the open-questions heading.
    """

    meta: dict[str, str]
    criteria: dict[str, str] = field(default_factory=dict)
    plan: list[str] = field(default_factory=list)
    questions: list[str] = field(default_factory=list)


@dataclass
class TraceRow:
    """One criterion and the tests tagged with it.

    Parameters
    ----------
    criterion : str
        ``AC-n`` or ``NFR-n``.
    text : str
        The criterion as written in the spec.
    locations : list[str]
        ``path:line`` of each tagged test.
    """

    criterion: str
    text: str
    locations: list[str] = field(default_factory=list)


def _frontmatter(text: str) -> dict[str, str] | None:
    """Parse ``key: value`` frontmatter, dropping inline ``#`` comments and quotes.

    Parameters
    ----------
    text : str
        File contents.

    Returns
    -------
    dict[str, str] or None
        The values, or ``None`` when the file has no terminated frontmatter.
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    meta: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return meta
        match = re.match(r"^([A-Za-z][\w-]*):\s*(.*)$", line)
        if match:
            meta[match.group(1)] = match.group(2).split(" #")[0].strip().strip("\"'")
    return None


def parse_spec(text: str) -> Spec | None:
    """Read the frontmatter, criteria, test plan and open questions of a spec.

    Parameters
    ----------
    text : str
        Spec contents, shaped like ``docs/04-spec-driven-development/templates/spec.md``.

    Returns
    -------
    Spec or None
        The parsed spec, or ``None`` when it has no frontmatter.
    """
    meta = _frontmatter(text)
    if meta is None:
        return None
    spec = Spec(meta=meta)
    section = ""
    for line in text.splitlines():
        if line.startswith("## "):
            heading = line.lower()
            section = (
                "criteria"
                if "requirement" in heading
                else (
                    "plan"
                    if "test plan" in heading
                    else "questions" if "open question" in heading else ""
                )
            )
            continue
        row = ROW.match(line)
        if section == "criteria" and row:
            spec.criteria.setdefault(row.group(1), row.group(2))
        elif section == "plan" and row:
            spec.plan.append(row.group(1))
        elif section == "questions" and line.lstrip().startswith(("- ", "* ")):
            spec.questions.append(line.lstrip()[2:].strip())
    return spec


def _numbering_problems(ids: list[str]) -> list[str]:
    """Check that AC and NFR IDs each run 1..n without gaps or duplicates.

    Parameters
    ----------
    ids : list[str]
        Criterion IDs in document order.

    Returns
    -------
    list[str]
        One message per prefix whose numbering is wrong.
    """
    problems = []
    for prefix in ("AC", "NFR"):
        numbers = [int(i.split("-")[1]) for i in ids if i.startswith(prefix + "-")]
        if numbers and sorted(numbers) != list(range(1, len(numbers) + 1)):
            found = ", ".join(f"{prefix}-{n}" for n in numbers)
            problems.append(
                f"{prefix} numbering must run {prefix}-1..{prefix}-{len(numbers)} "
                f"without gaps; found {found}"
            )
    return problems


def check_spec(text: str, key: str, require_approved: bool) -> list[str]:
    """Validate a spec against the workflow's Definition of Ready.

    Parameters
    ----------
    text : str
        Spec contents.
    key : str
        The work-item key the spec must belong to.
    require_approved : bool
        Also require ``status: approved`` (or ``implemented``) and no open questions.

    Returns
    -------
    list[str]
        Problems; empty when the spec is valid.
    """
    spec = parse_spec(text)
    if spec is None:
        return ["missing frontmatter"]
    problems = []
    if spec.meta.get("jira") != key:
        problems.append(
            f"frontmatter `jira` is `{spec.meta.get('jira')}`, expected `{key}`"
        )
    status = spec.meta.get("status", "")
    if status not in STATUSES:
        problems.append(f"status `{status}` is not one of {', '.join(STATUSES)}")
    elif require_approved and status == "draft":
        problems.append("status is `draft`; a human must set `status: approved` first")
    if not spec.criteria:
        problems.append("section 1 lists no AC-n acceptance criteria")
    problems += _numbering_problems(list(spec.criteria))
    problems += [
        f"{c} has no row in the test plan" for c in spec.criteria if c not in spec.plan
    ]
    problems += [
        f"test plan row {row} is not an acceptance criterion in section 1"
        for row in dict.fromkeys(spec.plan)
        if row not in spec.criteria
    ]
    if require_approved:
        problems += [
            f"open question still unresolved: `{question}`"
            for question in spec.questions
            if not RESOLVED.match(question)
        ]
    return problems


def _relative(root: Path, path: Path) -> str:
    """Return ``path`` relative to ``root`` with forward slashes.

    Parameters
    ----------
    root : Path
        Repository root.
    path : Path
        A file under it.

    Returns
    -------
    str
        The relative POSIX path.
    """
    return path.relative_to(root).as_posix()


def trace(root: Path, key: str) -> list[TraceRow]:
    """Find the tests tagged with each criterion of ``docs/specs/<key>.md``.

    Parameters
    ----------
    root : Path
        Repository root.
    key : str
        Work-item key.

    Returns
    -------
    list[TraceRow]
        One row per criterion, in spec order.
    """
    spec = parse_spec(
        (root / "docs" / "specs" / f"{key}.md").read_text(encoding="utf-8")
    )
    rows = {c: TraceRow(c, text) for c, text in (spec.criteria if spec else {}).items()}
    marker = re.compile(
        r"""pytest\.mark\.ac\(\s*['"]"""
        + re.escape(key)
        + r"""['"]\s*,\s*['"]((?:AC|NFR)-\d+)['"]"""
    )
    for path in sorted((root / "backend" / "tests").rglob("*.py")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for match in marker.finditer(line):
                if match.group(1) in rows:
                    rows[match.group(1)].locations.append(
                        f"{_relative(root, path)}:{number}"
                    )
    for path in sorted((root / "frontend" / "src").rglob("*.test.*")):
        if path.suffix not in FRONTEND_SUFFIXES or "node_modules" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        if key not in text:
            continue  # an AC-n title only counts in a file that names its story
        for number, line in enumerate(text.splitlines(), 1):
            for match in FRONTEND_TITLE.finditer(line):
                if match.group(1) in rows:
                    rows[match.group(1)].locations.append(
                        f"{_relative(root, path)}:{number}"
                    )
    return list(rows.values())


def key_from_branch(branch: str) -> str | None:
    """Extract the work-item key from a ``type/<KEY>/slug`` branch name.

    Parameters
    ----------
    branch : str
        Branch name.

    Returns
    -------
    str or None
        The key, or ``None`` when the branch carries none.
    """
    match = re.match(rf"^[a-z]+/({KEY_PATTERN})/", branch)
    return match.group(1) if match else None


def reviewers(paths: list[str]) -> list[str]:
    """Choose the review subagents for a set of changed paths.

    Parameters
    ----------
    paths : list[str]
        Changed paths, relative to the repository root.

    Returns
    -------
    list[str]
        The side reviewers for the touched sides, then ``code-reviewer`` (always).
    """
    chosen = []
    if any(p.startswith("backend/") for p in paths):
        chosen.append("backend-reviewer")
    if any(p.startswith("frontend/") for p in paths):
        chosen.append("frontend-reviewer")
    return chosen + ["code-reviewer"]


def _git(root: Path, *args: str) -> list[str]:
    """Run git and return its non-empty output lines.

    Parameters
    ----------
    root : Path
        Repository root.
    *args : str
        Git arguments.

    Returns
    -------
    list[str]
        Output lines.
    """
    result = subprocess.run(
        ["git", *args], cwd=root, check=True, capture_output=True, text=True
    )
    return [line for line in result.stdout.splitlines() if line.strip()]


def _changed_paths(root: Path, base: str) -> list[str]:
    """List committed and uncommitted changes against ``base``.

    Parameters
    ----------
    root : Path
        Repository root.
    base : str
        The ref the branch will merge into.

    Returns
    -------
    list[str]
        Sorted, unique changed paths.
    """
    committed = _git(root, "diff", "--name-only", f"{base}...HEAD")
    pending = [
        line[3:].split(" -> ")[-1] for line in _git(root, "status", "--porcelain")
    ]
    return sorted(set(committed + pending))


def _resolve_key(root: Path, key: str | None) -> str | None:
    """Use the given key, or fall back to the one in the current branch name.

    Parameters
    ----------
    root : Path
        Repository root.
    key : str or None
        Key from the command line.

    Returns
    -------
    str or None
        The key, or ``None`` when neither source has one.
    """
    if key:
        return key
    branch = _git(root, "branch", "--show-current")
    return key_from_branch(branch[0]) if branch else None


def _run_check(root: Path, key: str, approved: bool) -> int:
    """Print the spec problems for ``key``.

    Parameters
    ----------
    root : Path
        Repository root.
    key : str
        Work-item key.
    approved : bool
        Require an approved spec with no open questions.

    Returns
    -------
    int
        ``0`` when valid, ``1`` otherwise.
    """
    path = root / "docs" / "specs" / f"{key}.md"
    if not path.exists():
        print(
            f"docs/specs/{key}.md does not exist; run /jira-story-to-spec first",
            file=sys.stderr,
        )
        return 1
    problems = check_spec(path.read_text(encoding="utf-8"), key, approved)
    for problem in problems:
        print(f"Spec {key}: {problem}", file=sys.stderr)
    if not problems:
        print(f"Spec {key} OK")
    return 1 if problems else 0


def _run_trace(root: Path, key: str) -> int:
    """Print the criterion-to-test table for ``key``.

    Parameters
    ----------
    root : Path
        Repository root.
    key : str
        Work-item key.

    Returns
    -------
    int
        ``0`` when every criterion has a tagged test, ``1`` otherwise.
    """
    if not (root / "docs" / "specs" / f"{key}.md").exists():
        print(
            f"docs/specs/{key}.md does not exist; run /jira-story-to-spec first",
            file=sys.stderr,
        )
        return 1
    rows = trace(root, key)
    print("| ID | Criterion | Tagged tests |\n|----|-----------|--------------|")
    for row in rows:
        tests = ", ".join(f"`{loc}`" for loc in row.locations) or "**missing**"
        print(f"| {row.criterion} | {row.text[:70]} | {tests} |")
    covered = sum(1 for row in rows if row.locations)
    print(f"\n{covered} of {len(rows)} criteria have a tagged test.")
    return 0 if rows and covered == len(rows) else 1


def _run_scope(root: Path, base: str) -> int:
    """Print the key, the changed sides and the reviewers to run.

    Parameters
    ----------
    root : Path
        Repository root.
    base : str
        The ref the branch will merge into.

    Returns
    -------
    int
        Always ``0``.
    """
    key = _resolve_key(root, None)
    paths = _changed_paths(root, base)
    spec = f"docs/specs/{key}.md" if key else None
    print(f"key: {key or 'none (branch has no key)'}")
    if spec:
        print(f"spec: {spec} ({'exists' if (root / spec).exists() else 'missing'})")
    sides = {
        side: sum(p.startswith(side + "/") for p in paths)
        for side in ("backend", "frontend")
    }
    other = len(paths) - sum(sides.values())
    print(
        f"changed: {len(paths)} files (backend {sides['backend']}, frontend {sides['frontend']}, other {other})"
    )
    print(f"reviewers: {', '.join(reviewers(paths))}")
    return 0


def main(argv: list[str]) -> int:
    """Dispatch a subcommand.

    Parameters
    ----------
    argv : list[str]
        Command-line arguments, program name first.

    Returns
    -------
    int
        Process exit code (``2`` when no key can be found).
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--root", type=Path, default=Path(__file__).resolve().parents[1]
    )
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="validate docs/specs/<KEY>.md")
    check.add_argument("key", nargs="?")
    check.add_argument(
        "--approved", action="store_true", help="require an approved spec"
    )
    trace_cmd = commands.add_parser("trace", help="map criteria to tagged tests")
    trace_cmd.add_argument("key", nargs="?")
    scope = commands.add_parser("scope", help="key, touched sides and reviewers")
    scope.add_argument("--base", default="main")
    args = parser.parse_args(argv[1:])
    if args.command == "scope":
        return _run_scope(args.root, args.base)
    key = _resolve_key(args.root, args.key)
    if key is None:
        print(
            "No key given and the branch name has none (type/<KEY>/slug)",
            file=sys.stderr,
        )
        return 2
    if args.command == "check":
        return _run_check(args.root, key, args.approved)
    return _run_trace(args.root, key)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
