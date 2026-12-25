---
paths:
  - "docs/**/*.md"
---

# Docs

- Frontmatter first: `status` (`draft`, `accepted`, `superseded`), `owner`, `last-reviewed`. Set `accepted`
  only after a person reviewed the doc; a test then checks that every repo path it names in backticks exists.
- **One fact, one place.** Link to the doc that owns a fact instead of copying it. Decisions and their
  reasons belong in an ADR (`docs/adr/0000-template.md`), not in prose.
- No Markdown file may pass 500 lines; split by topic instead.
- Never `@import` a doc into a `CLAUDE.md`. Link to it, and name the section.
- A new `just` recipe, top-level path or runtime dependency also goes in `docs/adopters/` (tests fail
  otherwise). A new requirement goes in the matrix in `docs/README.md`.
- Wrap URLs in backticks or a link (markdownlint rejects bare ones). `just check` runs the link checker.
