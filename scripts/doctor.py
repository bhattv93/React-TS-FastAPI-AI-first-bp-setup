"""Check that this machine and checkout are ready to work in (``just doctor``).

Reports, each with the command that fixes it:

* errors (exit code 1): a required tool is missing (git, uv, pnpm, just), a Claude Code hook cannot run
  (hooks fail open, so a hook that cannot start silently stops protecting the repo), or the git
  pre-commit and commit-msg hooks are not installed
* warnings: Docker is missing or not running, ``gh`` is missing, a dev port is taken, and leftover
  ``@org/`` or ``AIFS`` placeholders that an adopting project should replace

Warnings do not fail a run in the template itself, which keeps its placeholders on purpose; an adopting
project runs ``just doctor --strict`` so they do. Standard library only, so it runs before ``just setup``.
"""

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REQUIRED_TOOLS = {
    "git": "install Git from https://git-scm.com",
    "uv": "install uv from https://docs.astral.sh/uv (Windows: winget install astral-sh.uv)",
    "pnpm": "install pnpm from https://pnpm.io/installation (or: corepack enable)",
    "just": "install just (Windows: winget install Casey.Just, macOS: brew install just)",
}
OPTIONAL_TOOLS = {
    "docker": "needed for `just db-up` and the integration tests; install Docker Desktop",
    "gh": "needed to open and check pull requests; install the GitHub CLI from https://cli.github.com",
}
PORTS = {8000: "backend", 5173: "frontend"}
GIT_HOOKS = ("pre-commit", "commit-msg")
PLACEHOLDERS = {
    "@org/": "placeholder `@org/...` teams (replace them with your GitHub teams, or CODEOWNERS protects nothing)",
    "AIFS": "the example key `AIFS` (replace it with your Jira project key)",
    "your-company.atlassian.net": "the example Jira URL (replace it with your Jira site)",
    "The AI-First Boilerplate Authors": "the template's copyright holder (replace it, or change the licence)",
}
PLACEHOLDER_GUIDE = "run `just init` (see docs/11-adoption-playbook.md)"
HOOK_TIMEOUT_SECONDS = 30
MAX_FILES_SHOWN = 5

Runner = Callable[..., subprocess.CompletedProcess[str]]
Which = Callable[[str], str | None]


@dataclass(frozen=True)
class Finding:
    """One thing the doctor wants the user to know.

    Parameters
    ----------
    level : str
        ``"error"`` (fails the run) or ``"warn"``.
    message : str
        What is wrong and how to fix it.
    """

    level: str
    message: str


def check_tools(which: Which) -> list[Finding]:
    """Report the tools that are not on ``PATH``.

    Parameters
    ----------
    which : Callable[[str], str or None]
        Looks a program up on ``PATH`` (``shutil.which``).

    Returns
    -------
    list[Finding]
        An error per missing required tool and a warning per missing optional one.
    """
    findings = [
        Finding("error", f"{tool} is not on PATH; {hint}")
        for tool, hint in REQUIRED_TOOLS.items()
        if which(tool) is None
    ]
    findings += [
        Finding("warn", f"{tool} is not on PATH; {hint}")
        for tool, hint in OPTIONAL_TOOLS.items()
        if which(tool) is None
    ]
    return findings


def _is_example_location(path: str) -> bool:
    """Return whether a path may keep the example key (docs, tests and this script).

    Parameters
    ----------
    path : str
        POSIX path relative to the repository root.

    Returns
    -------
    bool
        ``True`` for paths that legitimately mention placeholders.
    """
    parts = path.split("/")
    return (
        parts[0] in {"docs", "tests"}
        or "tests" in parts
        or path in {"scripts/doctor.py", "scripts/init_project.py"}
    )


def _name_files(paths: list[str]) -> str:
    """Join file names, abbreviating a long list.

    Parameters
    ----------
    paths : list[str]
        File paths.

    Returns
    -------
    str
        The first few paths, then how many more there are.
    """
    shown = ", ".join(paths[:MAX_FILES_SHOWN])
    extra = len(paths) - MAX_FILES_SHOWN
    return f"{shown} and {extra} more" if extra > 0 else shown


def check_placeholders(root: Path, files: list[str]) -> list[Finding]:
    """Find template placeholders that were never replaced.

    Parameters
    ----------
    root : Path
        Repository root.
    files : list[str]
        Tracked files, as POSIX paths relative to ``root``.

    Returns
    -------
    list[Finding]
        One warning per placeholder, naming the files that still contain it.
    """
    found: dict[str, list[str]] = {token: [] for token in PLACEHOLDERS}
    for relative in files:
        if _is_example_location(relative):
            continue
        try:
            text = (root / relative).read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for token in PLACEHOLDERS:
            if token in text:
                found[token].append(relative)
    return [
        Finding(
            "warn",
            f"{PLACEHOLDERS[token]} in {_name_files(paths)}; {PLACEHOLDER_GUIDE}",
        )
        for token, paths in found.items()
        if paths
    ]


