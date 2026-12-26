"""The skill trigger evaluations: eval files, stream parsing and scoring (WP-B2).

The model calls themselves are not run here; ``just skill-evals`` does that.
"""

import importlib.util
import json
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).parents[3]
SCRIPT = ROOT / "scripts" / "skill_evals.py"
SKILLS = ROOT / ".claude" / "skills"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("skill_evals", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up here
    spec.loader.exec_module(module)
    return module


@pytest.fixture(name="ev", scope="module")
def ev_fixture() -> ModuleType:
    return _load()


def _line(kind: str, **fields: object) -> str:
    return json.dumps({"type": kind, **fields})


def _tool(name: str, **tool_input: object) -> str:
    block = {"type": "tool_use", "id": f"id-{name}", "name": name, "input": tool_input}
    return _line("assistant", message={"content": [block]})


def _skill(name: str, ok: bool = True) -> list[str]:
    """A Skill tool call and the result the harness sent back (an error when the call is refused)."""
    call = _tool("Skill", skill=name)
    result = {"type": "tool_result", "tool_use_id": "id-Skill", "is_error": not ok}
    return [call, _line("user", message={"content": [result]})]


# ------------------------------------------------------------------ the shipped eval files


def test_every_skill_has_a_valid_eval_file(ev: ModuleType) -> None:
    names = {path.name for path in SKILLS.iterdir() if path.is_dir()}
    cases = ev.load_cases(SKILLS)
    assert {case.skill for case in cases} == names


def test_eval_files_follow_the_guide() -> None:
    """At least three prompts that fire and, for model-invocable skills, three near-misses."""
    for path in SKILLS.glob("*/evals/trigger.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["skill"] == path.parents[1].name
        assert len(data["should_trigger"]) >= 3
        if not data["manual_only"]:
            assert len(data["should_not_trigger"]) >= 3


def test_manual_only_flag_matches_the_skill_front_matter() -> None:
    for path in SKILLS.glob("*/evals/trigger.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        front = (path.parents[1] / "SKILL.md").read_text(encoding="utf-8")
        assert data["manual_only"] == ("disable-model-invocation: true" in front)


# ------------------------------------------------------------------------------ loading


def _write(tmp_path: Path, name: str, data: object) -> Path:
    folder = tmp_path / name / "evals"
    folder.mkdir(parents=True)
    (folder / "trigger.json").write_text(json.dumps(data), encoding="utf-8")
    return tmp_path


def _eval(
    skill: str, manual: bool, fire: list[str], quiet: list[str]
) -> dict[str, object]:
    return {
        "skill": skill,
        "manual_only": manual,
        "should_trigger": fire,
        "should_not_trigger": quiet,
    }


def test_load_cases_expects_a_trigger_for_a_model_invocable_skill(
    ev: ModuleType, tmp_path: Path
) -> None:
    root = _write(tmp_path, "alpha", _eval("alpha", False, ["a"], ["b"]))
    cases = ev.load_cases(root)
    assert [(c.prompt, c.expect_trigger) for c in cases] == [("a", True), ("b", False)]


def test_load_cases_expects_silence_for_a_manual_only_skill(
    ev: ModuleType, tmp_path: Path
) -> None:
    root = _write(tmp_path, "beta", _eval("beta", True, ["a"], []))
    assert [c.expect_trigger for c in ev.load_cases(root)] == [False]


def test_load_cases_filters_by_skill(ev: ModuleType, tmp_path: Path) -> None:
    _write(tmp_path, "one", _eval("one", False, ["x"], []))
    _write(tmp_path, "two", _eval("two", False, ["y"], []))
    assert {c.skill for c in ev.load_cases(tmp_path, only=["two"])} == {"two"}


@pytest.mark.parametrize(
    "data",
    [
        {"manual_only": False, "should_trigger": ["a"], "should_not_trigger": []},
        _eval("bad", False, [], []),
        {
            "skill": "bad",
            "manual_only": False,
            "should_trigger": "a",
            "should_not_trigger": [],
        },
        _eval("other", False, ["a"], []),
    ],
)
def test_load_cases_rejects_a_malformed_eval_file(
    ev: ModuleType, tmp_path: Path, data: dict[str, object]
) -> None:
    root = _write(tmp_path, "bad", data)
    with pytest.raises(ValueError, match="bad"):
        ev.load_cases(root)


# ----------------------------------------------------------------------- reading the stream


def test_first_skill_call_is_found(ev: ModuleType) -> None:
    lines = [_line("system"), *_skill("security-triage"), _tool("Read")]
    assert ev.skill_from_stream(lines) == "security-triage"


def test_a_skill_called_after_other_tools_still_counts(ev: ModuleType) -> None:
    lines = [_tool("Read"), _tool("Grep"), *_skill("new-react-page")]
    assert ev.skill_from_stream(lines) == "new-react-page"


def test_no_skill_when_the_run_ends_without_one(ev: ModuleType) -> None:
    assert ev.skill_from_stream([_tool("Read"), _line("result")]) is None


def test_a_skill_after_the_tool_budget_does_not_count(ev: ModuleType) -> None:
    lines = [_tool("Read")] * ev.MAX_TOOL_CALLS + _skill("late")
    assert ev.skill_from_stream(lines) is None


def test_a_refused_skill_call_is_not_an_invocation(ev: ModuleType) -> None:
    """A manual-only skill is refused by the harness; the attempt must not count as a trigger."""
    lines = [*_skill("manual-only", ok=False), _tool("Read"), _line("result")]
    assert ev.skill_from_stream(lines) is None


def test_a_skill_called_after_a_refused_one_still_counts(ev: ModuleType) -> None:
    lines = [*_skill("manual-only", ok=False), *_skill("other")]
    assert ev.skill_from_stream(lines) == "other"


def test_a_skill_call_with_no_result_is_not_an_invocation(ev: ModuleType) -> None:
    assert ev.skill_from_stream([_tool("Skill", skill="cut-off")]) is None


def test_garbage_lines_are_ignored(ev: ModuleType) -> None:
    lines = ["", "not json", "[1]", *_skill("ok")]
    assert ev.skill_from_stream(lines) == "ok"


def test_text_only_blocks_are_not_tool_calls(ev: ModuleType) -> None:
    text = _line("assistant", message={"content": [{"type": "text", "text": "hi"}]})
    assert ev.skill_from_stream([text, *_skill("s")]) == "s"


def test_reading_stops_at_the_first_accepted_skill_call(ev: ModuleType) -> None:
    seen: list[str] = []

    def lines() -> Iterator[str]:
        for line in [*_skill("first"), *_skill("second")]:
            seen.append(line)
            yield line

    assert ev.skill_from_stream(lines()) == "first"
    assert len(seen) == 2


# ------------------------------------------------------------------------ the command


def test_a_run_can_read_but_cannot_change_anything(ev: ModuleType) -> None:
    """The model is asked to choose a skill, never to do the work: write and shell tools are denied."""
    command = ev.build_command("claude", "a prompt", "sonnet", 0.5)
    denied = command[command.index("--disallowedTools") + 1 :]
    for tool in (
        "Edit",
        "Write",
        "MultiEdit",
        "NotebookEdit",
        "Bash",
        "PowerShell",
        "Agent",
    ):
        assert tool in denied
    assert "bypassPermissions" not in command
    assert "--dangerously-skip-permissions" not in command


def test_a_run_is_not_in_plan_mode(ev: ModuleType) -> None:
    """Plan mode sends the model exploring and it never reaches a skill, which skews the result."""
    command = ev.build_command("claude", "a prompt", "sonnet", 0.5)
    assert "plan" not in command


def test_a_run_is_capped_and_leaves_no_session_behind(ev: ModuleType) -> None:
    command = ev.build_command("claude", "a prompt", "opus", 0.25)
    assert command[command.index("--max-budget-usd") + 1] == "0.25"
    assert command[command.index("--model") + 1] == "opus"
    assert "--no-session-persistence" in command
    assert command[1:3] == ["-p", "a prompt"]


def test_the_model_gets_room_to_explore_before_it_picks_a_skill(ev: ModuleType) -> None:
    assert ev.MAX_TOOL_CALLS >= 10


# ---------------------------------------------------------------------------- scoring


@pytest.mark.parametrize(
    ("expect", "invoked", "passed"),
    [
        (True, "alpha", True),
        (True, None, False),
        (True, "other", False),
        (False, None, True),
        (False, "other", True),
        (False, "alpha", False),
    ],
)
def test_a_case_passes_when_the_right_skill_does_or_does_not_fire(
    ev: ModuleType, expect: bool, invoked: str | None, passed: bool
) -> None:
    case = ev.Case("alpha", "prompt", expect)
    assert ev.passed(case, invoked) is passed


def test_summary_reports_accuracy_per_skill_and_overall(ev: ModuleType) -> None:
    ok, bad = ev.Case("a", "p1", True), ev.Case("a", "p2", False)
    results = [ev.Result(ok, "a", None), ev.Result(bad, "a", None)]
    rows, overall = ev.summarise(results)
    assert rows == {"a": (1, 2)}
    assert overall == 0.5


def test_summary_of_nothing_is_not_a_pass(ev: ModuleType) -> None:
    assert ev.summarise([])[1] == 0.0


def test_an_errored_run_counts_as_a_failure(ev: ModuleType) -> None:
    case = ev.Case("a", "p", False)
    assert ev.Result(case, None, "timed out").ok is False


def test_report_lists_every_miss(ev: ModuleType) -> None:
    miss = ev.Result(ev.Case("a", "the missed prompt", True), None, None)
    text = ev.report([miss], "sonnet")
    assert "the missed prompt" in text
    assert "0/1" in text


# ------------------------------------------------------------------------ failed runs


def test_a_result_event_that_reports_an_error_is_a_failed_run(ev: ModuleType) -> None:
    assert ev.is_failed_run(
        _line("result", is_error=True, subtype="error_max_budget_usd")
    )


@pytest.mark.parametrize(
    "line",
    [_line("result", is_error=False), _line("assistant"), "not json", "[]", ""],
)
def test_anything_else_is_not_a_failed_run(ev: ModuleType, line: str) -> None:
    assert not ev.is_failed_run(line)


# ------------------------------------------------------------------- one run, start to end


def _fake_cli(ev: ModuleType, monkeypatch: pytest.MonkeyPatch, code: str) -> None:
    """Stand a small Python program in for ``claude``."""
    monkeypatch.setattr(ev, "build_command", lambda *_: [sys.executable, "-c", code])


def _printing(lines: list[str]) -> str:
    return f"print({chr(10).join(lines)!r})"


def test_a_cli_that_dies_without_a_result_is_an_error_not_silence(
    ev: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_cli(ev, monkeypatch, "import sys; sys.exit('not logged in')")
    result = ev.run_case(ev.Case("a", "p", False), "claude", "sonnet", 0.5, 30)
    assert not result.ok
    assert result.error == "the run ended without a result (exit code 1)"


def test_a_cli_that_hangs_is_a_timeout_not_silence(
    ev: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_cli(ev, monkeypatch, "import time; time.sleep(60)")
    result = ev.run_case(ev.Case("a", "p", False), "claude", "sonnet", 0.5, 2)
    assert not result.ok
    assert result.error == "no answer within 2s"


@pytest.mark.parametrize(
    "lines",
    [[_line("result", is_error=False)], [_tool("Read")] * 10],
    ids=["run finished", "tool budget used up"],
)
def test_a_healthy_run_without_a_skill_counts_as_silence(
    ev: ModuleType, monkeypatch: pytest.MonkeyPatch, lines: list[str]
) -> None:
    _fake_cli(ev, monkeypatch, _printing(lines))
    result = ev.run_case(ev.Case("a", "p", False), "claude", "sonnet", 0.5, 30)
    assert (result.ok, result.invoked, result.error) == (True, None, None)


def test_a_healthy_run_reports_the_skill(
    ev: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_cli(ev, monkeypatch, _printing(_skill("a")))
    result = ev.run_case(ev.Case("a", "p", True), "claude", "sonnet", 0.5, 30)
    assert (result.ok, result.invoked) == (True, "a")


# ------------------------------------------------------------------- what the score counts

Outcome = tuple[bool, str | None, bool, str | None]  # expect, invoked, manual, error


def _results(ev: ModuleType, *outcomes: Outcome) -> list[object]:
    return [
        ev.Result(ev.Case("a", "p", expect, manual), invoked, error)
        for expect, invoked, manual, error in outcomes
    ]


def test_manual_only_cases_are_left_out_of_the_score(ev: ModuleType) -> None:
    results = _results(ev, (True, None, False, None), (False, None, True, None))
    assert ev.score(results) == 0.0


def test_load_cases_marks_manual_only_cases(ev: ModuleType, tmp_path: Path) -> None:
    root = _write(tmp_path, "beta", _eval("beta", True, ["a"], []))
    assert [c.manual_only for c in ev.load_cases(root)] == [True]


def test_report_shows_each_slice_separately(ev: ModuleType) -> None:
    results = _results(
        ev,
        (True, "a", False, None),
        (True, None, False, None),
        (False, None, False, None),
        (False, None, True, None),
    )
    text = ev.report(results, "sonnet")
    assert "**Model-invocable skills: 66.7% correct**" in text
    assert "| Should fire | 1 | 2 |" in text
    assert "| Should stay silent | 1 | 1 |" in text
    assert "| Manual-only, never on its own | 1 | 1 |" in text


@pytest.mark.parametrize(
    ("outcomes", "met"),
    [
        ([(True, "a", False, None)], True),
        ([(True, None, False, None)], False),
        ([(False, None, True, None)], True),
        ([(True, "a", False, None), (False, "a", True, None)], False),
        ([(True, "a", False, None), (False, None, True, "crashed")], False),
    ],
    ids=["good", "below target", "manual only", "manual skill fired", "errored run"],
)
def test_the_run_fails_on_a_low_score_a_fired_manual_skill_or_an_error(
    ev: ModuleType, outcomes: list[Outcome], met: bool
) -> None:
    assert ev.meets_target(_results(ev, *outcomes)) is met


def test_a_failed_run_says_why(ev: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    line = _line("result", is_error=True, result="You have reached your usage limit")
    _fake_cli(ev, monkeypatch, _printing([line]))
    result = ev.run_case(ev.Case("a", "p", False), "claude", "sonnet", 0.5, 30)
    assert result.error == "the run failed: You have reached your usage limit"


def test_report_gives_no_score_when_runs_failed(ev: ModuleType) -> None:
    results = _results(ev, (True, "a", False, None), (True, None, False, "limit"))
    text = ev.report(results, "sonnet")
    assert "**Model-invocable skills: not measured, 1 run failed**" in text
