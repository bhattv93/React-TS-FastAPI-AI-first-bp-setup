"""Apply this repository's GitHub settings from code (``just bootstrap-repo``).

Desired state, kept in git:

* the branch ruleset in ``.github/rulesets/main.json`` (PR required, ``gate`` required, CODEOWNERS
  review, squash only, no force push, no deletion)
* secret scanning, push protection, Dependabot alerts and security updates, private vulnerability
  reporting
* the ``claude-automation`` environment with required reviewers (give them with ``--reviewer``)

It is a **dry run** unless you pass ``--apply``: it reads the live settings through ``gh api``, prints what
would change and exits. ``--apply`` shows the same plan and asks for ``yes`` first (``--yes`` skips the
question). Rerunning is safe: only settings that differ are written. Standard library only.
"""

import argparse
import copy
import json
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

ENVIRONMENT = "claude-automation"
RULESET_FILE = Path(".github") / "rulesets" / "main.json"
CODEOWNERS_FILE = Path(".github") / "CODEOWNERS"
# Built from two parts on purpose: `just init` rewrites the literal everywhere it appears, which would turn
# this check into one that fails for every adopter.
PLACEHOLDER_OWNER = "@" + "org/"
SECURITY_FEATURES = (
    "secret_scanning",
    "secret_scanning_push_protection",
    "dependabot_security_updates",
)
Run = Callable[..., subprocess.CompletedProcess[str]]


class Api(Protocol):
    """The two GitHub calls the plan needs."""

    def get(self, path: str) -> Any:
        """Return the parsed JSON at ``path``, ``{}`` for an empty answer, ``None`` for a 404."""

    def send(self, method: str, path: str, body: Any = None) -> None:
        """Send a write request, raising ``RuntimeError`` on failure."""


class GhApi:
    """GitHub REST API through the ``gh`` CLI, so it reuses the user's login.

    Parameters
    ----------
    run : Callable[..., subprocess.CompletedProcess[str]]
        Runs a command (``subprocess.run``).
    """

    def __init__(self, run: Run = subprocess.run) -> None:
        self._run = run

    def get(self, path: str) -> Any:
        """Read ``path``; ``None`` means GitHub answered 404 (the thing is off or absent)."""
        done = self._run(
            ["gh", "api", path], capture_output=True, text=True, check=False
        )
        if done.returncode == 0:
            return json.loads(done.stdout) if done.stdout.strip() else {}
        if "404" in done.stderr:
            return None
        raise RuntimeError(done.stderr.strip() or f"gh api {path} failed")

    def send(self, method: str, path: str, body: Any = None) -> None:
        """Write to ``path`` with ``method``, sending ``body`` as JSON when there is one."""
        argv = ["gh", "api", "-X", method]
        if body is not None:
            argv += ["--input", "-"]
        done = self._run(
            [*argv, path],
            input=json.dumps(body) if body is not None else None,
            capture_output=True,
            text=True,
            check=False,
        )
        if done.returncode != 0:
            raise RuntimeError(done.stderr.strip() or f"gh api {method} {path} failed")


@dataclass(frozen=True)
class Step:
    """One line of the plan.

    Parameters
    ----------
    kind : str
        ``"create"``, ``"update"`` (both write) or ``"note"`` (information only).
    what : str
        What it does, in words.
    method, path, body
        The request that makes it so (empty for a note).
    """

    kind: str
    what: str
    method: str = ""
    path: str = ""
    body: Any = None


def load_ruleset(path: Path, approvals: int, code_owners: bool) -> dict[str, Any]:
    """Read the ruleset file and apply the command-line overrides to a copy.

    Parameters
    ----------
    path : Path
        The ruleset JSON.
    approvals : int
        Approving reviews required on a pull request.
    code_owners : bool
        Whether a CODEOWNERS review is required.

    Returns
    -------
    dict[str, Any]
        The ruleset to apply.
    """
    spec: dict[str, Any] = copy.deepcopy(json.loads(path.read_text(encoding="utf-8")))
    for rule in spec["rules"]:
        if rule["type"] == "pull_request":
            rule["parameters"]["required_approving_review_count"] = approvals
            rule["parameters"]["require_code_owner_review"] = code_owners
    return spec


def blockers(root: Path, code_owners: bool) -> list[str]:
    """List what makes the CODEOWNERS rule unsatisfiable, so applying it would lock everyone out.

    Parameters
    ----------
    root : Path
        Repository root.
    code_owners : bool
        Whether the ruleset requires a CODEOWNERS review.

    Returns
    -------
    list[str]
        Reasons to refuse; empty when it is safe.
    """
    if not code_owners:
        return []
    owners = root / CODEOWNERS_FILE
    if not owners.exists():
        return [f"{CODEOWNERS_FILE} is missing, so no review could satisfy the rule"]
    if PLACEHOLDER_OWNER in owners.read_text(encoding="utf-8"):
        return [
            f"{CODEOWNERS_FILE} still names the placeholder `{PLACEHOLDER_OWNER}` teams; run `just init`"
            " (or pass --skip-code-owners to leave the CODEOWNERS rule out)"
        ]
    return []


