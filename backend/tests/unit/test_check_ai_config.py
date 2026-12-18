"""The AI-configuration linter that enforces the context budgets."""

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).parents[3]
SCRIPT = REPO_ROOT / "scripts" / "check_ai_config.py"


@pytest.fixture(name="lint")
def lint_fixture() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_ai_config", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _compliant(root: Path) -> None:
    _write(root, "CLAUDE.md", "# Root\n")
    _write(
        root,
        ".claude/rules/backend/style.md",
        '---\npaths:\n  - "backend/**"\n---\n# Style\n',
    )
    _write(
        root,
        ".claude/skills/new-thing/SKILL.md",
        "---\nname: new-thing\ndescription: Scaffold a thing.\n---\n# New thing\n",
    )
    _write(
        root,
        ".claude/agents/reviewer.md",
        "---\nname: reviewer\ndescription: Reviews.\ntools: Read\n"
        "disallowedTools: Edit, Write\nmodel: haiku\nmaxTurns: 10\n---\nBody\n",
    )


def test_the_real_repository_complies(lint: ModuleType) -> None:
    assert lint.check(REPO_ROOT) == []


def test_frontmatter_parser_handles_missing_and_unterminated_blocks(
    lint: ModuleType,
) -> None:
    assert lint.parse_frontmatter("no frontmatter") == {}
    assert lint.parse_frontmatter("---\nname: a\n") == {}
    assert lint.parse_frontmatter('---\nname: a\npaths:\n  - "x"\n---\n') == {
        "name": "a",
        "paths": "",
    }


def test_compliant_tree_passes(lint: ModuleType, tmp_path: Path) -> None:
    _compliant(tmp_path)
    assert lint.check(tmp_path) == []
    assert lint.main(["check", str(tmp_path)]) == 0


def test_size_budgets_and_docs_imports_are_enforced(
    lint: ModuleType, tmp_path: Path
) -> None:
    _compliant(tmp_path)
    _write(tmp_path, "CLAUDE.md", "line\n" * 151 + "@docs/big.md\n")
    _write(tmp_path, "backend/CLAUDE.md", "line\n" * 101)
    _write(tmp_path, ".github/copilot-instructions.md", "line\n" * 31)
    problems = "\n".join(lint.check(tmp_path))
    assert "CLAUDE.md: 152 lines exceeds the budget of 150" in problems
    assert "backend/CLAUDE.md: 101 lines" in problems
    assert "copilot-instructions.md: 31 lines" in problems
    assert "do not @-import docs" in problems


def test_rules_must_be_scoped_and_small(lint: ModuleType, tmp_path: Path) -> None:
    _compliant(tmp_path)
    _write(tmp_path, ".claude/rules/global.md", "# No paths\n")
    _write(tmp_path, ".claude/rules/long.md", "---\npaths:\n---\n" + "x\n" * 61)
    problems = "\n".join(lint.check(tmp_path))
    assert "global.md: rules must declare `paths:`" in problems
    assert "long.md" in problems and "exceeds the budget of 60" in problems


def test_skills_need_matching_name_description_and_safe_invocation(
    lint: ModuleType, tmp_path: Path
) -> None:
    _compliant(tmp_path)
    _write(tmp_path, ".claude/skills/wrong/SKILL.md", "---\nname: other\n---\n")
    _write(
        tmp_path,
        ".claude/skills/deploy-backend/SKILL.md",
        "---\nname: deploy-backend\ndescription: Deploys.\n---\n",
    )
    _write(
        tmp_path,
        ".claude/skills/wordy/SKILL.md",
        "---\nname: wordy\ndescription: " + "d" * 1025 + "\n---\n",
    )
    problems = "\n".join(lint.check(tmp_path))
    assert "`name` must equal the folder name 'wrong'" in problems
    assert "missing `description`" in problems
    assert "side-effect skills must set `disable-model-invocation: true`" in problems
    assert "description is 1025 chars" in problems


def test_skill_bundles_follow_the_progressive_disclosure_rules(
    lint: ModuleType, tmp_path: Path
) -> None:
    _compliant(tmp_path)
    skill = ".claude/skills/new-thing"
    _write(
        tmp_path,
        f"{skill}/SKILL.md",
        "---\nname: new-thing\ndescription: Scaffold a thing.\n---\n"
        "Read `references/guide.md`, run `scripts/check.py`, see `references/gone.md`.\n"
        "Never write scripts\\check.py.\n",
    )
    _write(tmp_path, f"{skill}/scripts/check.py", "print('ok')\n")
    _write(tmp_path, f"{skill}/scripts/setup.sh", "echo hi\n")
    _write(tmp_path, f"{skill}/references/guide.md", "See [deeper](deeper.md).\n")
    _write(tmp_path, f"{skill}/references/deeper.md", "# Deeper\n" + "x\n" * 101)
    problems = "\n".join(lint.check(tmp_path))
    assert "SKILL.md: mentions `references/gone.md`, which does not exist" in problems
    assert "SKILL.md:6: use forward slashes in paths (`scripts\\check.py`)" in problems
    assert (
        "references/guide.md: links to deeper.md; keep references one level" in problems
    )
    assert "references/deeper.md: 102 lines and no `## Contents`" in problems
    assert "scripts/setup.sh: write skill scripts in Python or Node" in problems
    assert "references/guide.md`, which does not exist" not in problems


