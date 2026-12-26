# Expand/contract: worked cases for PostgreSQL + Flyway

Read this before writing any migration that changes an existing table. New tables need none of it.

## Contents

- [Principles](#principles)
- [Case 1: add a required column to a populated table](#case-1-add-a-required-column-to-a-populated-table)
- [Case 2: rename a column](#case-2-rename-a-column)
- [Case 3: index or reference a large table](#case-3-index-or-reference-a-large-table)
- [Allowing a destructive statement](#allowing-a-destructive-statement)

## Principles

- The old and the new application version run side by side during a deploy, so every migration must work
  with **both**. Expand first (additive), ship code that uses the new shape, contract in a **later release**.
- Locks, not data size, cause outages. Start risky migrations with `SET lock_timeout = '5s';` so a blocked
  `ALTER` fails fast instead of queueing every query behind it.
- Prefer steps whose lock is short: `ADD COLUMN` with no default or a constant default is metadata-only on
  PostgreSQL 11+; a volatile default (`now()`, `gen_random_uuid()`) rewrites the table.
- Backfills of large tables run in batches (application job or repeated `UPDATE ... WHERE id BETWEEN`),
  not in one transaction inside a migration.

## Case 1: add a required column to a populated table

Release 1 (expand): add it nullable; the code writes it for new rows.

```sql
SET lock_timeout = '5s';
ALTER TABLE item ADD COLUMN unit VARCHAR(10) NULL;
```

Backfill existing rows (small table: a migration; large table: a batched job), then, in release 2, enforce it
without a long exclusive scan: a `NOT VALID` check is instant, `VALIDATE` takes a weak lock, and since
PostgreSQL 12 `SET NOT NULL` reuses the validated check instead of scanning. Use two migrations: Flyway runs
each in its own transaction, so validating in the first would hold its exclusive lock for the whole scan.

```sql
SET lock_timeout = '5s';
ALTER TABLE item ADD CONSTRAINT ck_item_unit_not_null CHECK (unit IS NOT NULL) NOT VALID;
```

```sql
-- next migration
SET lock_timeout = '5s';
ALTER TABLE item VALIDATE CONSTRAINT ck_item_unit_not_null;
ALTER TABLE item ALTER COLUMN unit SET NOT NULL;
```

Update the model to `Mapped[str]` with `nullable=False` in the same change as the `SET NOT NULL`. The helper
check is now redundant; leave it, or drop it later under an acceptance criterion (see the last section).

## Case 2: rename a column

`ALTER TABLE ... RENAME COLUMN` breaks the running old version instantly. Instead:

1. **Expand:** `ALTER TABLE item ADD COLUMN title VARCHAR(200) NULL;` The code writes both `name` and
   `title`, and reads `title` falling back to `name`.
2. **Backfill:** `UPDATE item SET title = name WHERE title IS NULL;` (batched if large), then enforce as in
   case 1.
3. **Switch:** release code that reads and writes only `title`. The model maps only `title`.
4. **Contract (a later release, once no running version reads `name`):**

```sql
-- allow-destructive: AIFS-0123 AC-4
ALTER TABLE item DROP COLUMN name;
```

## Case 3: index or reference a large table

A plain `CREATE INDEX` blocks writes for the whole build. Build it concurrently, in a migration of its own,
outside a transaction (Flyway's directive must be in the file):

```sql
-- flyway:executeInTransaction=false
CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_item_owner_id ON item (owner_id);
```

A failed concurrent build leaves an `INVALID` index behind. Drop it (`DROP INDEX CONCURRENTLY`, annotated as
below) before retrying. A foreign key validates every row under lock, so split it:

```sql
ALTER TABLE item ADD CONSTRAINT fk_item_owner_id_app_user
    FOREIGN KEY (owner_id) REFERENCES app_user (id) NOT VALID;
-- next migration (weaker lock, can run while traffic flows):
ALTER TABLE item VALIDATE CONSTRAINT fk_item_owner_id_app_user;
```

## Allowing a destructive statement

`DROP ...`, `TRUNCATE` and `DELETE` without `WHERE` fail `just check-migrations` unless the file names the
acceptance criterion that requires them: `-- allow-destructive: <KEY> AC-n`. Put the statement in its own
migration, state in the PR that it is forward-only, and confirm that no deployed version still reads the data.
