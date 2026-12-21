"""Adopting the template: ``scripts/init_project.py`` (``just init``)."""

import importlib.util
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).parents[3]


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(name="init", scope="module")
def init_fixture() -> ModuleType:
    return _load("init_project")


@pytest.fixture(name="doctor", scope="module")
def doctor_fixture() -> ModuleType:
    return _load("doctor")


@pytest.fixture(name="config")
def config_fixture(init: ModuleType) -> object:
    return init.Config(
        key="ACME",
        product="acme",
        org="acme-inc",
        jira_url="https://acme.atlassian.net",
        holder="Acme Inc.",
    )


FILES = {
    ".github/CODEOWNERS": "* @org/maintainers\n/backend/ @org/backend @org/maintainers\n",
    ".github/ISSUE_TEMPLATE/config.yml": (
        "url: https://your-company.atlassian.net/jira/software/projects/AIFS/boards\n"
    ),
    ".github/workflows/_repo.yml": (
        "pattern='^(feat|fix): .+( \\(AIFS-[0-9]{4}\\))?$'\n"
        "# see docs/03-ai-first/self-improving-loop.md\n"
    ),
    ".github/workflows/_backend.yml": (
        "run: docker build -t ai-first-backend:ci .\n"
        "# policy: docs/03-ai-first/md-governance.md\n"
    ),
    "CLAUDE.md": "Branch `type/AIFS-0001/short-slug`; see docs/03-ai-first/context.md\n",
    "LICENSE": "Copyright (c) 2026 The AI-First Boilerplate Authors\n",
    "docker-compose.yml": "name: ai-first\nservices: {}\n",
    ".devcontainer/devcontainer.json": '{\n  "name": "ai-first",\n}\n',
    "backend/pyproject.toml": 'name = "ai-first-backend"\nmark = "AIFS-0001"\n',
    "backend/uv.lock": 'version = 1\n\n[[package]]\nname = "ai-first-backend"\n',
    "frontend/package.json": '{\n  "name": "ai-first-frontend"\n}\n',
    "docs/spec.md": "Example AIFS-0001 for @org/team at your-company.atlassian.net\n",
    "backend/tests/unit/test_x.py": "KEY = 'AIFS-0001'\n",
    "README.md": "# AI-First React-TS + FastAPI Boilerplate\n",
}


def _tree(tmp_path: Path) -> list[str]:
    for relative, text in FILES.items():
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    return sorted(FILES)


def _text(root: Path, relative: str) -> str:
    return (root / relative).read_bytes().decode("utf-8")


def test_every_placeholder_is_replaced_where_the_playbook_lists_it(
    init: ModuleType, config: object, tmp_path: Path
) -> None:
    changes = init.plan(tmp_path, _tree(tmp_path), config)
    assert changes[".github/CODEOWNERS"] == (
        "* @acme-inc/maintainers\n/backend/ @acme-inc/backend @acme-inc/maintainers\n"
    )
    assert changes[".github/ISSUE_TEMPLATE/config.yml"] == (
        "url: https://acme.atlassian.net/jira/software/projects/ACME/boards\n"
    )
    assert "ACME-[0-9]{4}" in changes[".github/workflows/_repo.yml"]
    assert "Branch `type/ACME-0001/short-slug`" in changes["CLAUDE.md"]
    assert changes["LICENSE"] == "Copyright (c) 2026 Acme Inc.\n"
    assert changes["docker-compose.yml"].startswith("name: acme\n")
    assert '"name": "acme"' in changes[".devcontainer/devcontainer.json"]
    assert 'name = "acme-backend"' in changes["backend/pyproject.toml"]
    assert 'name = "acme-backend"' in changes["backend/uv.lock"]
    assert '"name": "acme-frontend"' in changes["frontend/package.json"]
    assert "acme-backend:ci" in changes[".github/workflows/_backend.yml"]


def test_docs_tests_and_paths_that_merely_contain_ai_first_are_left_alone(
    init: ModuleType, config: object, tmp_path: Path
) -> None:
    changes = init.plan(tmp_path, _tree(tmp_path), config)
    assert "docs/spec.md" not in changes
    assert "backend/tests/unit/test_x.py" not in changes
    assert "README.md" not in changes
    assert (
        "docs/03-ai-first/self-improving-loop.md"
        in changes[".github/workflows/_repo.yml"]
    )
    assert (
        "docs/03-ai-first/md-governance.md" in changes[".github/workflows/_backend.yml"]
    )
    assert "docs/03-ai-first/context.md" in changes["CLAUDE.md"]


def test_applying_the_plan_twice_changes_nothing_more(
    init: ModuleType, config: object, tmp_path: Path
) -> None:
    files = _tree(tmp_path)
    init.apply(tmp_path, init.plan(tmp_path, files, config))
    assert init.plan(tmp_path, files, config) == {}


def test_line_endings_and_bytes_outside_the_placeholders_are_kept(
    init: ModuleType, config: object, tmp_path: Path
) -> None:
    path = tmp_path / "LICENSE"
    path.write_bytes(
        b"line one\r\nCopyright (c) 2026 The AI-First Boilerplate Authors\r\n"
    )
    init.apply(tmp_path, init.plan(tmp_path, ["LICENSE"], config))
    assert path.read_bytes() == b"line one\r\nCopyright (c) 2026 Acme Inc.\r\n"


