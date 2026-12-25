"""Repository settings as code (``scripts/bootstrap_repo.py``, ``.github/rulesets/main.json``)."""

import importlib.util
import json
import subprocess
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).parents[3]
SCRIPT = ROOT / "scripts" / "bootstrap_repo.py"
RULESET = ROOT / ".github" / "rulesets" / "main.json"
REPO = "acme/app"
# Built from two parts so `just init` does not rewrite it in an adopter's copy of this test.
PLACEHOLDER_TEAMS = "* @" + "org/maintainers\n"


@pytest.fixture(name="boot", scope="module")
def boot_fixture() -> ModuleType:
    spec = importlib.util.spec_from_file_location("bootstrap_repo", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeApi:
    """Answers GETs from a dict (a missing path is a 404) and records every write."""

    def __init__(self, live: dict[str, Any] | None = None) -> None:
        self.live = live or {}
        self.sent: list[tuple[str, str, Any]] = []

    def get(self, path: str) -> Any:
        return self.live.get(path)

    def send(self, method: str, path: str, body: Any = None) -> None:
        self.sent.append((method, path, body))


SECURE_REPO = {
    "security_and_analysis": {
        "secret_scanning": {"status": "enabled"},
        "secret_scanning_push_protection": {"status": "enabled"},
        "dependabot_security_updates": {"status": "enabled"},
    }
}


def _settled(boot: ModuleType) -> dict[str, Any]:
    """Live state in which everything but the environment already matches the spec."""
    ruleset = boot.load_ruleset(RULESET, approvals=1, code_owners=True)
    return {
        f"repos/{REPO}": SECURE_REPO,
        f"repos/{REPO}/vulnerability-alerts": {},
        f"repos/{REPO}/private-vulnerability-reporting": {"enabled": True},
        f"repos/{REPO}/rulesets": [{"id": 7, "name": "main"}],
        f"repos/{REPO}/rulesets/7": {**ruleset, "id": 7, "source": REPO},
    }


def _plan(
    boot: ModuleType, api: FakeApi, reviewers: list[dict[str, Any]] | None = None
):
    ruleset = boot.load_ruleset(RULESET, approvals=1, code_owners=True)
    return boot.plan(api, REPO, ruleset, reviewers or [])


# --- the ruleset file ---------------------------------------------------------------------------------


def _rules() -> dict[str, Any]:
    return {
        r["type"]: r.get("parameters") for r in json.loads(RULESET.read_text())["rules"]
    }


def test_ruleset_targets_the_default_branch_and_has_no_bypass() -> None:
    spec = json.loads(RULESET.read_text())
    assert spec["target"] == "branch"
    assert spec["enforcement"] == "active"
    assert spec["conditions"]["ref_name"]["include"] == ["~DEFAULT_BRANCH"]
    assert spec["bypass_actors"] == []


def test_ruleset_forbids_force_push_and_deletion() -> None:
    assert {"non_fast_forward", "deletion"} <= set(_rules())


def test_ruleset_requires_the_gate_check_up_to_date() -> None:
    checks = _rules()["required_status_checks"]
    assert checks["required_status_checks"] == [{"context": "gate"}]
    assert checks["strict_required_status_checks_policy"] is True


def test_ruleset_requires_squash_codeowner_review_and_resolved_threads() -> None:
    pr = _rules()["pull_request"]
    assert pr["allowed_merge_methods"] == ["squash"]
    assert pr["require_code_owner_review"] is True
    assert pr["dismiss_stale_reviews_on_push"] is True
    assert pr["required_review_thread_resolution"] is True
    assert pr["required_approving_review_count"] >= 1


def test_load_ruleset_applies_the_overrides(boot: ModuleType) -> None:
    spec = boot.load_ruleset(RULESET, approvals=0, code_owners=False)
    params = {r["type"]: r.get("parameters") for r in spec["rules"]}["pull_request"]
    assert params["required_approving_review_count"] == 0
    assert params["require_code_owner_review"] is False
    # The file on disk is the source of truth and is not changed by loading it.
    assert _rules()["pull_request"]["required_approving_review_count"] == 1


# --- planning -----------------------------------------------------------------------------------------


def test_a_settled_repo_needs_only_the_environment_note(boot: ModuleType) -> None:
    steps = _plan(boot, FakeApi(_settled(boot)))
    assert [s.kind for s in steps] == ["note"]
    assert "claude-automation" in steps[0].what


def test_a_missing_ruleset_is_created(boot: ModuleType) -> None:
    live = _settled(boot)
    live[f"repos/{REPO}/rulesets"] = []
    step = next(s for s in _plan(boot, FakeApi(live)) if s.kind == "create")
    assert (step.method, step.path) == ("POST", f"repos/{REPO}/rulesets")
    assert step.body["name"] == "main"


def test_a_drifted_ruleset_is_updated_in_place(boot: ModuleType) -> None:
    live = _settled(boot)
    drifted = json.loads(json.dumps(live[f"repos/{REPO}/rulesets/7"]))
    for rule in drifted["rules"]:
        if rule["type"] == "pull_request":
            rule["parameters"]["allowed_merge_methods"] = ["merge", "squash"]
    live[f"repos/{REPO}/rulesets/7"] = drifted
    step = next(s for s in _plan(boot, FakeApi(live)) if s.kind == "update")
    assert (step.method, step.path) == ("PUT", f"repos/{REPO}/rulesets/7")


def test_an_extra_live_rule_counts_as_drift(boot: ModuleType) -> None:
    live = _settled(boot)
    live[f"repos/{REPO}/rulesets/7"]["rules"].append({"type": "creation"})
    assert any(s.kind == "update" for s in _plan(boot, FakeApi(live)))


def test_extra_default_fields_on_a_live_rule_are_not_drift(boot: ModuleType) -> None:
    live = _settled(boot)
    for rule in live[f"repos/{REPO}/rulesets/7"]["rules"]:
        if rule["type"] == "pull_request":
            rule["parameters"]["required_reviewers"] = []
    assert not any(s.kind == "update" for s in _plan(boot, FakeApi(live)))


def test_only_disabled_security_features_are_patched(boot: ModuleType) -> None:
    live = _settled(boot)
    live[f"repos/{REPO}"] = {
        "security_and_analysis": {
            "secret_scanning": {"status": "enabled"},
            "dependabot_security_updates": {"status": "disabled"},
        }
    }
    step = next(s for s in _plan(boot, FakeApi(live)) if s.path == f"repos/{REPO}")
    assert step.method == "PATCH"
    assert step.body == {
        "security_and_analysis": {
            "secret_scanning_push_protection": {"status": "enabled"},
            "dependabot_security_updates": {"status": "enabled"},
        }
    }


def test_vulnerability_alerts_and_private_reporting_are_enabled(
    boot: ModuleType,
) -> None:
    live = _settled(boot)
    del live[f"repos/{REPO}/vulnerability-alerts"]
    live[f"repos/{REPO}/private-vulnerability-reporting"] = {"enabled": False}
    paths = {(s.method, s.path) for s in _plan(boot, FakeApi(live))}
    assert ("PUT", f"repos/{REPO}/vulnerability-alerts") in paths
    assert ("PUT", f"repos/{REPO}/private-vulnerability-reporting") in paths


def test_the_environment_is_created_with_the_given_reviewers(boot: ModuleType) -> None:
    reviewers = [{"type": "User", "id": 42}]
    steps = _plan(boot, FakeApi(_settled(boot)), reviewers)
    step = next(s for s in steps if s.kind == "create")
    assert (step.method, step.path) == (
        "PUT",
        f"repos/{REPO}/environments/claude-automation",
    )
    assert step.body == {"reviewers": reviewers, "prevent_self_review": False}


def test_an_environment_with_the_same_reviewers_is_left_alone(boot: ModuleType) -> None:
    live = _settled(boot)
    live[f"repos/{REPO}/environments/claude-automation"] = {
        "protection_rules": [
            {
                "type": "required_reviewers",
                "reviewers": [{"type": "User", "reviewer": {"id": 42}}],
            }
        ]
    }
    steps = _plan(boot, FakeApi(live), [{"type": "User", "id": 42}])
    assert steps == []


def test_an_environment_with_other_reviewers_is_updated(boot: ModuleType) -> None:
    live = _settled(boot)
    live[f"repos/{REPO}/environments/claude-automation"] = {"protection_rules": []}
    steps = _plan(boot, FakeApi(live), [{"type": "Team", "id": 9}])
    assert [s.kind for s in steps] == ["update"]


def test_an_unprotected_environment_without_reviewers_is_a_note(
    boot: ModuleType,
) -> None:
    live = _settled(boot)
    live[f"repos/{REPO}/environments/claude-automation"] = {"protection_rules": []}
    assert [s.kind for s in _plan(boot, FakeApi(live))] == ["note"]


# --- reviewers and preconditions ------------------------------------------------------------------------


def test_reviewers_resolve_users_and_teams(boot: ModuleType) -> None:
    api = FakeApi({"users/ana": {"id": 1}, "orgs/acme/teams/core": {"id": 2}})
    assert boot.resolve_reviewers(api, ["ana", "acme/core"]) == [
        {"type": "User", "id": 1},
        {"type": "Team", "id": 2},
    ]


def test_an_unknown_reviewer_is_an_error(boot: ModuleType) -> None:
    with pytest.raises(ValueError, match="ghost"):
        boot.resolve_reviewers(FakeApi(), ["ghost"])


def test_placeholder_code_owners_block_the_code_owner_rule(
    boot: ModuleType, tmp_path: Path
) -> None:
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "CODEOWNERS").write_text(PLACEHOLDER_TEAMS)
    assert boot.blockers(tmp_path, code_owners=True)
    assert boot.blockers(tmp_path, code_owners=False) == []
    (tmp_path / ".github" / "CODEOWNERS").write_text("* @acme/maintainers\n")
    assert boot.blockers(tmp_path, code_owners=True) == []


