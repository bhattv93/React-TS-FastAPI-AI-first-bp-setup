"""Lint the AI instruction files against the context budgets in docs/03-ai-first/md-governance.md.

Every token in an instruction file is paid for on every session, so the budgets are enforced, not
suggested:

* ``CLAUDE.md`` at most 150 lines; ``backend/``, ``frontend/``, ``infra/`` ``CLAUDE.md`` at most 100
* ``.github/copilot-instructions.md`` at most 30 lines
* each ``.claude/rules/**/*.md`` at most 60 lines and scoped with ``paths:``
* each ``.claude/skills/<name>/SKILL.md`` at most 500 lines, ``name`` equal to its folder, a
  ``description`` of at most 1024 characters (with ``when_to_use``, at most 1536 together), only known
  frontmatter fields, ``disable-model-invocation: true`` for anything that deploys or releases, and
  every agent named under ``## Delegates to`` must exist
* each skill bundle: every mentioned ``references/``, ``scripts/``, ``assets/`` or ``evals/`` file exists,
  references stay one level deep from ``SKILL.md``, reference files over 100 lines open with a
  ``## Contents`` heading, paths use forward slashes, and scripts are Python or Node
* each ``.claude/agents/<name>.md`` at most 100 lines with ``name``, ``description``, ``tools``,
  ``disallowedTools`` (must include Edit and Write: an agent that writes code should be a skill), a pinned
  ``model`` (cost routing: no agent silently inherits the most expensive model), a positive ``maxTurns``
  (a cost cap per delegation) and only known frontmatter fields
* unknown frontmatter fields are errors because Claude Code silently ignores them, so a typo does nothing
* no ``CLAUDE.md`` ``@``-imports of ``docs/`` (imports load in full, every session)

Usage::

    python3 scripts/check_ai_config.py [repo_root]
"""

import re
import sys
from pathlib import Path

LIMITS = {
    "CLAUDE.md": 150,
    "backend/CLAUDE.md": 100,
    "frontend/CLAUDE.md": 100,
    "infra/CLAUDE.md": 100,
    ".github/copilot-instructions.md": 30,
}
RULE_LINES = 60
SKILL_LINES = 500
AGENT_LINES = 100
DESCRIPTION_CHARS = 1024
LISTING_CHARS = 1536  # description + when_to_use share one cap in the skill listing
WRITE_TOOLS = frozenset({"Edit", "Write", "MultiEdit", "NotebookEdit"})
SIDE_EFFECT_WORDS = ("deploy", "release", "publish")
# Skill bundles (Anthropic skill best practices): references one level deep, a table of contents on long
# references, forward-slash paths, cross-platform scripts, and no mention of a bundled file that is missing.
REFERENCE_TOC_LINES = 100
SCRIPT_SUFFIXES = frozenset({".py", ".js", ".mjs", ".cjs", ".ts"})
BUNDLED_MENTION = re.compile(r"`((?:references|scripts|assets|evals)/[^`\s]+)`")
BACKSLASH_PATH = re.compile(
    r"\b[\w.-]+(?:\\[\w.-]+)+\.(?:py|md|ts|tsx|js|sql|json|toml|ya?ml|sh|ps1|txt)\b"
)
MD_LINK = re.compile(r"\]\(([^)#\s]+\.md)(?:#[^)]*)?\)")
TOC_HEADING = re.compile(r"^#{2,3}\s+(contents|table of contents)\s*$", re.IGNORECASE)
# Add a field here only after confirming it against the Claude Code docs (docs/03-ai-first/tool-parity.md).
AGENT_FIELDS = frozenset(
    {
        "name",
        "description",
        "tools",
        "disallowedTools",
        "model",
        "maxTurns",
        "effort",
        "skills",
        "color",
        "permissionMode",
    }
)
SKILL_FIELDS = frozenset(
    {
        "name",
        "description",
        "when_to_use",
        "argument-hint",
        "disable-model-invocation",
        "user-invocable",
        "allowed-tools",
        "hooks",
        "paths",
        "context",
        "agent",
        "model",
        "effort",
    }
)


