---
paths:
  - "backend/src/**/*.py"
---

# Logging

- Use `structlog.get_logger(__name__)`. Never `print()` and never the stdlib `logging` module directly.
- Log events, not sentences: a short snake_case event name plus key-value fields
  (`logger.info("order_created", order_id=order.id)`).
- The request middleware binds `request_id`, `method` and `path` to every line; do not add them again.
- Never log secrets, tokens, cookies, authorization headers or personal data. `redact_sensitive` masks keys
  that look sensitive, but it is a safety net: do not rely on it.
- Levels: `info` for business events, `warning` for handled problems, `error` for a failed request or job
  with `exc_info=True`.
