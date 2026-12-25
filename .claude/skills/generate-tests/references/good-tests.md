# What a good test looks like

Read this before writing tests to fill a coverage gap. Coverage tells you a line ran; it does not tell you
the line is right.

## A test earns its place when

- It **asserts an outcome a user or caller can observe**: a returned value, a response status and body, a
  row written, text on screen, an error shown. Not that a function was called.
- It **fails when the behaviour breaks.** Break the code on purpose once and watch it fail.
- It has **a name that states the behaviour**: `test_missing_item_returns_404_envelope`, not `test_get_2`.
- It needs **no other test to run first** and leaves nothing behind.

## Padding to refuse

| Smell | Why it is worthless | Do this instead |
|-------|---------------------|-----------------|
| No `assert` / no `expect` | Runs the line, proves nothing | Assert the result |
| `assert result is not None` alone | True for almost any bug | Assert the value |
| Asserting what the mock was told to return | Tests the mock | Assert the effect on the code under test |
| Copying the implementation into the test | Passes with the same bug | Use a known input and a hand-computed output |
| One test that calls everything | A failure points nowhere | One behaviour per test |

## What to cover first

1. Error paths: invalid input, not found, conflict. They are the least exercised and the most costly.
2. Boundaries: empty, one, many; zero, negative, maximum; the first and last allowed value.
3. State changes: what is saved or sent, and what is *not* when validation fails.
4. Branches the report marks as partly covered: the other side of every `if`.

## Backend notes

- `tests/unit/` needs no database. Override dependencies with `app.dependency_overrides` and use the
  `client` fixture.
- Link a test to a criterion with `@pytest.mark.ac("AIFS-0001", "AC-1")`.

## Frontend notes

- Query by role or label (`getByRole`, `getByLabelText`), never by test id or class.
- Mock the network with MSW (`server.use(...)`), not by stubbing the service.
- Test the states the user can see: loading, success, error, empty.
