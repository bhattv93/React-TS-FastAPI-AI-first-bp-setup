"""The dependency-health script shared by `just deps-check` and CI."""

import importlib.util
import json
from datetime import date
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).parents[3]
SCRIPT = ROOT / "scripts" / "check_deps.py"
EXCEPTIONS_CHECK = "exceptions: approved, complete and not expired"
TODAY = date(2027, 1, 10)
EXCEPTION = {
    "id": "PYSEC-2099-1",
    "ecosystem": "backend",
    "package": "demo",
    "ticket": "AIFS-0100",
    "reason": "no patched release yet",
    "mitigation": "the vulnerable function is not reachable from any route",
    "approved-by": "tech-lead",
    "approved": "2027-01-01",
    "expires": "2027-03-01",
}


@pytest.fixture(name="deps")
def deps_fixture() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_deps", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_backend_checks_cover_lock_compatibility_and_audit(deps: ModuleType) -> None:
    names = [check.name for check in deps.build_checks("backend")]
    assert names == [
        "backend: lockfile matches pyproject.toml",
        "backend: installed packages are compatible",
        "backend: pip-audit (known vulnerabilities)",
        EXCEPTIONS_CHECK,
    ]


def test_frontend_checks_cover_audit_and_fresh_peer_resolution(
    deps: ModuleType,
) -> None:
    names = [check.name for check in deps.build_checks("frontend")]
    assert names == [
        "frontend: pnpm audit (high and critical)",
        "frontend: peer dependencies resolve from scratch",
        EXCEPTIONS_CHECK,
    ]
    assert len(deps.build_checks("all")) == 6


def test_every_failing_check_is_reported_and_none_are_skipped(deps: ModuleType) -> None:
    seen: list[list[str]] = []

    def runner(command: list[str], cwd: Path) -> int:
        seen.append(command)
        return 1 if command[:2] == ["uv", "lock"] else 0

    failed = deps.run_checks(deps.build_checks("backend"), runner)
    assert failed == ["backend: lockfile matches pyproject.toml"]
    assert len(seen) == 3  # the exceptions check runs no command


def test_fresh_peer_resolution_uses_a_temp_copy_with_strict_peers(
    deps: ModuleType,
) -> None:
    captured: dict[str, object] = {}

    def runner(command: list[str], cwd: Path) -> int:
        captured["command"] = command
        captured["files"] = sorted(p.name for p in cwd.iterdir())
        captured["cwd"] = cwd
        return 0

    check = deps.build_checks("frontend")[1]
    assert check.run(runner) == 0
    assert captured["command"] == [
        "pnpm",
        "install",
        "--lockfile-only",
        "--strict-peer-dependencies",
    ]
    assert "package.json" in captured["files"]  # type: ignore[operator]
    assert "pnpm-lock.yaml" not in captured["files"]  # type: ignore[operator]
    assert not Path(str(captured["cwd"])).exists()