def parse_frontmatter(text: str) -> dict[str, str]:
    """Parse the simple ``key: value`` frontmatter used by skills, agents and rules.

    Parameters
    ----------
    text : str
        File contents.

    Returns
    -------
    dict[str, str]
        Top-level keys mapped to their raw value (empty string for block lists such as ``paths:``).
        Empty when the file has no frontmatter.
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    data: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return data
        match = re.match(r"^([A-Za-z][\w-]*):\s*(.*)$", line)
        if match:
            data[match.group(1)] = match.group(2).strip().strip('"')
    return {}  # unterminated frontmatter


def _lines(path: Path) -> int:
    """Count the lines in a file.

    Parameters
    ----------
    path : Path
        File to measure.

    Returns
    -------
    int
        Number of lines.
    """
    return len(path.read_text(encoding="utf-8").splitlines())


def _check_budgets(root: Path) -> list[str]:
    """Check instruction-file size budgets and forbidden imports.

    Parameters
    ----------
    root : Path
        Repository root.

    Returns
    -------
    list[str]
        Violations.
    """
    problems: list[str] = []
    for relative, limit in LIMITS.items():
        path = root / relative
        if path.exists() and _lines(path) > limit:
            problems.append(
                f"{relative}: {_lines(path)} lines exceeds the budget of {limit}"
            )
    for path in root.rglob("CLAUDE.md"):
        if any(part in {"node_modules", ".venv"} for part in path.parts):
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if re.search(r"(^|\s)@docs/", line):
                problems.append(
                    f"{path.relative_to(root).as_posix()}:{number}: do not @-import docs into CLAUDE.md "
                    "(imports load every session); link to them instead"
                )
    return problems


def _check_rules(root: Path) -> list[str]:
    """Check path-scoped rule files.

    Parameters
    ----------
    root : Path
        Repository root.

    Returns
    -------
    list[str]
        Violations.
    """
    problems: list[str] = []
    for path in sorted((root / ".claude" / "rules").rglob("*.md")):
        name = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8")
        if _lines(path) > RULE_LINES:
            problems.append(
                f"{name}: {_lines(path)} lines exceeds the budget of {RULE_LINES}"
            )
        if "paths" not in parse_frontmatter(text):
            problems.append(
                f"{name}: rules must declare `paths:` so they load only when relevant"
            )
    return problems


def _unknown_fields(
    name: str, meta: dict[str, str], known: frozenset[str]
) -> list[str]:
    """Flag frontmatter fields Claude Code would silently ignore.

    Parameters
    ----------
    name : str
        Display name of the file being checked.
    meta : dict[str, str]
        Parsed frontmatter.
    known : frozenset[str]
        Fields this repository allows.

    Returns
    -------
    list[str]
        One violation per unknown field.
    """
    return [
        f"{name}: unknown frontmatter field `{field}` (Claude ignores it silently; "
        "fix the spelling or add it to the allow-list in scripts/check_ai_config.py)"
        for field in meta
        if field not in known
    ]


def _delegated_agents(text: str) -> list[str]:
    """List the agent names under a skill's ``## Delegates to`` heading.

    Parameters
    ----------
    text : str
        Contents of a ``SKILL.md`` file.

    Returns
    -------
    list[str]
        Names written as ``- `agent-name`...`` bullets before the next heading.
    """
    names: list[str] = []
    inside = False
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        elif in_fence:
            continue  # a `#` inside a code block is a comment, not a heading
        elif line.startswith("#"):
            inside = line.strip().lower() == "## delegates to"
        elif inside:
            match = re.match(r"^[-*]\s+`([\w-]+)`", line)
            if match:
                names.append(match.group(1))
    return names


def _check_skills(root: Path) -> list[str]:
    """Check skill definitions.

    Parameters
    ----------
    root : Path
        Repository root.

    Returns
    -------
    list[str]
        Violations.
    """
    problems: list[str] = []
    agents = {path.stem for path in (root / ".claude" / "agents").glob("*.md")}
    for path in sorted((root / ".claude" / "skills").glob("*/SKILL.md")):
        name = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8")
        meta = parse_frontmatter(text)
        folder = path.parent.name
        problems += _unknown_fields(name, meta, SKILL_FIELDS)
        problems += [
            f"{name}: delegates to unknown agent `{agent}` (no .claude/agents/{agent}.md)"
            for agent in _delegated_agents(text)
            if agent not in agents
        ]
        listing = len(meta.get("description", "")) + len(meta.get("when_to_use", ""))
        if listing > LISTING_CHARS:
            problems.append(
                f"{name}: description + when_to_use is {listing} chars; "
                f"the skill listing truncates at {LISTING_CHARS}"
            )
        if _lines(path) > SKILL_LINES:
            problems.append(
                f"{name}: {_lines(path)} lines exceeds the hard limit of {SKILL_LINES}"
            )
        if meta.get("name") != folder:
            problems.append(f"{name}: `name` must equal the folder name '{folder}'")
        description = meta.get("description", "")
        if not description:
            problems.append(
                f"{name}: missing `description` (it decides when the skill triggers)"
            )
        elif len(description) > DESCRIPTION_CHARS:
            problems.append(
                f"{name}: description is {len(description)} chars; keep it under {DESCRIPTION_CHARS}"
            )
        if (
            any(word in folder for word in SIDE_EFFECT_WORDS)
            and meta.get("disable-model-invocation") != "true"
        ):
            problems.append(
                f"{name}: side-effect skills must set `disable-model-invocation: true`"
            )
    return problems


def _check_skill_file(root: Path, skill: Path, path: Path) -> list[str]:
    """Check one Markdown file of a skill bundle.

    Parameters
    ----------
    root : Path
        Repository root.
    skill : Path
        The skill folder.
    path : Path
        A Markdown file inside it.

    Returns
    -------
    list[str]
        Violations.
    """
    problems: list[str] = []
    name = path.relative_to(root).as_posix()
    lines = path.read_text(encoding="utf-8").splitlines()
    for number, line in enumerate(lines, 1):
        problems += [
            f"{name}:{number}: use forward slashes in paths (`{match.group(0)}`)"
            for match in BACKSLASH_PATH.finditer(line)
        ]
        problems += [
            f"{name}: mentions `{mention}`, which does not exist"
            for mention in BUNDLED_MENTION.findall(line)
            if not (skill / mention).exists() and not (root / mention).exists()
        ]
    if path.name == "SKILL.md":
        return problems
    for target in MD_LINK.findall("\n".join(lines)):
        if (path.parent / target).resolve().is_relative_to(skill.resolve()):
            problems.append(
                f"{name}: links to {target}; keep references one level deep from SKILL.md "
                "(nested files may be read only partially)"
            )
    if len(lines) > REFERENCE_TOC_LINES and not any(
        TOC_HEADING.match(line) for line in lines[:20]
    ):
        problems.append(
            f"{name}: {len(lines)} lines and no `## Contents` near the top (reference files over "
            f"{REFERENCE_TOC_LINES} lines need a table of contents)"
        )
    return problems


def _check_skill_bundles(root: Path) -> list[str]:
    """Check the files bundled with each skill (references, scripts, assets, evals).

    Parameters
    ----------
    root : Path
        Repository root.

    Returns
    -------
    list[str]
        Violations.
    """
    problems: list[str] = []
    for skill_md in sorted((root / ".claude" / "skills").glob("*/SKILL.md")):
        skill = skill_md.parent
        for path in sorted(skill.rglob("*.md")):
            problems += _check_skill_file(root, skill, path)
        for path in sorted((skill / "scripts").rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                if path.suffix not in SCRIPT_SUFFIXES:
                    problems.append(
                        f"{path.relative_to(root).as_posix()}: write skill scripts in Python or "
                        "Node so they run on Windows, macOS and Linux"
                    )
    return problems


def _check_agents(root: Path) -> list[str]:
    """Check subagent definitions.

    Parameters
    ----------
    root : Path
        Repository root.

    Returns
    -------
    list[str]
        Violations.
    """
    problems: list[str] = []
    for path in sorted((root / ".claude" / "agents").glob("*.md")):
        name = path.relative_to(root).as_posix()
        meta = parse_frontmatter(path.read_text(encoding="utf-8"))
        if _lines(path) > AGENT_LINES:
            problems.append(
                f"{name}: {_lines(path)} lines exceeds the budget of {AGENT_LINES}"
            )
        if meta.get("name") != path.stem:
            problems.append(f"{name}: `name` must equal the file name '{path.stem}'")
        problems += _unknown_fields(name, meta, AGENT_FIELDS)
        one_line = "use a comma-separated list on one line, not a YAML list"
        reasons = {
            "model": " (pin a model so cost routing is explicit)",
            "maxTurns": " (cap the cost of one delegation)",
            "tools": f" ({one_line})",
            "disallowedTools": f" (state that the agent is read-only; {one_line})",
        }
        for required in (
            "description",
            "tools",
            "disallowedTools",
            "model",
            "maxTurns",
        ):
            if not meta.get(required):
                problems.append(
                    f"{name}: missing `{required}`{reasons.get(required, '')}"
                )
        turns = meta.get("maxTurns", "")
        if turns and not re.fullmatch(r"[1-9][0-9]*", turns):
            problems.append(f"{name}: `maxTurns` must be a positive integer")
        writers = WRITE_TOOLS & {
            tool.strip() for tool in meta.get("tools", "").split(",")
        }
        if writers:
            problems.append(
                f"{name}: read-only agents must not list {', '.join(sorted(writers))} in `tools` "
                "(an agent that writes code should be a skill)"
            )
        denied = {tool.strip() for tool in meta.get("disallowedTools", "").split(",")}
        if meta.get("disallowedTools") and not {"Edit", "Write"} <= denied:
            problems.append(f"{name}: `disallowedTools` must include Edit and Write")
    return problems


def check(root: Path) -> list[str]:
    """Return every AI-configuration violation under ``root``.

    Parameters
    ----------
    root : Path
        Repository root.

    Returns
    -------
    list[str]
        Human-readable violations; empty when everything complies.
    """
    return (
        _check_budgets(root)
        + _check_rules(root)
        + _check_skills(root)
        + _check_skill_bundles(root)
        + _check_agents(root)
    )


def main(argv: list[str]) -> int:
    """Run the check and print violations.

    Parameters
    ----------
    argv : list[str]
        Command-line arguments; an optional first argument is the repository root.

    Returns
    -------
    int
        ``0`` when compliant, ``1`` when there are violations.
    """
    root = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parents[1]
    problems = check(root)
    for problem in problems:
        print(f"AI config violation: {problem}", file=sys.stderr)
    if not problems:
        print("AI config check passed")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
