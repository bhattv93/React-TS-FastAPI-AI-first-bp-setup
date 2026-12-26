"""PreToolUse hook for shell commands: block the catastrophic ones and ask before the risky ones.

Permission rules in ``.claude/settings.json`` already deny force pushes, ``terraform apply`` and
``flyway clean``. This hook adds what a prefix rule cannot express:

* **Block** (exit code 2): recursive deletes aimed at the filesystem root, the home folder, the working
  folder, a wildcard or ``.git``, and raw disk writes (``dd of=/dev/...``, ``mkfs``).
* **Ask** (the user confirms): commands that destroy work but are usually intended, such as
  ``git reset --hard``, ``git clean -f``, ``DROP TABLE``, ``docker volume rm``, ``docker compose down -v``
  and ``curl ... | sh``.

It is a guard rail, not a boundary: it reads command text, so a command assembled in a variable or run
through ``sh -c`` can slip past. Git, CI and backups are the real backstops. It covers the ``Bash`` and
``PowerShell`` tools. Standard library only.
"""

import json
import re
import sys

# A command name counts only where a command can start: at the beginning, after `;`, `&`, `|`, `(` or a
# newline, or after `sudo` or `xargs`. A mention inside quotes, backticks or prose is not a command.
START = r"(?:^|[;&|(\n]|\bsudo\s|\bxargs\s)\s*"
RM = re.compile(START + r"(?<!git )rm\b([^;|&\n]*)")
REMOVE_ITEM = re.compile(r"(?i)\bRemove-Item\b([^;|&\n]*)")
DANGEROUS_TARGETS = {
    "/",
    "/*",
    "~",
    "~/",
    "~/*",
    "$home",
    "$home/",
    "$home/*",
    "${home}",
    "${home}/",
    "${home}/*",
    "$env:userprofile",
    "*",
    ".",
    "./",
    "./*",
    "..",
    "../",
    ".*",
    ".git",
    "./.git",
    "\\",
    ".\\",
}
DRIVE_ROOT = re.compile(r"^[A-Za-z]:[\\/]*\*?$")
BLOCKED = (
    (
        re.compile(START + r"dd\b[^;|&\n]*\bof=/dev/"),
        "writing straight to a disk device destroys its data",
    ),
    (
        re.compile(START + r"mkfs(?:\.\w+)?\b"),
        "formatting a filesystem destroys its data",
    ),
)
ASKED = (
    (re.compile(r"\bgit\s+reset\s+--hard\b"), "`git reset --hard` discards uncommitted work"),
    (re.compile(r"\bgit\s+clean\b[^;|&\n]*\s-[a-zA-Z]*f"), "`git clean -f` deletes untracked files"),
    (
        re.compile(r"\bgit\s+checkout\s+(?:--\s+)?\.(?=\s|$)"),
        "`git checkout .` discards uncommitted work",
    ),
    (re.compile(r"\bgit\s+restore\s+\.(?=\s|$)"), "`git restore .` discards uncommitted work"),
    (re.compile(r"\bgit\s+branch\s+-D\b"), "`git branch -D` deletes an unmerged branch"),
    (re.compile(r"\bgit\s+stash\s+(?:drop|clear)\b"), "dropping a stash loses its changes"),
    (
        re.compile(r"(?i)\bdrop\s+(?:table|database|schema)\b|\btruncate\s+table\b"),
        "this SQL deletes data",
    ),
    (re.compile(r"\bdocker\s+system\s+prune\b"), "`docker system prune` removes images and containers"),
    (re.compile(r"\bdocker\s+volume\s+(?:rm|prune)\b"), "removing a Docker volume deletes its data"),
    (
        re.compile(r"\bdocker[ -]compose\s+down\b[^;|&\n]*\s(?:-v|--volumes)\b"),
        "`down -v` deletes the database volume",
    ),
    (
        re.compile(r"\b(?:curl|wget)\b[^|\n]*\|\s*(?:sudo\s+)?(?:ba|z)?sh\b"),
        "piping a download into a shell runs code nobody reviewed",
    ),
    (re.compile(r"\bchmod\s+-R\s+0?777\b"), "`chmod -R 777` makes everything world-writable"),
)


def _dangerous(target: str) -> bool:
    """Return whether a delete target is the root, home, working folder, a wildcard or ``.git``."""
    return target.lower() in DANGEROUS_TARGETS or bool(DRIVE_ROOT.match(target))


def _recursive_delete_of_a_dangerous_target(tokens: list[str], recursive: bool) -> bool:
    """Return whether a delete command is recursive and names a dangerous target."""
    targets = [t for t in tokens if not t.startswith("-")]
    return recursive and any(_dangerous(t) for t in targets)


def _blocked(command: str) -> str | None:
    """Return the reason to block ``command``, or ``None``."""
    for match in RM.finditer(command):
        tokens = [t.strip("\"'") for t in match.group(1).split()]
        recursive = any(
            t == "--recursive" or (t.startswith("-") and not t.startswith("--") and "r" in t.lower())
            for t in tokens
        )
        if _recursive_delete_of_a_dangerous_target(tokens, recursive):
            return "this `rm -r` would delete the root, home, working folder, a wildcard or .git"
    for match in REMOVE_ITEM.finditer(command):
        tokens = [t.strip("\"'") for t in match.group(1).split()]
        recursive = any(t.lower().startswith("-r") for t in tokens)
        if _recursive_delete_of_a_dangerous_target(tokens, recursive):
            return "this `Remove-Item -Recurse` would delete a drive, home, the working folder or a wildcard"
    return next((reason for pattern, reason in BLOCKED if pattern.search(command)), None)


def evaluate(command: str) -> tuple[str, str] | None:
    """Decide what to do with a shell command.

    Parameters
    ----------
    command : str
        The command text the agent wants to run.

    Returns
    -------
    tuple[str, str] or None
        ``("block", reason)``, ``("ask", reason)``, or ``None`` when the command is fine.
    """
    reason = _blocked(command)
    if reason:
        return "block", reason
    for pattern, why in ASKED:
        if pattern.search(command):
            return "ask", why
    return None


def main() -> int:
    """Read the hook payload from stdin and block or question a risky command.

    Returns
    -------
    int
        ``2`` to block the call; ``0`` otherwise (with a JSON ``ask`` decision on stdout when the
        user should confirm).
    """
    try:
        payload = json.load(sys.stdin.buffer)  # UTF-8, not the locale
    except ValueError:  # bad JSON or bad bytes
        return 0
    tool_input = payload.get("tool_input") if isinstance(payload, dict) else None
    if not isinstance(tool_input, dict):
        return 0  # not a tool call we understand; never block on a shape problem
    command = tool_input.get("command") or ""
    verdict = evaluate(str(command))
    if verdict is None:
        return 0
    decision, reason = verdict
    if decision == "block":
        print(f"Blocked by repository policy: {reason}.", file=sys.stderr)
        return 2
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "ask",
                    "permissionDecisionReason": f"Confirm: {reason}.",
                }
            }
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
