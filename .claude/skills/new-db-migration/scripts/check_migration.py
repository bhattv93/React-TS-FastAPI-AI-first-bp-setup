"""Check Flyway migrations for the safety rules in ``.claude/rules/backend/migrations.md``.

Reports, as ``file:line: message``:

* destructive statements (``DROP ...``, ``TRUNCATE``, ``DELETE`` without ``WHERE``) unless the file carries
  ``-- allow-destructive: <KEY> AC-n`` naming the acceptance criterion that requires them
* constraints without a name, or named without the ORM prefix (``pk_``, ``fk_``, ``uq_``, ``ck_``)
* indexes without a name, or not prefixed ``ix_`` (``uq_`` is also accepted for unique indexes)
* ``CONCURRENTLY`` without the ``-- flyway:executeInTransaction=false`` directive
* with ``--base REF``: any edit to a migration that already exists on ``REF`` (applied migrations are immutable)

Comments, string literals and dollar-quoted bodies are ignored. Standard library only, so it runs anywhere.

Usage::

    python .claude/skills/new-db-migration/scripts/check_migration.py [--base main] [FILE ...]
"""

import argparse
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

MIGRATIONS = "backend/db/migrations"
ALLOW_DESTRUCTIVE = re.compile(
    r"--\s*allow-destructive:\s*[A-Z][A-Z0-9]*-\d+\s+AC-\d+", re.IGNORECASE
)
NO_TRANSACTION = "flyway:executeInTransaction=false"
DROP = re.compile(r"\bDROP\s+(?!NOT\s+NULL\b|DEFAULT\b|EXPRESSION\b)(\w+)", re.I)
CONSTRAINT_KINDS = (
    (re.compile(r"\bPRIMARY\s+KEY\b", re.I), "pk_"),
    (re.compile(r"\b(FOREIGN\s+KEY|REFERENCES)\b", re.I), "fk_"),
    (re.compile(r"\bUNIQUE\b", re.I), "uq_"),
    (re.compile(r"\bCHECK\b", re.I), "ck_"),
)
CONSTRAINT_NAME = re.compile(r'\bCONSTRAINT\s+"?(\w+)"?', re.I)
CREATE_TABLE = re.compile(r"^CREATE\s+(?:\w+\s+)*?TABLE\b", re.I)
ALTER_TABLE = re.compile(
    r'^ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?[\w."]+\s*(.*)$', re.I | re.S
)
CREATE_INDEX = re.compile(
    r"^CREATE\s+(UNIQUE\s+)?INDEX\s+(?:CONCURRENTLY\s+)?(?:IF\s+NOT\s+EXISTS\s+)?"
    r'(?:(?!ON\b)"?(\w+)"?\s+)?ON\b',
    re.I,
)


def _mask(sql: str) -> str:
    """Blank out comments, string literals and dollar-quoted bodies, keeping offsets and newlines.

    Parameters
    ----------
    sql : str
        Migration source.

    Returns
    -------
    str
        Text of the same length in which ignored characters are spaces.
    """
    out = list(sql)
    i, length = 0, len(sql)

    def blank(start: int, end: int) -> None:
        for j in range(start, min(end, length)):
            if out[j] != "\n":
                out[j] = " "

    while i < length:
        if sql.startswith("--", i):
            end = sql.find("\n", i)
            end = length if end == -1 else end
        elif sql.startswith("/*", i):
            end = sql.find("*/", i + 2)
            end = length if end == -1 else end + 2
        elif sql[i] == "'":
            end = i + 1
            while end < length:
                if sql[end] == "'" and sql.startswith("''", end):
                    end += 2
                elif sql[end] == "'":
                    end += 1
                    break
                else:
                    end += 1
        elif (tag := re.match(r"\$\w*\$", sql[i:])) is not None:
            close = sql.find(tag.group(0), i + len(tag.group(0)))
            end = length if close == -1 else close + len(tag.group(0))
        else:
            i += 1
            continue
        blank(i, end)
        i = end
    return "".join(out)


def _statements(masked: str) -> Iterator[tuple[int, str]]:
    """Split masked SQL into statements.

    Parameters
    ----------
    masked : str
        Output of :func:`_mask`.

    Yields
    ------
    tuple[int, str]
        The 1-based line where each statement starts, and its text (stripped).
    """
    start = 0
    for piece in masked.split(";"):
        stripped = piece.strip()
        if stripped:
            offset = start + piece.index(stripped[0])
            yield masked.count("\n", 0, offset) + 1, stripped
        start += len(piece) + 1


def _top_level_split(text: str) -> list[str]:
    """Split on commas that are not inside parentheses.

    Parameters
    ----------
    text : str
        A column list or an ``ALTER TABLE`` action list.

    Returns
    -------
    list[str]
        The stripped, non-empty clauses.
    """
    clauses, depth, current = [], 0, []
    for char in text:
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        if char == "," and depth == 0:
            clauses.append("".join(current))
            current = []
        else:
            current.append(char)
    clauses.append("".join(current))
    return [clause.strip() for clause in clauses if clause.strip()]


def _table_body(statement: str) -> str:
    """Return the text inside the outer parentheses of ``CREATE TABLE``.

    Parameters
    ----------
    statement : str
        A ``CREATE TABLE`` statement.

    Returns
    -------
    str
        The column and constraint list, or an empty string when there is none.
    """
    open_at = statement.find("(")
    if open_at == -1:
        return ""
    depth = 0
    for index in range(open_at, len(statement)):
        depth += {"(": 1, ")": -1}.get(statement[index], 0)
        if depth == 0:
            return statement[open_at + 1 : index]
    return statement[open_at + 1 :]


