---
name: new-db-migration
description: Create a Flyway SQL migration together with its SQLAlchemy model change and verify them with the schema drift test. Use when adding or changing tables, columns, indexes or constraints.
argument-hint: "[snake_case_description]"
paths:
  - "backend/**"
---

# New database migration

**Canonical example:** `backend/db/migrations/V202610240001__create_app_meta.sql` with
`backend/src/app/models/app_meta.py`. Applied migrations are immutable; this skill only ever adds files.

## Steps

1. **Create the file:** `just db-new <snake_name>` (prints the new path under `backend/db/migrations/`).
2. **Changing an existing table?** Read `references/expand-contract.md` first and pick the matching case
   (required column, rename, large index or foreign key). New tables can skip it.
3. **Write the SQL.** Name every constraint and index with the ORM prefixes (`pk_`, `fk_`, `uq_`, `ck_`, `ix_`).
   Expand/contract anything breaking; `CONCURRENTLY` gets its own migration with
   `-- flyway:executeInTransaction=false`. No `DROP`/`TRUNCATE`/unscoped `DELETE` unless an acceptance criterion
   requires it, and then the file carries `-- allow-destructive: <KEY> AC-n`.
4. **Check it:** `just check-migrations --base main` runs `scripts/check_migration.py`. It catches the rules in
   step 3 and any edit to a migration already on `main`. Fix every finding; never weaken the script.
5. **Update the model** in `backend/src/app/models/<aggregate>.py` so column types, nullability and
   primary key match the SQL exactly, and export it from `models/__init__.py`.
6. **Verify:** `just db-up` applies the migration with the real Flyway image, then `just test-backend`
   runs the drift test (needs Docker). Fix the model or the SQL until it passes.
7. Mention in the PR that the migration is forward-only (the Community edition has no undo).

## Done when

`just check-migrations --base main` passes, `just db-up` applies the new file, and the drift test passes in
`just test-backend`.

## Never

Edit an existing `V*.sql`, hand-edit `flyway_schema_history`, or run `flyway clean`.