def hook_commands(
    root: Path, settings: Mapping[str, Any]
) -> list[tuple[str, str, list[str]]]:
    """List the command hooks of a Claude Code ``settings.json``.

    Parameters
    ----------
    root : Path
        Repository root, substituted for ``${CLAUDE_PROJECT_DIR}``.
    settings : Mapping[str, Any]
        Parsed ``.claude/settings.json``.

    Returns
    -------
    list[tuple[str, str, list[str]]]
        For each hook: the program, its ``.py`` script (empty when it has none) and the full argv.
    """
    commands = []
    for groups in settings.get("hooks", {}).values():
        for group in groups:
            for hook in group.get("hooks", []):
                if hook.get("type") != "command":
                    continue
                args = [
                    str(arg).replace("${CLAUDE_PROJECT_DIR}", str(root))
                    for arg in hook.get("args", [])
                ]
                script = next((arg for arg in args if arg.endswith(".py")), "")
                commands.append((hook["command"], script, [hook["command"], *args]))
    return commands


def check_hooks(
    root: Path, settings: Mapping[str, Any], which: Which, run: Runner
) -> list[Finding]:
    """Check that every Claude Code hook can start and exits cleanly on an empty event.

    Parameters
    ----------
    root : Path
        Repository root.
    settings : Mapping[str, Any]
        Parsed ``.claude/settings.json``.
    which : Callable[[str], str or None]
        Looks a program up on ``PATH``.
    run : Callable[..., subprocess.CompletedProcess[str]]
        Runs a command (``subprocess.run``).

    Returns
    -------
    list[Finding]
        An error per hook that would fail open.
    """
    findings = []
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(root)}
    for command, script, argv in hook_commands(root, settings):
        name = Path(script).name if script else command
        if which(command) is None:
            findings.append(
                Finding(
                    "error",
                    f"hook {name}: `{command}` is not on PATH, so the hook fails open and does not "
                    f"protect the repo; {REQUIRED_TOOLS.get(command, 'install it')}",
                )
            )
        elif script and not Path(script).exists():
            findings.append(
                Finding(
                    "error",
                    f"hook {name}: script is missing ({script}); restore it from git",
                )
            )
        else:
            try:
                result = run(
                    argv,
                    input="{}",
                    capture_output=True,
                    text=True,
                    timeout=HOOK_TIMEOUT_SECONDS,
                    check=False,
                    cwd=root,
                    env=env,
                )
            except subprocess.TimeoutExpired:
                findings.append(
                    Finding(
                        "error",
                        f"hook {name}: no answer within {HOOK_TIMEOUT_SECONDS}s",
                    )
                )
                continue
            if result.returncode != 0:
                detail = (result.stderr or "").strip().splitlines()[-1:] or [
                    "no output"
                ]
                findings.append(
                    Finding(
                        "error",
                        f"hook {name}: exited {result.returncode} on an empty event "
                        f"({detail[0]}); "
                        "run `just setup`, then run the command by hand to see the error",
                    )
                )
    return findings


def check_git_hooks(hooks_dir: Path) -> list[Finding]:
    """Check that the pre-commit and commit-msg git hooks are installed.

    Parameters
    ----------
    hooks_dir : Path
        The repository's git hooks directory.

    Returns
    -------
    list[Finding]
        An error per missing hook.
    """
    return [
        Finding("error", f"git hook {name} is not installed; run `just hooks`")
        for name in GIT_HOOKS
        if not (hooks_dir / name).exists()
    ]