def _constraint_problems(clauses: list[str]) -> Iterator[str]:
    """Check that each clause defining a constraint names it with the right prefix.

    Parameters
    ----------
    clauses : list[str]
        Column, constraint or ``ADD`` clauses.

    Yields
    ------
    str
        One message per problem (without the location prefix).
    """
    for clause in clauses:
        prefix = next(
            (p for pattern, p in CONSTRAINT_KINDS if pattern.search(clause)), None
        )
        if prefix is None:
            continue
        name = CONSTRAINT_NAME.search(clause)
        short = " ".join(clause.split())[:60]
        if name is None:
            yield (
                f"unnamed constraint in `{short}`; add `CONSTRAINT {prefix}...` so the name matches "
                "the ORM naming convention"
            )
        elif not name.group(1).lower().startswith(prefix):
            yield (
                f"constraint `{name.group(1)}` should start with `{prefix}` "
                "(the ORM naming convention in app/models/base.py)"
            )


def _statement_problems(statement: str, raw: str) -> Iterator[str]:
    """Check one statement.

    Parameters
    ----------
    statement : str
        Masked statement text.
    raw : str
        The whole original file, for directives that live in comments.

    Yields
    ------
    str
        One message per problem (without the location prefix).
    """
    head = statement.split(None, 1)[0].upper()
    destructive = None
    if head == "TRUNCATE":
        destructive = "TRUNCATE"
    elif head == "DELETE" and not re.search(r"\bWHERE\b", statement, re.I):
        destructive = "DELETE without WHERE"
    elif (drop := DROP.search(statement)) is not None:
        destructive = f"DROP {drop.group(1).upper()}"
    if destructive and not ALLOW_DESTRUCTIVE.search(raw):
        yield (
            f"destructive statement `{destructive}`; needs `-- allow-destructive: <KEY> AC-n` "
            "naming the acceptance criterion that requires it"
        )
    if re.search(r"\bCONCURRENTLY\b", statement, re.I) and NO_TRANSACTION not in raw:
        yield f"`CONCURRENTLY` needs `-- {NO_TRANSACTION}` and a migration of its own"
    if CREATE_TABLE.match(statement):
        yield from _constraint_problems(_top_level_split(_table_body(statement)))
    elif (alter := ALTER_TABLE.match(statement)) is not None:
        actions = _top_level_split(alter.group(1))
        yield from _constraint_problems(
            [a for a in actions if a.upper().startswith("ADD")]
        )
    elif (index := CREATE_INDEX.match(statement)) is not None:
        name = (index.group(2) or "").lower()
        allowed = ("ix_", "uq_") if index.group(1) else ("ix_",)
        if not name:
            yield "unnamed index; name it `ix_<table>_<column>`"
        elif not name.startswith(allowed):
            yield f"index `{name}` should start with `{'` or `'.join(allowed)}`"


def lint_sql(sql: str, name: str) -> list[str]:
    """Return every safety problem in one migration.

    Parameters
    ----------
    sql : str
        Migration source.
    name : str
        Display name used in the messages.

    Returns
    -------
    list[str]
        ``name:line: message`` strings; empty when the migration is safe.
    """
    return [
        f"{name}:{line}: {problem}"
        for line, statement in _statements(_mask(sql))
        for problem in _statement_problems(statement, sql)
    ]


def _git(root: Path, *args: str) -> list[str]:
    """Run git and return its output lines.

    Parameters
    ----------
    root : Path
        Repository root.
    *args : str
        Git arguments.

    Returns
    -------
    list[str]
        Non-empty output lines.
    """
    result = subprocess.run(
        ["git", *args], cwd=root, check=True, capture_output=True, text=True
    )
    return [line for line in result.stdout.splitlines() if line.strip()]


def applied_edits(root: Path, base: str) -> list[str]:
    """Report migrations that exist on ``base`` and were changed since this branch left it.

    Parameters
    ----------
    root : Path
        Repository root.
    base : str
        The ref whose migrations count as applied, usually ``main``.

    Returns
    -------
    list[str]
        One message per edited or deleted applied migration.
    """
    # Diff against the merge base, not the tip of `base`: a migration that landed on `base` after
    # this branch was cut is absent from the working tree but is not an edit made here.
    fork_point = _git(root, "merge-base", base, "HEAD")[0]
    applied = set(_git(root, "ls-tree", "-r", "--name-only", base, "--", MIGRATIONS))
    changed = set(_git(root, "diff", "--name-only", fork_point, "--", MIGRATIONS))
    return [
        f"{path}: applied migrations are immutable; revert this edit and add a new migration instead"
        for path in sorted(applied & changed)
    ]


def main(argv: list[str]) -> int:
    """Check migration files and print the problems.

    Parameters
    ----------
    argv : list[str]
        Command-line arguments, program name first.

    Returns
    -------
    int
        ``0`` when every migration is safe, ``1`` otherwise.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="*", type=Path, help="defaults to every V*.sql")
    parser.add_argument(
        "--root", type=Path, default=Path(__file__).resolve().parents[4]
    )
    parser.add_argument(
        "--base", help="also fail on edits to migrations present on this ref"
    )
    args = parser.parse_args(argv[1:])
    files = args.files or sorted((args.root / MIGRATIONS).glob("V*.sql"))
    problems = [
        problem
        for path in files
        for problem in lint_sql(path.read_text(encoding="utf-8"), path.name)
    ]
    if args.base:
        problems += applied_edits(args.root, args.base)
    for problem in problems:
        print(f"Migration check: {problem}", file=sys.stderr)
    if not problems:
        print("Migration check passed")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
