---
paths:
  - "backend/src/app/api/**"
  - "backend/src/app/core/**"
  - "frontend/src/services/**"
---

# Secure coding

- Treat every request body, query string, header and path parameter as untrusted. Validate it with a
  Pydantic schema at the router; never build SQL by string concatenation (use SQLAlchemy expressions).
- Return the standard error envelope. Never return a stack trace, SQL text or an internal path to a client.
- CORS origins come from settings (`cors_origins`) and are an explicit list. Never `*` with credentials.
- Secrets and credentials come from `get_settings()` and environment variables; never a literal in code,
  a test fixture or a log line. A new setting also goes in `.env.example`.
- Do not log passwords, tokens, cookies, authorization headers or email addresses. Do not return passwords,
  tokens, cookies or authorization headers; return an email address only where the feature needs it.
- Frontend: no `dangerouslySetInnerHTML`; no tokens in `localStorage`; call the API only through
  `frontend/src/services/client.ts`.
- Adding a dependency or an outbound call to a new host needs a maintainer's approval (ADR-0009).