def resolve_reviewers(api: Api, names: list[str]) -> list[dict[str, Any]]:
    """Turn ``login`` and ``org/team`` names into the ids the environment API wants.

    Parameters
    ----------
    api : Api
        GitHub access.
    names : list[str]
        User logins, or ``org/team-slug`` for a team.

    Returns
    -------
    list[dict[str, Any]]
        ``{"type": "User" | "Team", "id": int}`` entries.

    Raises
    ------
    ValueError
        If a name does not exist.
    """
    found: list[dict[str, Any]] = []
    for name in names:
        is_team = "/" in name
        org, _, slug = name.partition("/")
        info = api.get(f"orgs/{org}/teams/{slug}" if is_team else f"users/{name}")
        if not info:
            raise ValueError(f"reviewer not found: {name}")
        found.append({"type": "Team" if is_team else "User", "id": info["id"]})
    return found


def _covers(live: Any, want: Any) -> bool:
    """True when ``live`` has everything in ``want`` (extra live fields are GitHub defaults)."""
    if isinstance(want, dict):
        return isinstance(live, dict) and all(
            key in live and _covers(live[key], value) for key, value in want.items()
        )
    if isinstance(want, list):
        return (
            isinstance(live, list)
            and len(live) == len(want)
            and all(_covers(a, b) for a, b in zip(live, want))
        )
    return bool(live == want)


def _ruleset_matches(live: dict[str, Any], want: dict[str, Any]) -> bool:
    """Compare a live ruleset with the file, ignoring the fields GitHub adds."""
    live_rules = {r["type"]: r.get("parameters", {}) for r in live.get("rules", [])}
    want_rules = {r["type"]: r.get("parameters", {}) for r in want["rules"]}
    return (
        live_rules.keys() == want_rules.keys()
        and all(_covers(live_rules[t], p) for t, p in want_rules.items())
        and all(live.get(k) == want[k] for k in ("name", "target", "enforcement"))
        and _covers(live.get("bypass_actors"), want["bypass_actors"])
        and _covers(live.get("conditions"), want["conditions"])
    )


def _plan_security(api: Api, repo: str) -> list[Step]:
    """Plan the repository security features."""
    steps: list[Step] = []
    live = (api.get(f"repos/{repo}") or {}).get("security_and_analysis") or {}
    off = {
        name: {"status": "enabled"}
        for name in SECURITY_FEATURES
        if (live.get(name) or {}).get("status") != "enabled"
    }
    if off:
        steps.append(
            Step(
                "update",
                f"Enable {', '.join(off)}",
                "PATCH",
                f"repos/{repo}",
                {"security_and_analysis": off},
            )
        )
    if api.get(f"repos/{repo}/vulnerability-alerts") is None:
        steps.append(
            Step(
                "update",
                "Enable Dependabot alerts",
                "PUT",
                f"repos/{repo}/vulnerability-alerts",
            )
        )
    private = api.get(f"repos/{repo}/private-vulnerability-reporting") or {}
    if not private.get("enabled"):
        steps.append(
            Step(
                "update",
                "Enable private vulnerability reporting",
                "PUT",
                f"repos/{repo}/private-vulnerability-reporting",
            )
        )
    return steps


def _plan_ruleset(api: Api, repo: str, ruleset: dict[str, Any]) -> list[Step]:
    """Plan the branch ruleset: create it, update it when it drifted, or leave it."""
    name = ruleset["name"]
    listed = api.get(f"repos/{repo}/rulesets") or []
    found = next((r for r in listed if r.get("name") == name), None)
    if found is None:
        return [
            Step(
                "create",
                f'Create ruleset "{name}"',
                "POST",
                f"repos/{repo}/rulesets",
                ruleset,
            )
        ]
    path = f"repos/{repo}/rulesets/{found['id']}"
    if _ruleset_matches(api.get(path) or {}, ruleset):
        return []
    return [
        Step(
            "update", f'Update ruleset "{name}" to match the file', "PUT", path, ruleset
        )
    ]


