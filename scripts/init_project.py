"""Replace the template's placeholders with your project's names (``just init``).

Replaces, in the places ``docs/11-adoption-playbook.md`` lists:

* ``AIFS`` with your Jira project key (CI PR-title check, skills, hooks, ``CLAUDE.md``, ...)
* ``@org/`` with ``@<your-org>/`` in ``.github/CODEOWNERS``
* ``https://your-company.atlassian.net`` with your Jira URL (optional)
* ``The AI-First Boilerplate Authors`` with your copyright holder (optional)
* ``ai-first``, ``ai-first-backend`` and ``ai-first-frontend`` with your product name

``docs/`` and the tests keep their examples on purpose, and so does ``README.md``: rewrite it yourself.
Nothing is written without ``--yes``; a run without it only lists what would change. A completed run
leaves ``.init-done`` and refuses to run again unless you pass ``--force``. Standard library only.

Example::

    just init --key ACME --product acme --org acme-inc --jira-url https://acme.atlassian.net --yes
"""

import argparse
import dataclasses
import re
import subprocess
import sys
from pathlib import Path

MARKER = ".init-done"
KEY_PATTERN = re.compile(r"[A-Z][A-Z0-9]+")
PRODUCT_PATTERN = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
ORG_PATTERN = re.compile(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*")
URL_PATTERN = re.compile(r"https://[^\s/]+(?:/\S*)?")
# Paths that keep the example key on purpose. Keep in step with ``doctor._is_example_location``.
EXAMPLE_FILES = {"scripts/doctor.py", "scripts/init_project.py"}
PRODUCT_FILES = {
    "backend/pyproject.toml",
    "backend/uv.lock",
    "frontend/package.json",
    ".github/workflows/_backend.yml",
    ".github/workflows/_security.yml",
}
NEXT_STEPS = (
    "Next: review `git diff`, rewrite README.md, then run `just setup`, `just check` and "
    "`just doctor --strict`."
)


@dataclasses.dataclass(frozen=True)
class Config:
    """The names that replace the template's placeholders.

    Parameters
    ----------
    key : str
        Jira project key, for example ``ACME``.
    product : str
        Lowercase product name used for package, image and compose names.
    org : str
        GitHub organisation whose teams own the code (``@<org>/maintainers`` and so on).
    jira_url : str or None
        Base URL of your Jira site; ``None`` leaves the placeholder.
    holder : str or None
        Copyright holder for ``LICENSE``; ``None`` leaves the placeholder.
    """

    key: str
    product: str
    org: str
    jira_url: str | None = None
    holder: str | None = None


def validate(config: Config) -> list[str]:
    """Check the values before anything is written.

    Parameters
    ----------
    config : Config
        The requested names.

    Returns
    -------
    list[str]
        One message per invalid value; empty when all are usable.
    """
    problems = []
    if not KEY_PATTERN.fullmatch(config.key):
        problems.append(f"key `{config.key}` must be 2+ capitals or digits, like ACME")
    if not PRODUCT_PATTERN.fullmatch(config.product):
        problems.append(
            f"product `{config.product}` must be lowercase words joined by hyphens, like acme-shop"
        )
    if not ORG_PATTERN.fullmatch(config.org):
        problems.append(
            f"org `{config.org}` must be a GitHub organisation name, like acme-inc"
        )
    if config.jira_url is not None and not URL_PATTERN.fullmatch(config.jira_url):
        problems.append(f"jira-url `{config.jira_url}` must start with https://")
    if config.holder is not None and (
        not config.holder.strip() or "\n" in config.holder
    ):
        problems.append("holder must be a non-empty single line")
    return problems


def _is_example_location(path: str) -> bool:
    """Return whether a path keeps the template's examples (docs, tests, README and these scripts).

    Parameters
    ----------
    path : str
        POSIX path relative to the repository root.

    Returns
    -------
    bool
        ``True`` for paths that ``init`` must not rewrite.
    """
    parts = path.split("/")
    return (
        parts[0] in {"docs", "tests"}
        or "tests" in parts
        or path in EXAMPLE_FILES
        or path == "README.md"
    )


def _rewrite(path: str, text: str, config: Config) -> str:
    """Apply every rule that covers ``path`` to its text.

    Parameters
    ----------
    path : str
        POSIX path relative to the repository root.
    text : str
        The file's current contents.
    config : Config
        The requested names.

    Returns
    -------
    str
        The rewritten contents (unchanged when no rule matches).
    """
    if path in PRODUCT_FILES:
        text = re.sub(
            r"(?<![\w/.-])ai-first-(backend|frontend)\b",
            lambda match: f"{config.product}-{match.group(1)}",
            text,
        )
    if path == "docker-compose.yml":
        text = re.sub(
            r"^name: ai-first(?=\r?$)",
            f"name: {config.product}",
            text,
            flags=re.MULTILINE,
        )
    if path == ".devcontainer/devcontainer.json":
        text = text.replace('"name": "ai-first"', f'"name": "{config.product}"')
    if _is_example_location(path):
        return text
    if config.jira_url is not None:
        text = text.replace(
            "https://your-company.atlassian.net", config.jira_url.rstrip("/")
        )
    if config.holder is not None:
        text = text.replace("The AI-First Boilerplate Authors", config.holder)
    text = text.replace("@org/", f"@{config.org}/")
    return re.sub(r"\bAIFS\b", config.key, text)


def plan(root: Path, files: list[str], config: Config) -> dict[str, str]:
    """Work out the new contents of every file that would change.

    Parameters
    ----------
    root : Path
        Repository root.
    files : list[str]
        Tracked files, as POSIX paths relative to ``root``.
    config : Config
        The requested names.

    Returns
    -------
    dict[str, str]
        Path to new contents, only for files that differ. Binary and missing files are skipped.
    """
    changes = {}
    for relative in files:
        try:
            old = (root / relative).read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        new = _rewrite(relative, old, config)
        if new != old:
            changes[relative] = new
    return changes


def apply(root: Path, changes: dict[str, str]) -> None:
    """Write the planned contents, byte for byte (line endings are kept).

    Parameters
    ----------
    root : Path
        Repository root.
    changes : dict[str, str]
        Output of :func:`plan`.
    """
    for relative, text in changes.items():
        (root / relative).write_bytes(text.encode("utf-8"))


def _tracked_files(root: Path) -> list[str]:
    """List the files git tracks.

    Parameters
    ----------
    root : Path
        Repository root.

    Returns
    -------
    list[str]
        Tracked paths, relative to ``root``.

    Raises
    ------
    RuntimeError
        When ``root`` is not a git checkout.
    """
    result = subprocess.run(
        ["git", "ls-files"], cwd=root, capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        raise RuntimeError("not a git checkout; run init inside the cloned repository")
    return [line for line in result.stdout.splitlines() if line.strip()]


def _marker_text(config: Config) -> str:
    """Describe a completed run for the marker file.

    Parameters
    ----------
    config : Config
        The names that were applied.

    Returns
    -------
    str
        Marker contents.
    """
    lines = [
        f"{field.name}: {getattr(config, field.name)}"
        for field in dataclasses.fields(config)
    ]
    return (
        "# Written by `just init`; delete it only to run init again.\n"
        + "\n".join(lines)
        + "\n"
    )


def main(argv: list[str]) -> int:
    """Validate the names, then list or apply the replacements.

    Parameters
    ----------
    argv : list[str]
        Command-line arguments, program name first.

    Returns
    -------
    int
        ``0`` on success, ``1`` for invalid values, a repeated run or a non-git folder.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--root", type=Path, default=Path(__file__).resolve().parents[1]
    )
    parser.add_argument("--key", required=True, help="Jira project key, like ACME")
    parser.add_argument("--product", required=True, help="product name, like acme-shop")
    parser.add_argument(
        "--org", required=True, help="GitHub organisation, like acme-inc"
    )
    parser.add_argument("--jira-url", help="Jira site, like https://acme.atlassian.net")
    # `just` joins its arguments into one unquoted string, so "Acme Inc." arrives as two words.
    parser.add_argument(
        "--holder", nargs="+", metavar="WORD", help="copyright holder for LICENSE"
    )
    parser.add_argument("--yes", action="store_true", help="write the changes")
    parser.add_argument(
        "--force", action="store_true", help="run again after a finished init"
    )
    args = parser.parse_args(argv[1:])
    holder = " ".join(args.holder) if args.holder else None
    config = Config(args.key, args.product, args.org, args.jira_url, holder)
    problems = validate(config)
    if problems:
        for problem in problems:
            print(f"init: {problem}", file=sys.stderr)
        return 1
    root: Path = args.root
    if (root / MARKER).exists() and not args.force:
        print(
            f"init: already done ({MARKER} exists); pass --force to run again",
            file=sys.stderr,
        )
        return 1
    try:
        changes = plan(root, _tracked_files(root), config)
    except RuntimeError as error:
        print(f"init: {error}", file=sys.stderr)
        return 1
    if not args.yes:
        print(f"Dry run: {len(changes)} file(s) would change; nothing was written.")
        for relative in sorted(changes):
            print(f"  {relative}")
        print("Re-run with --yes to apply.")
        return 0
    apply(root, changes)
    (root / MARKER).write_text(_marker_text(config), encoding="utf-8")
    print(f"Updated {len(changes)} file(s) and wrote {MARKER}.")
    print(NEXT_STEPS)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
