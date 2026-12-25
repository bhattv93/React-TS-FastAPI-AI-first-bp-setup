"""Create the next-numbered ADR from ``docs/adr/0000-template.md`` (``just adr-new``).

Usage::

    just adr-new Use Postgres for storage

The file is named ``NNNN-kebab-title.md`` with the next free number, starts as a ``Proposed`` ADR dated
today, and has the template's authoring-rules section removed. An existing file is never overwritten.
Standard library only.
"""

import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
ADR_DIR = ROOT / "docs" / "adr"
TEMPLATE_NAME = "0000-template.md"
NUMBERED = re.compile(r"^(\d{4})-")
AUTHORING_RULES = re.compile(r"\n---\n\n## Rules for ADRs.*\Z", re.DOTALL)


def next_number(adr_dir: Path) -> int:
    """Return the number after the highest existing ADR (the template, 0000, does not count).

    Parameters
    ----------
    adr_dir : Path
        The ADR folder.

    Returns
    -------
    int
        The next free number, starting at 1.
    """
    numbers = [
        int(match.group(1))
        for path in adr_dir.glob("*.md")
        if (match := NUMBERED.match(path.name))
    ]
    return max(numbers, default=0) + 1


def slugify(title: str) -> str:
    """Turn a title into the kebab-case part of the file name.

    Parameters
    ----------
    title : str
        The decision title.

    Returns
    -------
    str
        Lower-case ASCII words joined by ``-``.

    Raises
    ------
    ValueError
        If the title has no letters or digits.
    """
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    if not slug:
        raise ValueError("the title must contain letters or digits")
    return slug


def create(title: str, adr_dir: Path, today: date, number: int | None = None) -> Path:
    """Write a new ADR from the template.

    Parameters
    ----------
    title : str
        The decision title.
    adr_dir : Path
        The ADR folder, holding ``0000-template.md``.
    today : date
        The date to record.
    number : int | None
        Force a number (a test hook); the next free one when omitted.

    Returns
    -------
    Path
        The new file.

    Raises
    ------
    FileExistsError
        If a file with that name exists.
    ValueError
        If the title is unusable.
    """
    number = number if number is not None else next_number(adr_dir)
    stamp = f"{number:04d}"
    path = adr_dir / f"{stamp}-{slugify(title)}.md"
    text = (adr_dir / TEMPLATE_NAME).read_text(encoding="utf-8")
    text = AUTHORING_RULES.sub("", text).rstrip() + "\n"
    text = text.replace("status: accepted", "status: draft", 1)
    text = re.sub(
        r"(?m)^last-reviewed: .*$", f"last-reviewed: {today:%Y-%m-%d}", text, count=1
    )
    text = text.replace(
        "# ADR-NNNN: {Short decision title}", f"# ADR-{stamp}: {title.strip()}", 1
    )
    text = text.replace(
        "- **Status:** Proposed | Accepted | Superseded by ADR-XXXX",
        "- **Status:** Proposed",
        1,
    )
    text = text.replace("- **Date:** YYYY-MM-DD", f"- **Date:** {today:%Y-%m-%d}", 1)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    return path


def main(argv: list[str]) -> int:
    """Create the ADR named by the arguments.

    Parameters
    ----------
    argv : list[str]
        Command-line arguments, program name first; the rest is the title (``just`` passes it unquoted).

    Returns
    -------
    int
        0 on success, 2 on a missing title or an existing file.
    """
    title = " ".join(argv[1:]).strip()
    if not title:
        print(
            "error: give the decision a title, e.g. `just adr-new Use Postgres`",
            file=sys.stderr,
        )
        return 2
    try:
        path = create(title, ADR_DIR, date.today())
    except (ValueError, FileExistsError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(path.relative_to(ROOT) if path.is_relative_to(ROOT) else path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
