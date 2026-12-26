"""Run the skill trigger evaluations against headless Claude Code (WP-B2).

Each skill keeps its prompts in ``.claude/skills/<name>/evals/trigger.json``:

* ``should_trigger``: prompts a user would send when they want this skill;
* ``should_not_trigger``: near-misses that belong to another skill or to none.

A model-invocable skill must be the first skill the model calls for a ``should_trigger`` prompt and
must not be called for a near-miss. A *manual-only* skill (``disable-model-invocation``) must never be
called by the model, whatever the prompt says, so all of its prompts expect silence.

The target applies to the model-invocable skills only. The harness refuses a model's call to a
manual-only skill, so those cases cannot show how good a description is; one that does fire, like a
run that errors, fails the evaluation outright.

Every run is a real ``claude -p`` call, stopped at the first skill call or after ``MAX_TOOL_CALLS`` tool
calls, so it stays cheap. ``--dry-run`` lists the cases without calling the model.

Usage: ``just skill-evals [--skill NAME ...] [--jobs N] [--report PATH] [--dry-run]``.
Standard library only.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess  # nosec B404
import sys
import threading
from collections import defaultdict
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / ".claude" / "skills"
# The model reads a few files before it picks a skill; a skill called after this many tools is too late.
MAX_TOOL_CALLS = 10
DENIED_TOOLS = (
    "Edit",
    "Write",
    "MultiEdit",
    "NotebookEdit",
    "Bash",
    "PowerShell",
    "Agent",
)
TARGET = 0.9  # the authoring guide asks for at least 90% correct


@dataclass(frozen=True)
class Case:
    """One prompt and what the model should do with it."""

    skill: str
    prompt: str
    expect_trigger: bool
    manual_only: bool = False


@dataclass(frozen=True)
class Result:
    """The outcome of one run."""

    case: Case
    invoked: str | None
    error: str | None

    @property
    def ok(self) -> bool:
        """Whether the model did what the case expects; an errored run never passes."""
        return self.error is None and passed(self.case, self.invoked)


def passed(case: Case, invoked: str | None) -> bool:
    """Say whether the first skill the model called (or none) is what the case expects."""
    return (invoked == case.skill) if case.expect_trigger else (invoked != case.skill)


def load_cases(skills_dir: Path, only: Iterable[str] | None = None) -> list[Case]:
    """Read every ``evals/trigger.json`` under ``skills_dir``.

    Raises
    ------
    ValueError
        When a file is missing a field, names another skill, or has no prompts.
    """
    wanted = set(only or [])
    cases: list[Case] = []
    for path in sorted(skills_dir.glob("*/evals/trigger.json")):
        name = path.parents[1].name
        if wanted and name not in wanted:
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        problem = _problem(name, data)
        if problem:
            raise ValueError(f"{name}: {problem}")
        manual = bool(data["manual_only"])
        cases += [Case(name, p, not manual, manual) for p in data["should_trigger"]]
        cases += [Case(name, p, False, manual) for p in data["should_not_trigger"]]
    return cases


def _problem(name: str, data: object) -> str | None:
    if not isinstance(data, dict):
        return "the file must hold a JSON object"
    if data.get("skill") != name:
        return f'"skill" must be "{name}"'
    for key in ("should_trigger", "should_not_trigger"):
        prompts = data.get(key)
        if not isinstance(prompts, list) or not all(
            isinstance(p, str) for p in prompts
        ):
            return f'"{key}" must be a list of strings'
    if not data["should_trigger"]:
        return '"should_trigger" needs at least one prompt'
    if not isinstance(data.get("manual_only"), bool):
        return '"manual_only" must be true or false'
    return None


def skill_from_stream(lines: Iterable[str]) -> str | None:
    """Return the first skill the model called in a ``stream-json`` run, or ``None``.

    Reading stops at the first skill call, at the end of the run, or once the model has used
    ``MAX_TOOL_CALLS`` tools without calling one.
    """
    tool_calls = 0
    pending: dict[str, str] = (
        {}
    )  # Skill call id -> skill name, until its result arrives
    for line in lines:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        kind = event.get("type")
        if kind == "result":
            return None
        for block in _content(event):
            if kind == "user" and block.get("type") == "tool_result":
                name = pending.pop(str(block.get("tool_use_id")), None)
                if name is not None and not block.get("is_error"):
                    return name  # a refused call (a manual-only skill) is not an invocation
            elif kind == "assistant" and block.get("type") == "tool_use":
                if block.get("name") == "Skill":
                    pending[str(block.get("id"))] = str(
                        (block.get("input") or {}).get("skill") or ""
                    )
                    continue
                tool_calls += 1
                if tool_calls >= MAX_TOOL_CALLS:
                    return None
    return None


def is_failed_run(line: str) -> bool:
    """Say whether a stream line is the final result of a run that failed (budget, rate limit, crash)."""
    try:
        event = json.loads(line)
    except json.JSONDecodeError:
        return False
    return (
        isinstance(event, dict)
        and event.get("type") == "result"
        and bool(event.get("is_error"))
    )


def _reason(line: str) -> str:
    """Return what a failed run's result line says went wrong, on one line."""
    event = json.loads(line)
    text = str(event.get("result") or event.get("subtype") or "no reason given")
    return " ".join(text.split())[:160]


