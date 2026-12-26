"""Check that dependencies resolve consistently and carry no known vulnerabilities.

One implementation is used locally (``just deps-check``) and in CI, so the results always agree.

Usage::

    python scripts/check_deps.py [backend|frontend|all]

Backend: lockfile matches ``pyproject.toml``, installed packages are mutually compatible, and
``pip-audit`` finds no known vulnerabilities.

Frontend: ``pnpm audit`` finds no high or critical vulnerabilities, and the dependency graph resolves **from
scratch** with strict peer dependencies (a stale lockfile can hide unmet peers).

Exceptions: a finding that cannot be fixed in time is recorded in ``.github/security-exceptions.json`` (see
``docs/07-engineering-process/vulnerability-management.md``). Each needs a ticket, a reason, a mitigation, an
approver and an expiry within 90 days. A complete, current backend exception is passed to ``pip-audit``; an
incomplete or expired one fails the run and suppresses nothing.

Requires ``uv`` and ``pnpm`` on ``PATH`` and the dependencies already installed.
"""

import json
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
EXCEPTIONS_FILE = ROOT / ".github" / "security-exceptions.json"
EXCEPTION_FIELDS = (
    "id",
    "ecosystem",
    "package",
    "ticket",
    "reason",
    "mitigation",
    "approved-by",
    "approved",
    "expires",
)
MAX_EXCEPTION_DAYS = 90
Runner = Callable[[list[str], Path], int]


@dataclass(frozen=True)
class Check:
    """One named check that returns a process-style exit code."""

    name: str
    run: Callable[[Runner], int]


def run_command(command: list[str], cwd: Path) -> int:
    """Run a command, streaming its output.

    Parameters
    ----------
    command : list[str]
        Program and arguments. The program is resolved through ``PATH`` (so ``pnpm.cmd`` works on Windows).
    cwd : Path
        Working directory.

    Returns
    -------
    int
        The exit code, or ``127`` when the program cannot be found.
    """
    program = shutil.which(command[0])
    if program is None:
        print(f"  command not found: {command[0]}", file=sys.stderr)
        return 127
    return subprocess.run([program, *command[1:]], cwd=cwd, check=False).returncode


def _command_check(name: str, command: list[str], cwd: Path) -> Check:
    """Build a check that runs one command.

    Parameters
    ----------
    name : str
        Human-readable name.
    command : list[str]
        Command to run.
    cwd : Path
        Working directory.

    Returns
    -------
    Check
        The check.
    """
    return Check(name, lambda runner: runner(command, cwd))


def _fresh_peer_resolution(runner: Runner) -> int:
    """Resolve the frontend dependency graph from scratch with strict peer dependencies.

    A copy of ``package.json`` and ``pnpm-workspace.yaml`` is resolved in a temporary directory with no
    lockfile, so peers hidden by a stale lockfile are reported. Nothing in the repository is modified.

    Parameters
    ----------
    runner : Runner
        Command runner.

    Returns
    -------
    int
        Exit code of the resolution.
    """
    frontend = ROOT / "frontend"
    with tempfile.TemporaryDirectory(prefix="peercheck-") as tmp:
        for name in ("package.json", "pnpm-workspace.yaml"):
            source = frontend / name
            if source.exists():
                shutil.copy(source, Path(tmp) / name)
        return runner(
            ["pnpm", "install", "--lockfile-only", "--strict-peer-dependencies"],
            Path(tmp),
        )


def _problems_with(item: dict[str, Any], today: date) -> list[str]:
    """List what is wrong with one exception entry (empty when it is complete and current)."""
    name = item.get("id") or "(no id)"
    missing = [
        f
        for f in EXCEPTION_FIELDS
        if not (isinstance(item.get(f), str) and item[f].strip())
    ]
    if missing:
        return [f"exception {name}: missing {', '.join(missing)}"]
    if item["ecosystem"] != "backend":
        return [
            f"exception {name}: only backend (pip-audit) exceptions are wired; "
            "ask a maintainer about a frontend one"
        ]
    try:
        approved = date.fromisoformat(item["approved"])
        expires = date.fromisoformat(item["expires"])
    except ValueError:
        return [f"exception {name}: approved and expires must be dates like 2027-01-31"]
    if approved > today:
        return [f"exception {name}: approved is in the future"]
    if expires < approved:
        return [f"exception {name}: expires is before it was approved"]
    if (expires - approved).days > MAX_EXCEPTION_DAYS:
        return [f"exception {name}: lasts more than {MAX_EXCEPTION_DAYS} days"]
    if expires < today:
        return [
            f"exception {name}: expired on {expires}; fix the finding or renew it with approval"
        ]
    return []


