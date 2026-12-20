"""The adopter documentation: a line budget for every Markdown file and no drift from the code.

Three facts are easy to let rot, so each is checked against its source of truth: every ``just`` recipe is
documented, every top-level path is in the layout, and every runtime dependency is in the tech stack.
"""

import json
import re
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[3]
MAX_LINES = 500
ADOPTER_DOCS = [
    "README.md",
    "INSTRUCTIONS.md",
    "docs/adopters/README.md",
    "docs/adopters/tech-stack.md",
    "docs/adopters/repository-layout.md",
    "docs/adopters/commands.md",
]
RECIPE = re.compile(r"^(?P<name>[a-z][\w-]*)(?:\s+\S+)*\s*:(?!=)", re.MULTILINE)


def _text(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def _tracked(*patterns: str) -> list[str]:
    result = subprocess.run(
        ["git", "ls-files", *patterns],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return [line for line in result.stdout.splitlines() if line]


def _recipes() -> list[str]:
    names = []
    for line in _text("justfile").splitlines():
        if line.startswith(("set ", "#", " ", "[")):
            continue
        match = RECIPE.match(line)
        if match:
            names.append(match.group("name"))
    return names


@pytest.mark.parametrize("path", _tracked("*.md"))
def test_no_markdown_file_exceeds_the_line_budget(path: str) -> None:
    lines = len((ROOT / path).read_text(encoding="utf-8").splitlines())
    assert lines <= MAX_LINES, f"{path} has {lines} lines; split it (limit {MAX_LINES})"


@pytest.mark.parametrize("path", ADOPTER_DOCS)
def test_each_adopter_doc_exists(path: str) -> None:
    assert (ROOT / path).is_file()


def test_the_recipe_parser_finds_the_known_recipes() -> None:
    assert {"setup", "init", "doctor", "check", "api-gen"} <= set(_recipes())


@pytest.mark.parametrize("recipe", _recipes())
def test_every_just_recipe_is_documented(recipe: str) -> None:
    assert f"just {recipe}" in _text("docs/adopters/commands.md"), recipe


def test_every_top_level_path_is_in_the_layout() -> None:
    layout = _text("docs/adopters/repository-layout.md")
    top_level = {path.split("/")[0] for path in _tracked()}
    missing = sorted(name for name in top_level if name not in layout)
    assert not missing, f"add to docs/adopters/repository-layout.md: {missing}"


def test_every_runtime_dependency_is_in_the_tech_stack() -> None:
    stack = _text("docs/adopters/tech-stack.md").lower()
    pyproject = tomllib.loads(_text("backend/pyproject.toml"))
    package = json.loads(_text("frontend/package.json"))
    backend = [
        re.split(r"[\[<>=]", dep)[0] for dep in pyproject["project"]["dependencies"]
    ]
    frontend = list(package["dependencies"])
    missing = [name for name in backend + frontend if name.lower() not in stack]
    assert not missing, f"add to docs/adopters/tech-stack.md: {missing}"


def test_the_tech_stack_states_the_pinned_runtime_versions() -> None:
    stack = _text("docs/adopters/tech-stack.md")
    node_major = _text(".nvmrc").strip().split(".")[0]
    assert "Python 3.13" in stack
    assert f"Node.js {node_major}" in stack


def test_the_readme_points_at_the_adopter_guide() -> None:
    readme = _text("README.md")
    assert "INSTRUCTIONS.md" in readme and "docs/adopters/README.md" in readme
