"""Spec validation, AC-to-test tracing and change scope (``scripts/story_tools.py``)."""

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).parents[3]
SCRIPT = REPO_ROOT / "scripts" / "story_tools.py"
KEY = "ABCD-0042"

SPEC = """---
jira: ABCD-0042
summary: "Filter orders"
status: {status}
---

# ABCD-0042: Filter orders

## 1. Requirement (copied from Jira; Jira wins on conflict)

| ID | Acceptance criterion |
|----|----------------------|
| AC-1 | Given orders When I filter by status Then only matching orders are listed |
| AC-2 | Given no match When I filter Then an empty state is shown |
| NFR-1 | The list responds within 300 ms |

## 4. Test plan (one row per AC minimum)

| AC | Test level | Test location / name |
|----|-----------|----------------------|
| AC-1 | integration | `tests/integration/test_orders.py::test_filters` |
| AC-2 | component | `src/pages/OrdersPage.test.tsx` |
| NFR-1 | integration | `tests/integration/test_orders.py::test_latency` |

## 6. Open questions

{questions}
"""


@pytest.fixture(name="tools")
def tools_fixture() -> ModuleType:
    spec = importlib.util.spec_from_file_location("story_tools", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _spec(status: str = "draft", questions: str = "- None") -> str:
    return SPEC.format(status=status, questions=questions)


def test_a_complete_draft_spec_passes(tools: ModuleType) -> None:
    assert tools.check_spec(_spec(), KEY, require_approved=False) == []


def test_approval_is_required_when_asked(tools: ModuleType) -> None:
    problems = tools.check_spec(_spec(), KEY, require_approved=True)
    assert problems == ["status is `draft`; a human must set `status: approved` first"]
    assert tools.check_spec(_spec("approved"), KEY, require_approved=True) == []


def test_an_approved_spec_cannot_keep_open_questions(tools: ModuleType) -> None:
    spec = _spec(
        "approved", "- Which statuses can be combined?\n- ~~Paging?~~ resolved"
    )
    assert tools.check_spec(spec, KEY, require_approved=True) == [
        "open question still unresolved: `Which statuses can be combined?`"
    ]


def test_key_status_and_frontmatter_are_validated(tools: ModuleType) -> None:
    assert tools.check_spec(_spec(), "ABCD-0001", require_approved=False) == [
        "frontmatter `jira` is `ABCD-0042`, expected `ABCD-0001`"
    ]
    assert tools.check_spec(_spec("done"), KEY, require_approved=False) == [
        "status `done` is not one of draft, approved, implemented"
    ]
    assert tools.check_spec("# no frontmatter\n", KEY, require_approved=False)[0] == (
        "missing frontmatter"
    )


def test_numbering_gaps_and_duplicates_are_reported(tools: ModuleType) -> None:
    spec = _spec().replace("| AC-2 | Given no match", "| AC-3 | Given no match")
    spec = spec.replace("| AC-2 | component", "| AC-3 | component")
    assert tools.check_spec(spec, KEY, require_approved=False) == [
        "AC numbering must run AC-1..AC-2 without gaps; found AC-1, AC-3"
    ]


def test_every_criterion_needs_a_test_plan_row_and_no_row_is_invented(
    tools: ModuleType,
) -> None:
    spec = _spec().replace("| NFR-1 | integration", "| AC-9 | integration")
    assert tools.check_spec(spec, KEY, require_approved=False) == [
        "NFR-1 has no row in the test plan",
        "test plan row AC-9 is not an acceptance criterion in section 1",
    ]


def _repo_with_tests(root: Path) -> None:
    (root / "docs" / "specs").mkdir(parents=True)
    (root / "docs" / "specs" / f"{KEY}.md").write_text(_spec(), encoding="utf-8")
    backend = root / "backend" / "tests" / "integration"
    backend.mkdir(parents=True)
    (backend / "test_orders.py").write_text(
        "import pytest\n\n\n"
        f'@pytest.mark.ac("{KEY}", "AC-1")\n'
        "async def test_filters() -> None: ...\n\n\n"
        "@pytest.mark.ac('OTHR-0001', 'NFR-1')\n"
        "async def test_other_story() -> None: ...\n",
        encoding="utf-8",
    )
    pages = root / "frontend" / "src" / "pages"
    pages.mkdir(parents=True)
    (pages / "OrdersPage.test.tsx").write_text(
        f"describe('{KEY} orders page', () => {{\n"
        "  it('AC-2: shows the empty state', () => {});\n"
        "});\n",
        encoding="utf-8",
    )
    (pages / "Other.test.tsx").write_text(
        "it('NFR-1: belongs to a different story', () => {});\n", encoding="utf-8"
    )


def test_trace_maps_each_criterion_to_its_tests(
    tools: ModuleType, tmp_path: Path
) -> None:
    _repo_with_tests(tmp_path)
    rows = tools.trace(tmp_path, KEY)
    assert [(row.criterion, row.locations) for row in rows] == [
        ("AC-1", ["backend/tests/integration/test_orders.py:4"]),
        ("AC-2", ["frontend/src/pages/OrdersPage.test.tsx:2"]),
        ("NFR-1", []),
    ]


def test_trace_command_prints_a_table_and_fails_on_gaps(
    tools: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _repo_with_tests(tmp_path)
    assert tools.main(["story_tools.py", "--root", str(tmp_path), "trace", KEY]) == 1
    out = capsys.readouterr().out
    assert "| AC-1 |" in out and "| NFR-1 |" in out and "missing" in out


def test_trace_command_reports_a_missing_spec(
    tools: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ["story_tools.py", "--root", str(tmp_path), "trace", "ABCD-0099"]
    assert tools.main(argv) == 1
    assert "docs/specs/ABCD-0099.md does not exist" in capsys.readouterr().err


def test_check_command_reads_the_spec_file(
    tools: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _repo_with_tests(tmp_path)
    assert tools.main(["story_tools.py", "--root", str(tmp_path), "check", KEY]) == 0
    assert "Spec ABCD-0042 OK" in capsys.readouterr().out
    argv = ["story_tools.py", "--root", str(tmp_path), "check", KEY, "--approved"]
    assert tools.main(argv) == 1
    argv = ["story_tools.py", "--root", str(tmp_path), "check", "ABCD-0099"]
    assert tools.main(argv) == 1
    assert "docs/specs/ABCD-0099.md does not exist" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("branch", "expected"),
    [
        ("feature/ABCD-0042/filter-orders", "ABCD-0042"),
        ("chore/bump-deps", None),
        ("main", None),
    ],
)
def test_key_comes_from_the_branch_name(
    tools: ModuleType, branch: str, expected: str | None
) -> None:
    assert tools.key_from_branch(branch) == expected


def test_scope_picks_reviewers_for_the_touched_sides(tools: ModuleType) -> None:
    assert tools.reviewers(["backend/src/app/main.py", "docs/x.md"]) == [
        "backend-reviewer",
        "code-reviewer",
    ]
    assert tools.reviewers(["frontend/src/App.tsx"]) == [
        "frontend-reviewer",
        "code-reviewer",
    ]
    assert tools.reviewers([]) == ["code-reviewer"]