def test_agents_must_pin_a_model_and_least_privilege_tools(
    lint: ModuleType, tmp_path: Path
) -> None:
    _compliant(tmp_path)
    _write(
        tmp_path, ".claude/agents/loose.md", "---\nname: loose\ndescription: x\n---\n"
    )
    _write(
        tmp_path,
        ".claude/agents/mismatch.md",
        "---\nname: nope\ndescription: x\ntools: Read\ndisallowedTools: Edit\n"
        "model: haiku\nmaxTurns: 5\n---\n",
    )
    problems = "\n".join(lint.check(tmp_path))
    assert "loose.md: missing `tools`" in problems
    assert "loose.md: missing `model` (pin a model" in problems
    assert "`name` must equal the file name 'mismatch'" in problems
    assert lint.main(["check", str(tmp_path)]) == 1


def test_agents_need_a_turn_cap_and_an_explicit_write_deny(
    lint: ModuleType, tmp_path: Path
) -> None:
    _compliant(tmp_path)
    _write(
        tmp_path,
        ".claude/agents/uncapped.md",
        "---\nname: uncapped\ndescription: x\ntools: Read\nmodel: haiku\n---\n",
    )
    _write(
        tmp_path,
        ".claude/agents/zero.md",
        "---\nname: zero\ndescription: x\ntools: Read\ndisallowedTools: Edit, Write\n"
        "model: haiku\nmaxTurns: 0\n---\n",
    )
    _write(
        tmp_path,
        ".claude/agents/leaky.md",
        "---\nname: leaky\ndescription: x\ntools: Read\ndisallowedTools: Edit\n"
        "model: haiku\nmaxTurns: 5\n---\n",
    )
    for name, turns in {"word": "abc", "negative": "-3", "unicode": "²"}.items():
        _write(
            tmp_path,
            f".claude/agents/{name}.md",
            f"---\nname: {name}\ndescription: x\ntools: Read\n"
            f"disallowedTools: Edit, Write\nmodel: haiku\nmaxTurns: {turns}\n---\n",
        )
    _write(
        tmp_path,
        ".claude/agents/listed.md",
        "---\nname: listed\ndescription: x\ntools: Read\ndisallowedTools:\n"
        "  - Edit\n  - Write\nmodel: haiku\nmaxTurns: 5\n---\n",
    )
    problems = "\n".join(lint.check(tmp_path))
    assert "uncapped.md: missing `maxTurns` (cap the cost" in problems
    assert "uncapped.md: missing `disallowedTools`" in problems
    assert "zero.md: `maxTurns` must be a positive integer" in problems
    for name in ("word", "negative", "unicode"):
        assert f"{name}.md: `maxTurns` must be a positive integer" in problems
    assert "leaky.md: `disallowedTools` must include Edit and Write" in problems
    assert "listed.md: missing `disallowedTools` (" in problems
    assert "comma-separated list on one line" in problems


def test_read_only_agents_must_not_list_write_tools(
    lint: ModuleType, tmp_path: Path
) -> None:
    _compliant(tmp_path)
    _write(
        tmp_path,
        ".claude/agents/writer.md",
        "---\nname: writer\ndescription: x\ntools: Read, Write\n"
        "disallowedTools: Edit, Write\nmodel: haiku\nmaxTurns: 5\n---\n",
    )
    problems = "\n".join(lint.check(tmp_path))
    assert "writer.md: read-only agents must not list Write in `tools`" in problems


def test_unknown_frontmatter_fields_are_flagged_because_claude_ignores_them(
    lint: ModuleType, tmp_path: Path
) -> None:
    _compliant(tmp_path)
    _write(
        tmp_path,
        ".claude/agents/typo.md",
        "---\nname: typo\ndescription: x\ntools: Read\ndisallowedTools: Edit, Write\n"
        "model: haiku\nmaxTurn: 5\nmaxTurns: 5\n---\n",
    )
    _write(
        tmp_path,
        ".claude/skills/typo/SKILL.md",
        "---\nname: typo\ndescription: x\ndisable-model-invokation: true\n---\n",
    )
    problems = "\n".join(lint.check(tmp_path))
    assert "typo.md: unknown frontmatter field `maxTurn`" in problems
    assert "typo/SKILL.md: unknown frontmatter field `disable-model-invokation`" in (
        problems
    )


def test_skill_trigger_text_shares_one_listing_budget(
    lint: ModuleType, tmp_path: Path
) -> None:
    _compliant(tmp_path)
    _write(
        tmp_path,
        ".claude/skills/long/SKILL.md",
        "---\nname: long\ndescription: "
        + "d" * 800
        + "\nwhen_to_use: "
        + "w" * 800
        + "\n---\n",
    )
    problems = "\n".join(lint.check(tmp_path))
    assert "long/SKILL.md: description + when_to_use is 1600 chars" in problems


def test_skill_delegates_to_names_must_be_real_agents(
    lint: ModuleType, tmp_path: Path
) -> None:
    _compliant(tmp_path)
    _write(
        tmp_path,
        ".claude/skills/new-thing/SKILL.md",
        "---\nname: new-thing\ndescription: Scaffold a thing.\n---\n# New thing\n\n"
        "## Delegates to\n\n- `reviewer`: after the diff exists.\n"
        "- `ghost-agent`: never defined.\n\n```bash\n# a comment, not a heading\n```\n\n"
        "- `after-fence`: still inside the section.\n\n"
        "## Done when\n\n- `not-an-agent` is fine here.\n",
    )
    problems = "\n".join(lint.check(tmp_path))
    assert "new-thing/SKILL.md: delegates to unknown agent `ghost-agent`" in problems
    assert "unknown agent `after-fence`" in problems
    assert "unknown agent `reviewer`" not in problems
    assert "not-an-agent" not in problems