def _plan_environment(
    api: Api, repo: str, reviewers: list[dict[str, Any]]
) -> list[Step]:
    """Plan the ``claude-automation`` environment and its required reviewers."""
    path = f"repos/{repo}/environments/{ENVIRONMENT}"
    live = api.get(path)
    live_reviewers = {
        (r["type"], r["reviewer"]["id"])
        for rule in (live or {}).get("protection_rules", [])
        if rule.get("type") == "required_reviewers"
        for r in rule.get("reviewers", [])
    }
    if not reviewers:
        if live_reviewers:
            return []
        return [
            Step(
                "note",
                f"Environment `{ENVIRONMENT}` has no required reviewers: pass --reviewer"
                " USER (or ORG/TEAM) so the AI automation jobs wait for a human",
            )
        ]
    wanted = {(r["type"], r["id"]) for r in reviewers}
    if live is not None and wanted <= live_reviewers:
        return []
    kind = "create" if live is None else "update"
    return [
        Step(
            kind,
            f"Set the required reviewers of environment `{ENVIRONMENT}`",
            "PUT",
            path,
            {"reviewers": reviewers, "prevent_self_review": False},
        )
    ]


def plan(
    api: Api, repo: str, ruleset: dict[str, Any], reviewers: list[dict[str, Any]]
) -> list[Step]:
    """Compare the live repository with the desired state and list what differs.

    Parameters
    ----------
    api : Api
        GitHub access (reads only).
    repo : str
        ``owner/name``.
    ruleset : dict[str, Any]
        The desired branch ruleset.
    reviewers : list[dict[str, Any]]
        Resolved required reviewers for the environment.

    Returns
    -------
    list[Step]
        Empty when the repository already matches.
    """
    return (
        _plan_security(api, repo)
        + _plan_environment(api, repo, reviewers)
        + _plan_ruleset(api, repo, ruleset)
    )


def detect_repo(run: Run = subprocess.run) -> str:
    """Ask ``gh`` which repository this checkout belongs to.

    Parameters
    ----------
    run : Callable[..., subprocess.CompletedProcess[str]]
        Runs a command (``subprocess.run``).

    Returns
    -------
    str
        ``owner/name``.

    Raises
    ------
    RuntimeError
        If ``gh`` cannot tell; pass ``--repo``.
    """
    done = run(
        ["gh", "repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner"],
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode != 0 or not done.stdout.strip():
        raise RuntimeError(
            "cannot tell which repository this is; pass --repo OWNER/NAME"
        )
    return str(done.stdout.strip())


def _print_plan(repo: str, steps: list[Step]) -> None:
    """Print the plan, one line per step."""
    print(f"Plan for {repo}:")
    for step in steps:
        print(f"  [{step.kind}] {step.what}")


def main(
    argv: list[str],
    api: Api | None = None,
    ask: Callable[[str], str] = input,
) -> int:
    """Plan the settings and, with ``--apply``, write them.

    Parameters
    ----------
    argv : list[str]
        Command-line arguments, program name first.
    api : Api | None
        GitHub access; the real one (``gh``) when omitted.
    ask : Callable[[str], str]
        Asks the user a question (``input``).

    Returns
    -------
    int
        0 on success or a dry run, 1 when declined or a write failed, 2 on a usage problem.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", help="owner/name (default: the current gh repo)")
    parser.add_argument(
        "--root", type=Path, default=Path(__file__).resolve().parents[1]
    )
    parser.add_argument(
        "--reviewer", action="append", default=[], metavar="USER|ORG/TEAM"
    )
    parser.add_argument(
        "--approvals", type=int, default=1, help="required approving reviews"
    )
    parser.add_argument("--skip-code-owners", action="store_true")
    parser.add_argument(
        "--apply", action="store_true", help="write the changes (default: dry run)"
    )
    parser.add_argument(
        "--yes", action="store_true", help="with --apply, do not ask first"
    )
    args = parser.parse_args(argv[1:])
    api = api or GhApi()
    try:
        repo = args.repo or detect_repo()
        reviewers = resolve_reviewers(api, args.reviewer)
        ruleset = load_ruleset(
            args.root / RULESET_FILE, args.approvals, not args.skip_code_owners
        )
        steps = plan(api, repo, ruleset, reviewers)
    except (RuntimeError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    problems = blockers(args.root, not args.skip_code_owners)
    changes = [s for s in steps if s.kind != "note"]
    _print_plan(repo, steps)
    if not changes:
        print("Nothing to change.")
    if not args.apply:
        for problem in problems:
            print(f"Would refuse --apply: {problem}")
        print(
            "Dry run: nothing was changed. Run again with --apply to make these changes."
        )
        return 0
    if problems:
        for problem in problems:
            print(f"error: {problem}", file=sys.stderr)
        return 2
    if not changes:
        return 0
    if (
        not args.yes
        and ask(f"Apply {len(changes)} change(s) to {repo}? Type yes: ").strip()
        != "yes"
    ):
        print("Stopped: nothing was changed.")
        return 1
    try:
        for step in changes:
            api.send(step.method, step.path, step.body)
            print(f"done: {step.what}")
    except RuntimeError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
