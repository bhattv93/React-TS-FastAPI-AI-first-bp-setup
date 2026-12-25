"""List the files with the most untested code, from a Cobertura coverage report (``just coverage-gaps``).

Both test suites write one: ``backend/coverage.xml`` (``just test-backend``) and
``frontend/coverage/cobertura-coverage.xml`` (``just test-frontend``). Files are ranked by uncovered lines
plus uncovered branches, so the first entries are where a new test gains the most. Standard library only.
"""

import argparse
import re
import sys
import xml.etree.ElementTree as ET  # noqa: S405 - reads our own coverage reports
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
DEFAULT_REPORTS = (
    "backend/coverage.xml",
    "frontend/coverage/cobertura-coverage.xml",
)
BRANCH = re.compile(r"\((\d+)/(\d+)\)")


@dataclass
class Gap:
    """What one file is missing.

    Parameters
    ----------
    name : str
        The file as the report names it.
    missed_lines : list[int]
        Line numbers never executed.
    missed_branches : int
        Branch outcomes never taken.
    """

    name: str
    missed_lines: list[int] = field(default_factory=list)
    missed_branches: int = 0

    @property
    def score(self) -> int:
        """Uncovered lines plus uncovered branches."""
        return len(self.missed_lines) + self.missed_branches


def ranges(lines: list[int]) -> str:
    """Collapse sorted line numbers into ``2-4, 7`` form.

    Parameters
    ----------
    lines : list[int]
        Sorted line numbers.

    Returns
    -------
    str
        The ranges, or an empty string for none.
    """
    parts: list[str] = []
    start = previous = None
    for number in [*lines, None]:
        if start is not None and (number is None or number != previous + 1):  # type: ignore[operator]
            parts.append(str(start) if start == previous else f"{start}-{previous}")
            start = None
        if number is not None:
            start = number if start is None else start
            previous = number
    return ", ".join(parts)


def parse(xml_text: str) -> list[Gap]:
    """Read a Cobertura report and rank the files that have gaps.

    Parameters
    ----------
    xml_text : str
        The report.

    Returns
    -------
    list[Gap]
        Files with something uncovered, most first. A file listed twice is merged.
    """
    files: dict[str, Gap] = {}
    for item in ET.fromstring(xml_text).iter("class"):  # noqa: S314
        gap = files.setdefault(
            item.get("filename", "?"), Gap(item.get("filename", "?"))
        )
        for line in item.iter("line"):
            if line.get("hits") == "0":
                gap.missed_lines.append(int(line.get("number", "0")))
            found = BRANCH.search(line.get("condition-coverage", ""))
            if found:
                gap.missed_branches += int(found.group(2)) - int(found.group(1))
    gaps = [g for g in files.values() if g.score]
    for gap in gaps:
        gap.missed_lines.sort()
    return sorted(gaps, key=lambda g: (-g.score, g.name))


def _describe(gap: Gap) -> str:
    """One line for a file."""
    parts = []
    if gap.missed_lines:
        parts.append(f"{len(gap.missed_lines)} lines")
    if gap.missed_branches:
        parts.append(
            f"{gap.missed_branches} branch" + ("es" if gap.missed_branches > 1 else "")
        )
    return f"{gap.name}: {', '.join(parts)} missed ({ranges(gap.missed_lines) or 'branches only'})"


def main(argv: list[str]) -> int:
    """Print the ranked gaps of each report.

    Parameters
    ----------
    argv : list[str]
        Command-line arguments, program name first.

    Returns
    -------
    int
        0 normally, 2 when no report exists (run the tests first).
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "reports",
        nargs="*",
        type=Path,
        help="Cobertura XML files (default: both suites)",
    )
    parser.add_argument("--top", type=int, default=10, help="files to show per report")
    args = parser.parse_args(argv[1:])
    reports = args.reports or [
        ROOT / name for name in DEFAULT_REPORTS if (ROOT / name).exists()
    ]
    if not reports or not all(Path(r).exists() for r in reports):
        missing = args.reports or [ROOT / DEFAULT_REPORTS[0]]
        print(
            f"error: no coverage report at {', '.join(str(m) for m in missing)} (default reports: "
            f"{', '.join(DEFAULT_REPORTS)}); run `just test-backend` or `just test-frontend` first",
            file=sys.stderr,
        )
        return 2
    for report in reports:
        gaps = parse(Path(report).read_text(encoding="utf-8"))
        print(f"== {report} ==")
        if not gaps:
            print("No gaps: every line and branch is covered.")
            continue
        for gap in gaps[: args.top]:
            print(_describe(gap))
        if len(gaps) > args.top:
            print(f"... and {len(gaps) - args.top} more file(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