def load_exceptions(path: Path, today: date) -> tuple[list[str], list[str]]:
    """Read the exceptions file.

    Parameters
    ----------
    path : Path
        ``.github/security-exceptions.json``; a missing file means no exceptions.
    today : date
        The date to test expiry against.

    Returns
    -------
    tuple[list[str], list[str]]
        The advisory ids that may be ignored, and the problems found. An entry with any problem
        suppresses nothing.
    """
    if not path.exists():
        return [], []
    try:
        items = json.loads(path.read_text(encoding="utf-8"))["exceptions"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        return [], [f"{path.name} is not a valid exceptions file: {error!r}"]
    if not isinstance(items, list):
        return [], [f"{path.name}: 'exceptions' must be a list"]
    active: list[str] = []
    problems: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            problems.append(f"{path.name}: every exception must be an object")
            continue
        found = _problems_with(item, today)
        problems += found
        if not found:
            active.append(item["id"])
    return active, problems


def _exceptions_check(path: Path, today: date) -> Check:
    """Build the check that fails while any exception is incomplete, unapproved or expired."""

    def run(_runner: Runner) -> int:
        problems = load_exceptions(path, today)[1]
        for problem in problems:
            print(problem, file=sys.stderr)
        return 1 if problems else 0

    return Check("exceptions: approved, complete and not expired", run)


def build_checks(
    target: str, exceptions_path: Path = EXCEPTIONS_FILE, today: date | None = None
) -> list[Check]:
    """Return the checks for ``target``.

    Parameters
    ----------
    target : str
        ``backend``, ``frontend`` or ``all``.
    exceptions_path : Path, optional
        The security exceptions file; injectable for tests.
    today : date | None, optional
        The date to test expiry against; today when omitted.

    Returns
    -------
    list[Check]
        Checks to run, in order.
    """
    today = today or date.today()
    ignored = [
        arg
        for vuln in load_exceptions(exceptions_path, today)[0]
        for arg in ("--ignore-vuln", vuln)
    ]
    backend = ROOT / "backend"
    frontend = ROOT / "frontend"
    checks: list[Check] = []
    if target in {"backend", "all"}:
        checks += [
            _command_check(
                "backend: lockfile matches pyproject.toml",
                ["uv", "lock", "--check"],
                backend,
            ),
            _command_check(
                "backend: installed packages are compatible",
                ["uv", "pip", "check"],
                backend,
            ),
            _command_check(
                "backend: pip-audit (known vulnerabilities)",
                ["uv", "run", "pip-audit", *ignored],
                backend,
            ),
        ]
    if target in {"frontend", "all"}:
        checks += [
            _command_check(
                "frontend: pnpm audit (high and critical)",
                ["pnpm", "audit", "--audit-level=high"],
                frontend,
            ),
            Check(
                "frontend: peer dependencies resolve from scratch",
                _fresh_peer_resolution,
            ),
        ]
    checks.append(_exceptions_check(exceptions_path, today))
    return checks


def run_checks(checks: list[Check], runner: Runner = run_command) -> list[str]:
    """Run every check and collect the names of the ones that failed.

    Parameters
    ----------
    checks : list[Check]
        Checks to run.
    runner : Runner, optional
        Command runner; injectable for tests.

    Returns
    -------
    list[str]
        Names of failed checks; empty when everything passed.
    """
    failed: list[str] = []
    for check in checks:
        print(f"\n== {check.name}")
        if check.run(runner) != 0:
            failed.append(check.name)
    return failed


def main(argv: list[str]) -> int:
    """Run the dependency checks.

    Parameters
    ----------
    argv : list[str]
        Command-line arguments; an optional first argument selects ``backend``, ``frontend`` or ``all``.

    Returns
    -------
    int
        ``0`` when all checks pass, ``1`` when any fails, ``2`` for a bad argument.
    """
    target = argv[1] if len(argv) > 1 else "all"
    if target not in {"backend", "frontend", "all"}:
        print("usage: check_deps.py [backend|frontend|all]", file=sys.stderr)
        return 2
    failed = run_checks(build_checks(target))
    if failed:
        print("\nDependency checks FAILED:", file=sys.stderr)
        for name in failed:
            print(f"  - {name}", file=sys.stderr)
        return 1
    print("\nAll dependency checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
