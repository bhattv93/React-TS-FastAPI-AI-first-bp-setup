---
name: generate-tests
description: Find the code with the least test coverage and write tests that assert real behaviour for it. Use when asked to raise coverage, close coverage gaps, or add tests for existing code that has none.
argument-hint: "[path or area, optional]"
---

# Generate tests

**Canonical examples to copy:** `backend/tests/unit/test_health.py` (a backend behaviour test) and
`frontend/src/components/StatusBadge/StatusBadge.test.tsx` (a component test). Read
`references/good-tests.md` before writing the first test.

## Steps

1. **Get a fresh report:** `just test-backend` writes `backend/coverage.xml`; `just test-frontend` writes
   `frontend/coverage/cobertura-coverage.xml`. Run the side you are working on.
2. **Rank the gaps:** `just coverage-gaps` lists the files with the most uncovered lines and branches, with
   the line ranges. If a path was given, work only there.
3. **Read before writing.** Open the uncovered code and its existing tests. Decide what the code is *for*
   (the behaviour, the error cases, the edge values) and, when the code belongs to a story, which acceptance
   criterion it serves (`docs/specs/<KEY>.md`).
4. **Write one test per behaviour,** next to the existing tests, in the project's style: `@pytest.mark.ac` on
   the backend, `describe`/`it` with Testing Library queries by role on the frontend.
5. **Prove each test can fail.** Temporarily break the line it covers (flip a condition, return early), see
   the test fail for the right reason, then restore the line. A test that cannot fail is padding.
6. **Re-rank:** run the suite and `just coverage-gaps` again. Stop when the target is met or after three
   rounds; report what remains instead of padding.
7. **Verify:** `just lint-backend` or `just lint-frontend`, then the matching test recipe.

## Done when

Every new test asserts an outcome, has been seen to fail once, and passes; the coverage gate still passes; and
you reported the before and after numbers and any code you left uncovered on purpose, with the reason.

## Never

Lower the 80% threshold, add `# pragma: no cover` or `/* v8 ignore */` to hide a gap, write a test with no
assertion, assert on a mock's own return value, or change production code to make a test easier. If the code
is hard to test, say so and propose the change instead of making it.
