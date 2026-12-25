"""Scripts bundled with skills: ``adr-new`` (new_adr.py) and ``generate-tests`` (coverage_gaps.py)."""

import importlib.util
from datetime import date
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).parents[3]
SKILLS = ROOT / ".claude" / "skills"
TODAY = date(2027, 1, 5)


def _load(skill: str, script: str) -> ModuleType:
    path = SKILLS / skill / "scripts" / f"{script}.py"
    spec = importlib.util.spec_from_file_location(script, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(name="adr", scope="module")
def adr_fixture() -> ModuleType:
    return _load("adr-new", "new_adr")


@pytest.fixture(name="gaps", scope="module")
def gaps_fixture() -> ModuleType:
    return _load("generate-tests", "coverage_gaps")


# --- new_adr ----------------------------------------------------------------------------------------------

TEMPLATE = """---
status: accepted
owner: tech-lead
last-reviewed: 2026-10-24
---

# ADR-NNNN: {Short decision title}

- **Status:** Proposed | Accepted | Superseded by ADR-XXXX
- **Date:** YYYY-MM-DD
- **Deciders:** {roles}

## Context

Why.

---

## Rules for ADRs (delete this section in real ADRs)

- File name: `NNNN-kebab-title.md`.
"""


def _adr_dir(tmp_path: Path, *names: str) -> Path:
    folder = tmp_path / "adr"
    folder.mkdir()
    (folder / "0000-template.md").write_text(TEMPLATE, encoding="utf-8")
    for name in names:
        (folder / name).write_text("x", encoding="utf-8")
    return folder


def test_the_next_number_follows_the_highest_existing_one(
    adr: ModuleType, tmp_path: Path
) -> None:
    folder = _adr_dir(tmp_path, "0001-a.md", "0013-b.md", "0007-c.md", "README.md")
    assert adr.next_number(folder) == 14


def test_the_first_adr_after_the_template_is_number_one(
    adr: ModuleType, tmp_path: Path
) -> None:
    assert adr.next_number(_adr_dir(tmp_path)) == 1


@pytest.mark.parametrize(
    ("title", "slug"),
    [
        ("Use Postgres for storage", "use-postgres-for-storage"),
        ("  Pick  CSS: Tailwind (v4)!  ", "pick-css-tailwind-v4"),
        ("Ünïcode & symbols", "n-code-symbols"),
    ],
)
def test_slugify(adr: ModuleType, title: str, slug: str) -> None:
    assert adr.slugify(title) == slug


def test_a_title_with_no_letters_is_rejected(adr: ModuleType) -> None:
    with pytest.raises(ValueError, match="title"):
        adr.slugify("!!!")


def test_create_fills_the_template_and_drops_the_authoring_rules(
    adr: ModuleType, tmp_path: Path
) -> None:
    folder = _adr_dir(tmp_path, "0013-b.md")
    path = adr.create("Use Postgres for storage", folder, TODAY)
    assert path.name == "0014-use-postgres-for-storage.md"
    text = path.read_text(encoding="utf-8")
    assert "# ADR-0014: Use Postgres for storage" in text
    assert "- **Status:** Proposed\n" in text
    assert "- **Date:** 2027-01-05" in text
    assert "status: draft" in text and "last-reviewed: 2027-01-05" in text
    assert "Rules for ADRs" not in text and "NNNN" not in text
    assert text.endswith("Why.\n")


def test_create_refuses_to_overwrite(adr: ModuleType, tmp_path: Path) -> None:
    folder = _adr_dir(tmp_path)
    (folder / "0001-same.md").write_text("keep me", encoding="utf-8")
    with pytest.raises(FileExistsError):
        adr.create("Same", folder, TODAY, number=1)
    assert (folder / "0001-same.md").read_text(encoding="utf-8") == "keep me"


def test_main_prints_the_new_path_and_joins_words(
    adr: ModuleType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(adr, "ADR_DIR", _adr_dir(tmp_path, "0002-a.md"))
    assert adr.main(["new_adr.py", "Use", "a", "queue"]) == 0
    assert "0003-use-a-queue.md" in capsys.readouterr().out


def test_main_needs_a_usable_title(
    adr: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    assert adr.main(["new_adr.py"]) == 2
    assert adr.main(["new_adr.py", "!!!"]) == 2
    assert "title" in capsys.readouterr().err


def test_the_real_template_still_has_the_markers_the_script_fills() -> None:
    text = (ROOT / "docs" / "adr" / "0000-template.md").read_text(encoding="utf-8")
    for marker in (
        "# ADR-NNNN: {Short decision title}",
        "- **Status:** Proposed | Accepted | Superseded by ADR-XXXX",
        "- **Date:** YYYY-MM-DD",
        "status: accepted",
        "## Rules for ADRs",
    ):
        assert marker in text, marker


# --- coverage_gaps ------------------------------------------------------------------------------------------

REPORT = """<?xml version="1.0" ?>
<coverage>
  <packages><package name="app"><classes>
    <class filename="app/full.py"><lines>
      <line number="1" hits="1"/><line number="2" hits="1"/>
    </lines></class>
    <class filename="app/service.py"><lines>
      <line number="1" hits="1"/>
      <line number="2" hits="0"/><line number="3" hits="0"/><line number="4" hits="0"/>
      <line number="7" hits="0"/>
      <line number="9" hits="1" branch="true" condition-coverage="50% (1/2)"/>
    </lines></class>
    <class filename="app/small.py"><lines>
      <line number="5" hits="0"/>
    </lines></class>
    <class filename="app/service.py"><lines>
      <line number="20" hits="0"/>
    </lines></class>
  </classes></package></packages>
</coverage>
"""


def test_lines_collapse_into_ranges(gaps: ModuleType) -> None:
    assert gaps.ranges([2, 3, 4, 7, 9, 10]) == "2-4, 7, 9-10"
    assert gaps.ranges([]) == ""


def test_gaps_are_ranked_and_fully_covered_files_are_left_out(gaps: ModuleType) -> None:
    found = gaps.parse(REPORT)
    assert [g.name for g in found] == ["app/service.py", "app/small.py"]
    service = found[0]
    assert service.missed_lines == [2, 3, 4, 7, 20]
    assert service.missed_branches == 1
    assert service.score == 6


def test_a_report_with_no_gaps_is_empty(gaps: ModuleType) -> None:
    assert (
        gaps.parse(
            '<coverage><packages><package><classes><class filename="a.py"><lines>'
            '<line number="1" hits="1"/></lines></class></classes></package></packages></coverage>'
        )
        == []
    )


def test_main_prints_the_ranked_gaps(
    gaps: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report = tmp_path / "coverage.xml"
    report.write_text(REPORT, encoding="utf-8")
    assert gaps.main(["coverage_gaps.py", str(report)]) == 0
    out = capsys.readouterr().out
    assert out.index("app/service.py") < out.index("app/small.py")
    assert "2-4, 7, 20" in out and "1 branch" in out


def test_main_limits_the_list(
    gaps: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report = tmp_path / "coverage.xml"
    report.write_text(REPORT, encoding="utf-8")
    assert gaps.main(["coverage_gaps.py", str(report), "--top", "1"]) == 0
    out = capsys.readouterr().out
    assert "app/small.py" not in out and "1 more" in out


def test_main_says_so_when_nothing_is_missed(
    gaps: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report = tmp_path / "coverage.xml"
    report.write_text(
        '<coverage><packages><package><classes><class filename="a.py"><lines>'
        '<line number="1" hits="1"/></lines></class></classes></package></packages></coverage>',
        encoding="utf-8",
    )
    assert gaps.main(["coverage_gaps.py", str(report)]) == 0
    assert "no gaps" in capsys.readouterr().out.lower()


def test_main_explains_a_missing_report(
    gaps: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert gaps.main(["coverage_gaps.py", str(tmp_path / "nope.xml")]) == 2
    assert "just test-backend" in capsys.readouterr().err


def test_main_without_arguments_looks_for_both_default_reports(
    gaps: ModuleType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(gaps, "ROOT", tmp_path)
    assert gaps.main(["coverage_gaps.py"]) == 2
    assert "backend/coverage.xml" in capsys.readouterr().err
    (tmp_path / "backend").mkdir()
    (tmp_path / "backend" / "coverage.xml").write_text(REPORT, encoding="utf-8")
    assert gaps.main(["coverage_gaps.py"]) == 0
    assert "app/service.py" in capsys.readouterr().out