def _content(event: dict[str, object]) -> list[dict[str, object]]:
    """Return the content blocks of a stream event, ignoring anything that is not a block."""
    message = event.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return (
        [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
    )


def summarise(results: list[Result]) -> tuple[dict[str, tuple[int, int]], float]:
    """Return ``{skill: (correct, total)}`` and the overall share that was correct."""
    rows: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for result in results:
        rows[result.case.skill][0] += int(result.ok)
        rows[result.case.skill][1] += 1
    total = len(results)
    overall = sum(r.ok for r in results) / total if total else 0.0
    return {k: (v[0], v[1]) for k, v in sorted(rows.items())}, overall


def _tally(results: list[Result]) -> tuple[int, int]:
    return sum(r.ok for r in results), len(results)


def score(results: list[Result]) -> float | None:
    """Return the share of model-invocable cases that were correct, or ``None`` without any."""
    ok, total = _tally([r for r in results if not r.case.manual_only])
    return ok / total if total else None


def meets_target(results: list[Result]) -> bool:
    """Say whether the run passes: no errors, no manual-only skill fired, and the score is met."""
    if not results or any(
        r.error or (r.case.manual_only and not r.ok) for r in results
    ):
        return False
    share = score(results)
    return share is None or share >= TARGET


def report(results: list[Result], model: str) -> str:
    """Render the results as the Markdown page kept under ``docs/03-ai-first/``."""
    rows, _ = summarise(results)
    share = score(results)
    scored = [r for r in results if not r.case.manual_only]
    slices = (
        ("Should fire", [r for r in scored if r.case.expect_trigger]),
        ("Should stay silent", [r for r in scored if not r.case.expect_trigger]),
        ("Manual-only, never on its own", [r for r in results if r.case.manual_only]),
    )
    failures = sum(1 for r in scored if r.error)
    if failures:
        headline = f"not measured, {failures} run{'s' if failures > 1 else ''} failed"
    elif share is None:
        headline = "not measured"
    else:
        headline = f"{share:.1%} correct"
    out = [
        "---",
        "status: draft",
        "owner: tech-lead",
        f"last-reviewed: {date.today().isoformat()}",
        "---",
        "",
        "# Skill trigger evaluation results",
        "",
        f"Run on {date.today().isoformat()} with `{model}` through `just skill-evals`. Prompts live in "
        "`.claude/skills/<name>/evals/trigger.json`; how to read them is in "
        "[skill-authoring-guide.md](skill-authoring-guide.md). A model-invocable skill must fire for its "
        "prompts and stay silent for near-misses; a manual-only skill must never fire on its own.",
        "",
        f"**Model-invocable skills: {headline}** (target {TARGET:.0%}). Manual-only cases are not "
        "scored: the harness refuses the call, so they cannot show how good a description is.",
        "",
        "| Cases | Correct | Total |",
        "|-------|---------|-------|",
    ]
    out += [
        f"| {name} | {ok} | {n} |"
        for name, (ok, n) in ((s, _tally(r)) for s, r in slices)
    ]
    out += [
        "",
        "| Skill | Correct | Total |",
        "|-------|---------|-------|",
    ]
    out += [f"| `{skill}` | {ok}/{n} | {n} |" for skill, (ok, n) in rows.items()]
    misses = [r for r in results if not r.ok]
    out += ["", "## Misses", ""]
    if not misses:
        out.append("None.")
    for miss in misses:
        want = "fire" if miss.case.expect_trigger else "stay silent"
        got = (
            f"error: {miss.error}"
            if miss.error
            else f"called `{miss.invoked or 'no skill'}`"
        )
        out.append(f'- `{miss.case.skill}` should {want}: "{miss.case.prompt}" ({got})')
    return "\n".join(out) + "\n"


def _stop(proc: subprocess.Popen[str]) -> None:
    """Stop a run we started, including the child processes it spawned."""
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(  # nosec B603 B607
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            capture_output=True,
            check=False,
        )
    else:
        proc.kill()


def build_command(claude: str, prompt: str, model: str, budget: float) -> list[str]:
    """Return the headless command for one run.

    The model only has to choose a skill, never to do the work, so write and shell tools (and
    subagents) are denied. Plan mode is not used: it sends the model exploring, and it never
    reaches a skill, which would make every skill look broken.
    """
    return [
        claude,
        "-p",
        prompt,
        "--output-format",
        "stream-json",
        "--verbose",
        "--max-budget-usd",
        str(budget),
        "--no-session-persistence",
        "--model",
        model,
        "--disallowedTools",
        *DENIED_TOOLS,
    ]


def run_case(
    case: Case, claude: str, model: str, budget: float, timeout: int
) -> Result:
    """Send one prompt to headless Claude Code and report which skill it called first."""
    command = build_command(claude, case.prompt, model, budget)
    proc = subprocess.Popen(  # nosec B603
        command,
        cwd=ROOT,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    expired = threading.Event()

    def expire() -> None:
        expired.set()  # before the kill: the output closes while this thread is still busy
        _stop(proc)

    timer = threading.Timer(timeout, expire)
    timer.start()
    try:
        assert proc.stdout is not None
        failed: list[str] = []
        ran_dry: list[bool] = []

        def watched(stream: Iterable[str]) -> Iterable[str]:
            for line in stream:
                if is_failed_run(line):
                    failed.append(_reason(line))
                yield line
            ran_dry.append(True)  # the output ended: no result, skill or tool cap

        invoked = skill_from_stream(watched(proc.stdout))
    finally:
        timer.cancel()
        _stop(proc)
        proc.wait()
    if expired.is_set() and invoked is None:
        return Result(case, None, f"no answer within {timeout}s")
    if failed and invoked is None:
        return Result(case, None, f"the run failed: {failed[0]}")
    if ran_dry and invoked is None:
        return Result(
            case, None, f"the run ended without a result (exit code {proc.returncode})"
        )
    return Result(case, invoked or None, None)


def main(argv: list[str] | None = None) -> int:
    """Run the evaluations; return ``1`` when they do not meet the target."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--skill", action="append", help="only this skill (repeatable)")
    parser.add_argument(
        "--jobs", type=int, default=2, help="runs in parallel (default 2)"
    )
    parser.add_argument(
        "--model", default="sonnet", help="model alias (default sonnet)"
    )
    parser.add_argument(
        "--budget", type=float, default=0.5, help="USD cap per run (default 0.5)"
    )
    parser.add_argument(
        "--timeout", type=int, default=180, help="seconds per run (default 180)"
    )
    parser.add_argument(
        "--report", type=Path, help="also write the Markdown report here"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="list the cases, call no model"
    )
    args = parser.parse_args(argv)

    try:
        cases = load_cases(SKILLS, args.skill)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if not cases:
        print("error: no eval cases found", file=sys.stderr)
        return 1
    if args.dry_run:
        for case in cases:
            print(
                f"{case.skill:22} {'fires' if case.expect_trigger else 'silent'}  {case.prompt}"
            )
        print(f"{len(cases)} cases; nothing was run.")
        return 0

    claude = shutil.which("claude")
    if not claude:
        print("error: the `claude` command is not on PATH", file=sys.stderr)
        return 1
    done = 0
    lock = threading.Lock()

    def work(case: Case) -> Result:
        nonlocal done
        result = run_case(case, claude, args.model, args.budget, args.timeout)
        with lock:
            done += 1
            verdict = "ok  " if result.ok else "MISS"
            print(
                f"[{done}/{len(cases)}] {verdict} {case.skill}: {case.prompt[:60]}",
                file=sys.stderr,
            )
        return result

    with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        results = list(pool.map(work, cases))
    text = report(results, args.model)
    print(text)
    if args.report:
        args.report.write_text(text, encoding="utf-8")
    return 0 if meets_target(results) else 1


if __name__ == "__main__":
    sys.exit(main())