def test_run_command_reports_missing_programs(
    deps: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert deps.run_command(["definitely-not-a-real-program"], tmp_path) == 127
    assert "command not found" in capsys.readouterr().err


def test_main_rejects_unknown_targets_and_aggregates_results(
    deps: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert deps.main(["check_deps", "nope"]) == 2
    monkeypatch.setattr(deps, "run_checks", lambda _checks: [])
    assert deps.main(["check_deps", "backend"]) == 0
    monkeypatch.setattr(deps, "run_checks", lambda _checks: ["something"])
    assert deps.main(["check_deps", "frontend"]) == 1


# --- security exceptions (docs/07-engineering-process/vulnerability-management.md) ----------------------


def _exceptions(tmp_path: Path, *items: dict[str, str]) -> Path:
    path = tmp_path / "security-exceptions.json"
    path.write_text(json.dumps({"exceptions": list(items)}), encoding="utf-8")
    return path


def test_no_exceptions_file_means_no_exceptions(
    deps: ModuleType, tmp_path: Path
) -> None:
    assert deps.load_exceptions(tmp_path / "missing.json", TODAY) == ([], [])


def test_a_complete_current_exception_is_active(
    deps: ModuleType, tmp_path: Path
) -> None:
    active, problems = deps.load_exceptions(_exceptions(tmp_path, EXCEPTION), TODAY)
    assert (active, problems) == (["PYSEC-2099-1"], [])


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"expires": "2027-01-09"}, "expired"),
        ({"expires": "2027-04-02"}, "90 days"),
        ({"expires": "2026-12-01"}, "before"),
        ({"approved-by": ""}, "approved-by"),
        ({"ticket": ""}, "ticket"),
        ({"ecosystem": "frontend"}, "backend"),
        ({"expires": "soon"}, "date"),
        ({"approved-by": None}, "approved-by"),
        ({"approved": "2027-02-01", "expires": "2027-03-01"}, "future"),
    ],
)
def test_a_flawed_exception_is_reported_and_never_suppresses(
    deps: ModuleType, tmp_path: Path, change: dict[str, Any], expected: str
) -> None:
    active, problems = deps.load_exceptions(
        _exceptions(tmp_path, {**EXCEPTION, **change}), TODAY
    )
    assert active == []
    assert (
        len(problems) == 1 and "PYSEC-2099-1" in problems[0] and expected in problems[0]
    )


def test_a_missing_field_is_named(deps: ModuleType, tmp_path: Path) -> None:
    item = {k: v for k, v in EXCEPTION.items() if k != "mitigation"}
    _active, problems = deps.load_exceptions(_exceptions(tmp_path, item), TODAY)
    assert "mitigation" in problems[0]


def test_an_unreadable_exceptions_file_is_a_problem(
    deps: ModuleType, tmp_path: Path
) -> None:
    path = tmp_path / "security-exceptions.json"
    path.write_text("{not json", encoding="utf-8")
    assert deps.load_exceptions(path, TODAY)[1]


@pytest.mark.parametrize(
    "content",
    ['{"exceptions": null}', '{"exceptions": ["PYSEC-1"]}', '{"exceptions": {}}'],
)
def test_a_wrongly_shaped_exceptions_file_is_a_problem_not_a_crash(
    deps: ModuleType, tmp_path: Path, content: str
) -> None:
    path = tmp_path / "security-exceptions.json"
    path.write_text(content, encoding="utf-8")
    active, problems = deps.load_exceptions(path, TODAY)
    assert active == [] and problems


def test_pip_audit_ignores_only_active_exceptions(
    deps: ModuleType, tmp_path: Path
) -> None:
    expired = {**EXCEPTION, "id": "PYSEC-2099-2", "expires": "2027-01-02"}
    path = _exceptions(tmp_path, EXCEPTION, expired)
    seen: list[list[str]] = []
    deps.run_checks(
        deps.build_checks("backend", path, TODAY), lambda c, _cwd: seen.append(c) or 0
    )
    audit = next(c for c in seen if c[:3] == ["uv", "run", "pip-audit"])
    assert audit == ["uv", "run", "pip-audit", "--ignore-vuln", "PYSEC-2099-1"]


def test_the_exceptions_check_fails_on_a_problem_and_passes_otherwise(
    deps: ModuleType, tmp_path: Path
) -> None:
    bad = deps.build_checks(
        "backend", _exceptions(tmp_path, {**EXCEPTION, "approved-by": ""}), TODAY
    )
    assert deps.run_checks(bad, lambda _c, _cwd: 0) == [EXCEPTIONS_CHECK]
    good = deps.build_checks("backend", _exceptions(tmp_path, EXCEPTION), TODAY)
    assert deps.run_checks(good, lambda _c, _cwd: 0) == []


def test_the_shipped_exceptions_file_is_valid() -> None:
    data = json.loads(
        (ROOT / ".github" / "security-exceptions.json").read_text(encoding="utf-8")
    )
    assert isinstance(data["exceptions"], list)