def test_binary_and_missing_files_are_skipped(
    init: ModuleType, config: object, tmp_path: Path
) -> None:
    (tmp_path / "logo.png").write_bytes(b"\x89PNG\xff\xfe AIFS")
    assert init.plan(tmp_path, ["logo.png", "gone.md"], config) == {}


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("key", "acme"),
        ("key", "A"),
        ("key", "AC ME"),
        ("product", "Acme"),
        ("product", "-acme"),
        ("product", "ai first"),
        ("org", "acme/inc"),
        ("org", ""),
        ("jira_url", "http://acme.atlassian.net"),
        ("jira_url", "acme.atlassian.net"),
        ("holder", "  "),
    ],
)
def test_bad_values_are_rejected_with_a_reason(
    init: ModuleType, config: object, field: str, value: str
) -> None:
    bad = init.dataclasses.replace(config, **{field: value})
    problems = init.validate(bad)
    assert problems and any(field.replace("_", "-") in p for p in problems)
    assert init.validate(config) == []


def _git_repo(tmp_path: Path) -> None:
    files = _tree(tmp_path)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", *files], cwd=tmp_path, check=True)


ARGS = [
    "--key",
    "ACME",
    "--product",
    "acme",
    "--org",
    "acme-inc",
    "--jira-url",
    "https://acme.atlassian.net",
    "--holder",
    "Acme Inc.",
]


def _run(init: ModuleType, tmp_path: Path, *extra: str) -> int:
    return int(init.main(["init_project.py", "--root", str(tmp_path), *ARGS, *extra]))


def test_without_yes_it_only_reports_what_would_change(
    init: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _git_repo(tmp_path)
    assert _run(init, tmp_path) == 0
    out = capsys.readouterr().out
    assert "dry run" in out.lower() and "LICENSE" in out and "--yes" in out
    assert _text(tmp_path, "LICENSE") == FILES["LICENSE"]
    assert not (tmp_path / ".init-done").exists()


def test_with_yes_it_applies_and_records_the_run(
    init: ModuleType, tmp_path: Path
) -> None:
    _git_repo(tmp_path)
    assert _run(init, tmp_path, "--yes") == 0
    assert _text(tmp_path, "LICENSE") == "Copyright (c) 2026 Acme Inc.\n"
    marker = _text(tmp_path, ".init-done")
    assert "ACME" in marker and "acme-inc" in marker


def test_a_multi_word_holder_survives_just_dropping_the_quotes(
    init: ModuleType, tmp_path: Path
) -> None:
    """``just`` joins its arguments into one string, so ``"Acme Inc."`` arrives as two words."""
    _git_repo(tmp_path)
    argv = ["init_project.py", "--root", str(tmp_path), *ARGS[:-2]]
    assert init.main([*argv, "--holder", "Acme", "Inc.", "--yes"]) == 0
    assert _text(tmp_path, "LICENSE") == "Copyright (c) 2026 Acme Inc.\n"


def test_a_holder_followed_by_another_option_stops_at_the_option(
    init: ModuleType, tmp_path: Path
) -> None:
    _git_repo(tmp_path)
    argv = ["init_project.py", "--root", str(tmp_path), *ARGS[:-2]]
    assert init.main([*argv, "--holder", "Acme", "Inc.", "--yes", "--force"]) == 0


def test_it_refuses_to_run_twice_unless_forced(
    init: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _git_repo(tmp_path)
    assert _run(init, tmp_path, "--yes") == 0
    capsys.readouterr()
    assert _run(init, tmp_path, "--yes") == 1
    assert "--force" in capsys.readouterr().err
    assert _run(init, tmp_path, "--yes", "--force") == 0


def test_invalid_values_stop_the_run_before_anything_is_written(
    init: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _git_repo(tmp_path)
    argv = ["init_project.py", "--root", str(tmp_path), *ARGS, "--yes"]
    argv[argv.index("ACME")] = "acme"
    assert init.main(argv) == 1
    assert "key" in capsys.readouterr().err
    assert _text(tmp_path, "LICENSE") == FILES["LICENSE"]


def test_after_init_the_doctor_finds_no_placeholders(
    init: ModuleType, doctor: ModuleType, config: object, tmp_path: Path
) -> None:
    files = _tree(tmp_path)
    assert doctor.check_placeholders(tmp_path, files) != []
    init.apply(tmp_path, init.plan(tmp_path, files, config))
    assert doctor.check_placeholders(tmp_path, files) == []


@pytest.mark.skipif(
    (ROOT / ".init-done").exists(),
    reason="template-only check: an initialised project no longer has the placeholders",
)
def test_the_real_repository_ends_with_no_placeholders_the_doctor_would_flag(
    init: ModuleType, doctor: ModuleType, config: object
) -> None:
    listed = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.splitlines()
    files = [name for name in listed if (ROOT / name).is_file()]
    changes = init.plan(ROOT, files, config)
    assert {".github/CODEOWNERS", "LICENSE", "docker-compose.yml"} <= set(changes)
    assert "backend/uv.lock" in changes and "frontend/package.json" in changes
    leftovers = []
    for relative in files:
        if doctor._is_example_location(relative):  # pylint: disable=protected-access
            continue
        try:
            text = changes.get(relative) or (ROOT / relative).read_bytes().decode(
                "utf-8"
            )
        except UnicodeDecodeError:
            continue
        leftovers += [
            f"{relative}: {token}" for token in doctor.PLACEHOLDERS if token in text
        ]
    assert leftovers == []
