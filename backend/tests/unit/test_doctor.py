"""Environment and adoption checks (``scripts/doctor.py``)."""

import importlib.util
import json
import socket
import subprocess
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

SCRIPT = Path(__file__).parents[3] / "scripts" / "doctor.py"


@pytest.fixture(name="doctor", scope="module")
def doctor_fixture() -> ModuleType:
    spec = importlib.util.spec_from_file_location("doctor", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _which(*present: str) -> Callable[[str], str | None]:
    return lambda name: f"/bin/{name}" if name in present else None


class _Runner:
    """A fake ``subprocess.run`` that records its calls."""

    def __init__(self, code: int) -> None:
        self.code = code
        self.calls: list[list[str]] = []

    def __call__(self, argv: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append(argv)
        return subprocess.CompletedProcess(argv, self.code, "", "boom")


def test_missing_required_tools_are_errors_with_an_install_hint(
    doctor: ModuleType,
) -> None:
    findings = doctor.check_tools(_which("git", "uv"))
    errors = [f.message for f in findings if f.level == "error"]
    assert len(errors) == 2
    assert any("pnpm" in m and "install" in m.lower() for m in errors)
    assert any("just" in m for m in errors)


def test_missing_optional_tools_only_warn(doctor: ModuleType) -> None:
    findings = doctor.check_tools(_which("git", "uv", "pnpm", "just"))
    assert {f.level for f in findings} == {"warn"}
    assert {"docker", "gh"} <= {f.message.split()[0] for f in findings}


def test_all_tools_present_is_clean(doctor: ModuleType) -> None:
    every = ("git", "uv", "pnpm", "just", "docker", "gh")
    assert doctor.check_tools(_which(*every)) == []


def test_placeholders_in_codeowners_and_identity_files_are_reported(
    doctor: ModuleType, tmp_path: Path
) -> None:
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "CODEOWNERS").write_text(
        "* @org/maintainers\n/backend/ @org/backend\n", encoding="utf-8"
    )
    (tmp_path / "CONTRIBUTING.md").write_text("Use AIFS-0001.\n", encoding="utf-8")
    (tmp_path / "clean.md").write_text("nothing here\n", encoding="utf-8")
    files = [".github/CODEOWNERS", "CONTRIBUTING.md", "clean.md"]
    findings = doctor.check_placeholders(tmp_path, files)
    assert {f.level for f in findings} == {"warn"}
    text = " ".join(f.message for f in findings)
    assert "@org/" in text and ".github/CODEOWNERS" in text
    assert "AIFS" in text and "CONTRIBUTING.md" in text
    assert "clean.md" not in text
    assert "just init" in text and "adoption-playbook" in text


def test_a_long_list_of_files_is_abbreviated(
    doctor: ModuleType, tmp_path: Path
) -> None:
    files = [f"f{n}.md" for n in range(8)]
    for name in files:
        (tmp_path / name).write_text("AIFS-0001\n", encoding="utf-8")
    (message,) = [f.message for f in doctor.check_placeholders(tmp_path, files)]
    assert "f4.md" in message and "f5.md" not in message
    assert "and 3 more" in message


def test_docs_and_tests_may_keep_the_example_key(
    doctor: ModuleType, tmp_path: Path
) -> None:
    for relative in ("docs/spec.md", "backend/tests/unit/test_x.py"):
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("AIFS-0001 and @org/team\n", encoding="utf-8")
    files = ["docs/spec.md", "backend/tests/unit/test_x.py"]
    assert doctor.check_placeholders(tmp_path, files) == []


def _settings(tmp_path: Path, command: str, create_script: bool) -> dict[str, Any]:
    if create_script:
        path = tmp_path / ".claude" / "hooks" / "h.py"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("print('ok')\n", encoding="utf-8")
    args = ["run", "python", "${CLAUDE_PROJECT_DIR}/.claude/hooks/h.py"]
    entry = {"type": "command", "command": command, "args": args}
    return {"hooks": {"PreToolUse": [{"hooks": [entry]}]}}


def test_a_hook_that_runs_is_clean(doctor: ModuleType, tmp_path: Path) -> None:
    settings = _settings(tmp_path, "uv", True)
    run = _Runner(0)
    assert doctor.check_hooks(tmp_path, settings, _which("uv"), run) == []
    script = tmp_path / ".claude" / "hooks" / "h.py"
    assert script in [Path(arg) for arg in run.calls[0]]


def test_a_hook_whose_command_is_missing_fails_open_so_it_is_an_error(
    doctor: ModuleType, tmp_path: Path
) -> None:
    settings = _settings(tmp_path, "uv", True)
    findings = doctor.check_hooks(tmp_path, settings, _which(), _Runner(0))
    assert [f.level for f in findings] == ["error"]
    assert "uv" in findings[0].message and "not on PATH" in findings[0].message


def test_a_hook_script_that_is_missing_is_an_error(
    doctor: ModuleType, tmp_path: Path
) -> None:
    settings = _settings(tmp_path, "uv", False)
    findings = doctor.check_hooks(tmp_path, settings, _which("uv"), _Runner(0))
    assert [f.level for f in findings] == ["error"]
    assert "h.py" in findings[0].message and "missing" in findings[0].message


def test_a_hook_that_exits_non_zero_is_an_error(
    doctor: ModuleType, tmp_path: Path
) -> None:
    settings = _settings(tmp_path, "uv", True)
    findings = doctor.check_hooks(tmp_path, settings, _which("uv"), _Runner(1))
    assert [f.level for f in findings] == ["error"]
    assert "boom" in findings[0].message


def test_the_real_hooks_are_configured_and_present(doctor: ModuleType) -> None:
    root = SCRIPT.parents[1]
    settings = json.loads((root / ".claude" / "settings.json").read_text("utf-8"))
    commands = doctor.hook_commands(root, settings)
    assert len(commands) >= 3
    assert all(Path(script).exists() for _, script, _ in commands)


def test_git_hooks_must_be_installed(doctor: ModuleType, tmp_path: Path) -> None:
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    findings = doctor.check_git_hooks(hooks)
    assert [f.level for f in findings] == ["error", "error"]
    assert all("just hooks" in f.message for f in findings)
    (hooks / "pre-commit").write_text("#!/bin/sh\n", encoding="utf-8")
    (hooks / "commit-msg").write_text("#!/bin/sh\n", encoding="utf-8")
    assert doctor.check_git_hooks(hooks) == []


class _GitRunner:
    """A fake ``subprocess.run`` for git that fails with a given message."""

    def __init__(self, code: int, stderr: str = "") -> None:
        self.code, self.stderr = code, stderr

    def __call__(self, argv: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(argv, self.code, "", self.stderr)


def test_a_readable_repository_is_clean(doctor: ModuleType, tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    assert doctor.check_git_repo(tmp_path, _which("git"), _GitRunner(0)) == []


def test_a_repository_git_refuses_is_an_error_that_names_the_fix(
    doctor: ModuleType, tmp_path: Path
) -> None:
    """Dubious ownership (a root-owned bind mount) made the hooks check vanish silently."""
    (tmp_path / ".git").mkdir()
    stderr = f"fatal: detected dubious ownership in repository at '{tmp_path}'"
    findings = doctor.check_git_repo(tmp_path, _which("git"), _GitRunner(128, stderr))
    assert [f.level for f in findings] == ["error"]
    assert (
        "safe.directory" in findings[0].message and str(tmp_path) in findings[0].message
    )


def test_any_other_git_failure_is_an_error_with_git_s_message(
    doctor: ModuleType, tmp_path: Path
) -> None:
    (tmp_path / ".git").mkdir()
    findings = doctor.check_git_repo(
        tmp_path, _which("git"), _GitRunner(128, "fatal: corrupt")
    )
    assert [f.level for f in findings] == ["error"]
    assert "fatal: corrupt" in findings[0].message


def test_a_folder_without_git_only_warns_that_git_checks_are_skipped(
    doctor: ModuleType, tmp_path: Path
) -> None:
    findings = doctor.check_git_repo(tmp_path, _which("git"), _GitRunner(0))
    assert [f.level for f in findings] == ["warn"]
    assert "not a git repository" in findings[0].message


def test_a_missing_git_is_left_to_the_tool_check(
    doctor: ModuleType, tmp_path: Path
) -> None:
    assert doctor.check_git_repo(tmp_path, _which(), _GitRunner(1)) == []


def test_docker_not_running_only_warns(doctor: ModuleType) -> None:
    findings = doctor.check_docker(_which("docker"), _Runner(1))
    assert [f.level for f in findings] == ["warn"]
    assert "Docker Desktop" in findings[0].message
    assert doctor.check_docker(_which("docker"), _Runner(0)) == []
    assert doctor.check_docker(_which(), _Runner(1)) == []  # reported by check_tools


def test_busy_ports_warn_and_name_the_service(doctor: ModuleType) -> None:
    ports = {8000: "backend", 5173: "frontend"}
    findings = doctor.check_ports(ports, lambda port: port == 8000)
    assert [(f.level, f.message) for f in findings] == [
        (
            "warn",
            "port 8000 (backend) is already in use; stop the other process "
            "or change the port",
        )
    ]


def test_port_probe_sees_a_listening_socket(doctor: ModuleType) -> None:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        assert doctor._port_is_busy(port)  # pylint: disable=protected-access
    assert not doctor._port_is_busy(port)  # pylint: disable=protected-access


def test_exit_code_depends_on_errors_and_strict(doctor: ModuleType) -> None:
    warn = doctor.Finding("warn", "w")
    error = doctor.Finding("error", "e")
    assert doctor.exit_code([], strict=False) == 0
    assert doctor.exit_code([warn], strict=False) == 0
    assert doctor.exit_code([warn], strict=True) == 1
    assert doctor.exit_code([error], strict=False) == 1


def test_report_prints_each_finding_and_a_summary(
    doctor: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    doctor.report([doctor.Finding("error", "bad"), doctor.Finding("warn", "meh")])
    out = capsys.readouterr().out
    assert "ERROR bad" in out and "WARN  meh" in out
    assert "1 error" in out and "1 warning" in out
    doctor.report([])
    assert "healthy" in capsys.readouterr().out