def test_a_missing_codeowners_file_blocks_the_code_owner_rule(
    boot: ModuleType, tmp_path: Path
) -> None:
    assert boot.blockers(tmp_path, code_owners=True)


# --- the gh wrapper ---------------------------------------------------------------------------------------


class FakeRun:
    def __init__(self, code: int = 0, out: str = "", err: str = "") -> None:
        self.code, self.out, self.err = code, out, err
        self.calls: list[tuple[list[str], dict[str, Any]]] = []

    def __call__(self, argv: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append((argv, kw))
        return subprocess.CompletedProcess(argv, self.code, self.out, self.err)


def test_gh_get_parses_json_and_treats_empty_output_as_enabled(
    boot: ModuleType,
) -> None:
    assert boot.GhApi(FakeRun(out='{"a": 1}')).get("x") == {"a": 1}
    assert boot.GhApi(FakeRun(out="")).get("x") == {}


def test_gh_get_returns_none_for_a_404_and_raises_otherwise(boot: ModuleType) -> None:
    assert boot.GhApi(FakeRun(1, err="gh: Not Found (HTTP 404)")).get("x") is None
    with pytest.raises(RuntimeError, match="HTTP 500"):
        boot.GhApi(FakeRun(1, err="gh: boom (HTTP 500)")).get("x")


def test_gh_send_pipes_the_body_as_json(boot: ModuleType) -> None:
    run = FakeRun()
    boot.GhApi(run).send("PUT", "repos/a/b/x", {"k": 1})
    argv, kw = run.calls[0]
    assert argv[:4] == ["gh", "api", "-X", "PUT"]
    assert "--input" in argv and argv[-1] == "repos/a/b/x"
    assert json.loads(kw["input"]) == {"k": 1}


def test_gh_send_without_a_body_sends_none(boot: ModuleType) -> None:
    run = FakeRun()
    boot.GhApi(run).send("PUT", "repos/a/b/x")
    assert "--input" not in run.calls[0][0]


def test_gh_send_failure_is_an_error(boot: ModuleType) -> None:
    with pytest.raises(RuntimeError, match="forbidden"):
        boot.GhApi(FakeRun(1, err="forbidden")).send("PUT", "p", {})


# --- the command ------------------------------------------------------------------------------------------


def _root(tmp_path: Path, owners: str = "* @acme/maintainers\n") -> Path:
    (tmp_path / ".github" / "rulesets").mkdir(parents=True)
    (tmp_path / ".github" / "CODEOWNERS").write_text(owners)
    (tmp_path / ".github" / "rulesets" / "main.json").write_text(RULESET.read_text())
    return tmp_path


def _bare() -> dict[str, Any]:
    return {
        f"repos/{REPO}": {"security_and_analysis": {}},
        f"repos/{REPO}/rulesets": [],
    }


def _run(
    boot: ModuleType,
    tmp_path: Path,
    api: FakeApi,
    *args: str,
    answer: str = "no",
    owners: str = "* @acme/x\n",
):
    answers = iter([answer])
    return boot.main(
        [
            "bootstrap_repo.py",
            "--repo",
            REPO,
            "--root",
            str(_root(tmp_path, owners)),
            *args,
        ],
        api=api,
        ask=lambda _prompt: next(answers),
    )


def test_a_dry_run_changes_nothing_and_says_so(
    boot: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    api = FakeApi(_bare())
    assert _run(boot, tmp_path, api) == 0
    out = capsys.readouterr().out
    assert api.sent == []
    assert "dry run" in out.lower()
    assert "create" in out and "--apply" in out


def test_a_dry_run_lists_what_blocks_an_apply(
    boot: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run(boot, tmp_path, FakeApi(_bare()), owners=PLACEHOLDER_TEAMS) == 0
    assert "would refuse" in capsys.readouterr().out.lower()


def test_apply_refuses_while_code_owners_are_placeholders(
    boot: ModuleType, tmp_path: Path
) -> None:
    api = FakeApi(_bare())
    assert _run(boot, tmp_path, api, "--apply", "--yes", owners=PLACEHOLDER_TEAMS) == 2
    assert api.sent == []


def test_apply_asks_first_and_stops_on_no(boot: ModuleType, tmp_path: Path) -> None:
    api = FakeApi(_bare())
    assert _run(boot, tmp_path, api, "--apply", answer="no") == 1
    assert api.sent == []


def test_apply_with_yes_in_the_prompt_writes_every_step(
    boot: ModuleType, tmp_path: Path
) -> None:
    api = FakeApi(_bare())
    assert _run(boot, tmp_path, api, "--apply", answer="yes") == 0
    methods = {(m, p) for m, p, _ in api.sent}
    assert ("POST", f"repos/{REPO}/rulesets") in methods
    assert ("PATCH", f"repos/{REPO}") in methods


def test_the_yes_flag_skips_the_prompt(boot: ModuleType, tmp_path: Path) -> None:
    api = FakeApi(_bare())
    assert _run(boot, tmp_path, api, "--apply", "--yes", answer="no") == 0
    assert api.sent


def test_skip_code_owners_lets_a_placeholder_repo_apply(
    boot: ModuleType, tmp_path: Path
) -> None:
    api = FakeApi(_bare())
    code = _run(
        boot,
        tmp_path,
        api,
        "--apply",
        "--yes",
        "--skip-code-owners",
        owners=PLACEHOLDER_TEAMS,
    )
    assert code == 0
    body = next(b for m, p, b in api.sent if p == f"repos/{REPO}/rulesets")
    pr = {r["type"]: r.get("parameters") for r in body["rules"]}["pull_request"]
    assert pr["require_code_owner_review"] is False


def test_a_settled_repo_has_nothing_to_apply(
    boot: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    api = FakeApi(_settled(boot))
    assert _run(boot, tmp_path, api, "--apply", "--yes") == 0
    assert api.sent == []
    assert "nothing to change" in capsys.readouterr().out.lower()


def test_an_unknown_reviewer_exits_with_a_message(
    boot: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run(boot, tmp_path, FakeApi(_bare()), "--reviewer", "ghost") == 2
    assert "ghost" in capsys.readouterr().err


def test_the_repo_defaults_to_the_current_gh_repo(boot: ModuleType) -> None:
    run = FakeRun(out="acme/app\n")
    assert boot.detect_repo(run) == "acme/app"
    assert run.calls[0][0][:3] == ["gh", "repo", "view"]
    with pytest.raises(RuntimeError, match="--repo"):
        boot.detect_repo(FakeRun(1, err="no repo"))


def test_the_script_and_its_tests_hold_no_placeholder_literal_for_init_to_rewrite() -> (
    None
):
    literal = "@" + "org/"
    assert literal not in SCRIPT.read_text(encoding="utf-8")
    assert literal not in Path(__file__).read_text(encoding="utf-8").replace(
        '"@" + "org/', ""
    )
