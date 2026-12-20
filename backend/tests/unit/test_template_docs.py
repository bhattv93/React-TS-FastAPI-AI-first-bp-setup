"""WP-A9: the adoption docs stay in step with ``just init`` and the GitHub template mechanics."""

import importlib.util
import re
import shlex
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[3]
DOCS = ["docs/11-adoption-playbook.md", "INSTRUCTIONS.md"]
INIT_LINE = re.compile(r"^\s*just init\b(?P<args>[^#\n]*)", re.MULTILINE)


def _init_module():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location(
        "init_project", ROOT / "scripts" / "init_project.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _examples() -> list[tuple[str, str]]:
    found = []
    for doc in DOCS:
        text = (ROOT / doc).read_text(encoding="utf-8")
        for match in INIT_LINE.finditer(text):
            found.append((doc, match.group("args").strip()))
    return found


def test_the_docs_contain_init_examples() -> None:
    assert {doc for doc, _ in _examples()} == set(DOCS)


@pytest.mark.skipif(
    (ROOT / ".init-done").exists(), reason="the project is already initialised"
)
@pytest.mark.parametrize("doc,args", _examples())
def test_every_documented_init_command_runs_as_a_dry_run(
    doc: str, args: str, capsys: pytest.CaptureFixture[str]
) -> None:
    tokens = [token for token in shlex.split(args) if token != "--yes"]
    code = _init_module().main(["init_project.py", *tokens, "--root", str(ROOT)])
    assert code == 0, f"{doc}: `just init {args}` was rejected: {capsys.readouterr()}"


def test_the_playbook_explains_the_template_setting_and_the_guided_path() -> None:
    playbook = (ROOT / "docs/11-adoption-playbook.md").read_text(encoding="utf-8")
    assert "Template repository" in playbook
    assert "INSTRUCTIONS.md" in playbook
    assert "gh repo edit --template" in playbook


def test_the_readme_tells_visitors_to_use_the_template() -> None:
    assert "Use this template" in (ROOT / "README.md").read_text(encoding="utf-8")
