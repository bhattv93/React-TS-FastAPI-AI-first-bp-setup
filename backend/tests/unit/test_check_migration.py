"""The migration safety checker bundled with the ``new-db-migration`` skill."""

import importlib.util
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).parents[3]
SCRIPT = (
    REPO_ROOT
    / ".claude"
    / "skills"
    / "new-db-migration"
    / "scripts"
    / "check_migration.py"
)


@pytest.fixture(name="checker")
def checker_fixture() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_migration", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _messages(checker: ModuleType, sql: str) -> list[str]:
    return list(checker.lint_sql(sql, "V1__x.sql"))


def test_the_real_migrations_pass(checker: ModuleType) -> None:
    files = sorted((REPO_ROOT / "backend" / "db" / "migrations").glob("V*.sql"))
    assert files
    for path in files:
        assert not checker.lint_sql(path.read_text(encoding="utf-8"), path.name)


def test_named_constraints_and_index_pass(checker: ModuleType) -> None:
    sql = """
    CREATE TABLE item (
        id      BIGINT       NOT NULL,
        sku     VARCHAR(40)  NOT NULL,
        owner   BIGINT       NOT NULL,
        qty     INTEGER      NOT NULL,
        CONSTRAINT pk_item PRIMARY KEY (id),
        CONSTRAINT uq_item_sku UNIQUE (sku),
        CONSTRAINT fk_item_owner_app_user FOREIGN KEY (owner) REFERENCES app_user (id),
        CONSTRAINT ck_item_qty_positive CHECK (qty > 0)
    );
    CREATE INDEX ix_item_owner ON item (owner);
    ALTER TABLE item ADD COLUMN note TEXT NULL, ALTER COLUMN qty SET DEFAULT 1;
    """
    assert _messages(checker, sql) == []


@pytest.mark.parametrize(
    "sql",
    [
        "CREATE TABLE t (id BIGINT PRIMARY KEY);",
        "CREATE TABLE t (id BIGINT, sku TEXT UNIQUE);",
        "CREATE TABLE t (id BIGINT, owner BIGINT REFERENCES u (id));",
        "CREATE TABLE t (qty INT, CHECK (qty > 0));",
        "ALTER TABLE t ADD COLUMN owner BIGINT REFERENCES u (id);",
        "ALTER TABLE t ADD PRIMARY KEY (id);",
    ],
)
def test_unnamed_constraints_are_reported(checker: ModuleType, sql: str) -> None:
    messages = _messages(checker, sql)
    assert len(messages) == 1
    assert "unnamed constraint" in messages[0]


@pytest.mark.parametrize(
    ("sql", "expected_prefix"),
    [
        ("CREATE TABLE t (id INT, CONSTRAINT t_pkey PRIMARY KEY (id));", "pk_"),
        ("ALTER TABLE t ADD CONSTRAINT sku_unique UNIQUE (sku);", "uq_"),
        (
            "ALTER TABLE t ADD CONSTRAINT owner_fk FOREIGN KEY (o) REFERENCES u (id);",
            "fk_",
        ),
        ("ALTER TABLE t ADD CONSTRAINT positive CHECK (qty > 0);", "ck_"),
    ],
)
def test_constraint_names_must_use_the_orm_prefix(
    checker: ModuleType, sql: str, expected_prefix: str
) -> None:
    messages = _messages(checker, sql)
    assert len(messages) == 1
    assert f"`{expected_prefix}`" in messages[0]


@pytest.mark.parametrize(
    "sql",
    [
        "CREATE INDEX ON item (owner);",
        "CREATE INDEX item_owner_idx ON item (owner);",
    ],
)
def test_indexes_must_be_named_with_ix(checker: ModuleType, sql: str) -> None:
    messages = _messages(checker, sql)
    assert len(messages) == 1
    assert "index" in messages[0]


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE item;",
        "ALTER TABLE item DROP COLUMN note;",
        "TRUNCATE item;",
        "DELETE FROM item;",
    ],
)
def test_destructive_statements_are_reported(checker: ModuleType, sql: str) -> None:
    messages = _messages(checker, sql)
    assert len(messages) == 1
    assert "destructive" in messages[0]


def test_safe_drops_and_scoped_deletes_are_allowed(checker: ModuleType) -> None:
    sql = """
    ALTER TABLE item ALTER COLUMN note DROP NOT NULL;
    ALTER TABLE item ALTER COLUMN qty DROP DEFAULT;
    DELETE FROM item WHERE sku = 'obsolete';
    """
    assert _messages(checker, sql) == []