def check_git_repo(root: Path, which: Which, run: Runner) -> list[Finding]:
    """Check that git can read this checkout.

    Without this, a repository git refuses (a bind mount owned by another user, for
    example) made the hook and placeholder checks vanish and the doctor report health.

    Parameters
    ----------
    root : Path
        Repository root.
    which : Callable[[str], str or None]
        Looks a program up on ``PATH``.
    run : Callable[..., subprocess.CompletedProcess[str]]
        Runs a command (``subprocess.run``).

    Returns
    -------
    list[Finding]
        An error when git cannot read the repository, a warning when the folder has
        no ``.git``. A missing git is reported by :func:`check_tools`.
    """
    if which("git") is None:
        return []
    if not (root / ".git").exists():
        return [
            Finding(
                "warn",
                "not a git repository; the git hook and placeholder checks are skipped",
            )
        ]
    result = run(
        ["git", "rev-parse", "--git-dir"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode == 0:
        return []
    reason = (result.stderr.strip().splitlines() or ["git failed"])[0]
    if "dubious ownership" in reason:
        return [
            Finding(
                "error",
                f"git refuses this checkout because another user owns it; run "
                f"`git config --global --add safe.directory {root}`",
            )
        ]
    return [Finding("error", f"git cannot read this repository: {reason}")]


def check_docker(which: Which, run: Runner) -> list[Finding]:
    """Check that the Docker daemon answers.

    Parameters
    ----------
    which : Callable[[str], str or None]
        Looks a program up on ``PATH``.
    run : Callable[..., subprocess.CompletedProcess[str]]
        Runs a command (``subprocess.run``).

    Returns
    -------
    list[Finding]
        A warning when Docker is installed but not running. A missing Docker is
        reported by :func:`check_tools`.
    """
    if which("docker") is None:
        return []
    try:
        result = run(
            ["docker", "info"],
            capture_output=True,
            text=True,
            timeout=HOOK_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return [Finding("warn", "docker did not answer; start Docker Desktop")]
    if result.returncode == 0:
        return []
    return [
        Finding(
            "warn",
            "Docker is installed but not running; start Docker Desktop "
            "(`just db-up` and the integration tests need it)",
        )
    ]


def check_ports(
    ports: Mapping[int, str], is_busy: Callable[[int], bool]
) -> list[Finding]:
    """Warn about dev-server ports that something else already holds.

    Parameters
    ----------
    ports : Mapping[int, str]
        Port to the service that wants it.
    is_busy : Callable[[int], bool]
        Whether something listens on a port.

    Returns
    -------
    list[Finding]
        A warning per busy port.
    """
    return [
        Finding(
            "warn",
            f"port {port} ({service}) is already in use; stop the other process "
            "or change the port",
        )
        for port, service in ports.items()
        if is_busy(port)
    ]


def _port_is_busy(port: int) -> bool:
    """Return whether something accepts connections on ``localhost:port``.

    Parameters
    ----------
    port : int
        TCP port.

    Returns
    -------
    bool
        ``True`` when a connection succeeds.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def exit_code(findings: list[Finding], strict: bool) -> int:
    """Decide the process exit code.

    Parameters
    ----------
    findings : list[Finding]
        Everything the checks found.
    strict : bool
        Treat warnings as failures too.

    Returns
    -------
    int
        ``1`` when there is an error, or a warning under ``strict``; otherwise ``0``.
    """
    failing = {"error", "warn"} if strict else {"error"}
    return 1 if any(f.level in failing for f in findings) else 0


def report(findings: list[Finding]) -> None:
    """Print the findings and a one-line summary.

    Parameters
    ----------
    findings : list[Finding]
        Everything the checks found.
    """
    for finding in findings:
        label = "ERROR" if finding.level == "error" else "WARN "
        print(f"{label} {finding.message}")
    errors = sum(f.level == "error" for f in findings)
    warnings = len(findings) - errors
    if findings:
        print(f"\n{errors} error(s), {warnings} warning(s)")
    else:
        print("Everything is healthy.")


def _git_lines(root: Path, *args: str) -> list[str]:
    """Run git in ``root`` and return its output lines, or nothing when git fails.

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
    try:
        result = subprocess.run(
            ["git", *args], cwd=root, capture_output=True, text=True, check=False
        )
    except OSError:
        return []
    return [line for line in result.stdout.splitlines() if line.strip()]


def main(argv: list[str]) -> int:
    """Run every check and print the result.

    Parameters
    ----------
    argv : list[str]
        Command-line arguments, program name first.

    Returns
    -------
    int
        Process exit code.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--root", type=Path, default=Path(__file__).resolve().parents[1]
    )
    parser.add_argument("--strict", action="store_true", help="fail on warnings too")
    args = parser.parse_args(argv[1:])
    root: Path = args.root
    settings_path = root / ".claude" / "settings.json"
    settings = (
        json.loads(settings_path.read_text(encoding="utf-8"))
        if settings_path.exists()
        else {}
    )
    hooks_dir = _git_lines(root, "rev-parse", "--git-path", "hooks")
    findings = (
        check_tools(shutil.which)
        + check_git_repo(root, shutil.which, subprocess.run)
        + check_hooks(root, settings, shutil.which, subprocess.run)
        + (check_git_hooks(root / hooks_dir[0]) if hooks_dir else [])
        + check_docker(shutil.which, subprocess.run)
        + check_ports(PORTS, _port_is_busy)
        + check_placeholders(root, _git_lines(root, "ls-files"))
    )
    report(findings)
    return exit_code(findings, args.strict)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