def test_an_acceptance_criterion_can_allow_a_destructive_statement(
    checker: ModuleType,
) -> None:
    sql = "-- allow-destructive: AIFS-0007 AC-3\nALTER TABLE item DROP COLUMN note;\n"
    assert _messages(checker, sql) == []


def test_a_reason_without_an_acceptance_criterion_does_not_allow_it(
    checker: ModuleType,
) -> None:
    sql = "-- allow-destructive: cleanup\nDROP TABLE item;\n"
    assert len(_messages(checker, sql)) == 1


def test_concurrent_index_needs_the_no_transaction_directive(
    checker: ModuleType,
) -> None:
    sql = "CREATE INDEX CONCURRENTLY ix_item_owner ON item (owner);"
    messages = _messages(checker, sql)
    assert len(messages) == 1
    assert "executeInTransaction=false" in messages[0]
    directive = "-- flyway:executeInTransaction=false\n"
    assert _messages(checker, directive + sql) == []


def test_comments_and_strings_are_ignored(checker: ModuleType) -> None:
    sql = """
    -- DROP TABLE item;  (a comment, not a statement)
    /* TRUNCATE item; */
    INSERT INTO app_meta (key, value) VALUES ('note', 'DROP TABLE x; DELETE FROM y');
    """
    assert _messages(checker, sql) == []


def test_messages_carry_the_line_of_the_statement(checker: ModuleType) -> None:
    sql = "-- header\n\nCREATE TABLE ok (id INT, CONSTRAINT pk_ok PRIMARY KEY (id));\n\nDROP TABLE item;\n"
    assert _messages(checker, sql) == [
        "V1__x.sql:5: destructive statement `DROP TABLE`; needs "
        "`-- allow-destructive: <KEY> AC-n` naming the acceptance criterion that requires it"
    ]


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def test_edits_to_migrations_present_on_the_base_are_reported(
    checker: ModuleType, tmp_path: Path
) -> None:
    migrations = tmp_path / "backend" / "db" / "migrations"
    migrations.mkdir(parents=True)
    applied = migrations / "V1__applied.sql"
    applied.write_text("SELECT 1;\n", encoding="utf-8")
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "-c", "user.email=t@t", "-c", "user.name=t", "add", ".")
    _git(tmp_path, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base")

    (migrations / "V2__new.sql").write_text("SELECT 2;\n", encoding="utf-8")
    assert checker.applied_edits(tmp_path, "main") == []

    applied.write_text("SELECT 3;\n", encoding="utf-8")
    assert checker.applied_edits(tmp_path, "main") == [
        "backend/db/migrations/V1__applied.sql: applied migrations are immutable; "
        "revert this edit and add a new migration instead"
    ]


def test_migrations_added_to_the_base_after_branching_are_not_edits(
    checker: ModuleType, tmp_path: Path
) -> None:
    migrations = tmp_path / "backend" / "db" / "migrations"
    migrations.mkdir(parents=True)
    (migrations / "V1__applied.sql").write_text("SELECT 1;\n", encoding="utf-8")
    ident = ["-c", "user.email=t@t", "-c", "user.name=t"]
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, *ident, "add", ".")
    _git(tmp_path, *ident, "commit", "-qm", "base")
    _git(tmp_path, "checkout", "-q", "-b", "feature")
    _git(tmp_path, "checkout", "-q", "main")
    (migrations / "V2__landed_on_main.sql").write_text("SELECT 2;\n", encoding="utf-8")
    _git(tmp_path, *ident, "add", ".")
    _git(tmp_path, *ident, "commit", "-qm", "main moves on")
    _git(tmp_path, "checkout", "-q", "feature")

    assert checker.applied_edits(tmp_path, "main") == []


def test_main_reports_problems_and_exit_code(
    checker: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    migrations = tmp_path / "backend" / "db" / "migrations"
    migrations.mkdir(parents=True)
    (migrations / "V1__ok.sql").write_text(
        "CREATE TABLE a (id INT, CONSTRAINT pk_a PRIMARY KEY (id));\n", encoding="utf-8"
    )
    assert checker.main(["check_migration.py", "--root", str(tmp_path)]) == 0
    assert "Migration check passed" in capsys.readouterr().out

    (migrations / "V2__bad.sql").write_text("TRUNCATE a;\n", encoding="utf-8")
    assert checker.main(["check_migration.py", "--root", str(tmp_path)]) == 1
    assert "V2__bad.sql:1: destructive" in capsys.readouterr().err
